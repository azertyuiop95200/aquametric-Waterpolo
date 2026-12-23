"""Orchestration : vidéo -> détections -> pistes -> identités -> ballon 3D -> statistiques."""
from __future__ import annotations

import math
import csv
import json
import os
import queue
import threading
import time
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

from .ball3d import track_ball_2d, compute_possession, reconstruct_ball, classify_flights
from .camera import Camera
from .config import Config
from .detect import Detector
from .ocr import read_number
from .render import draw_overlay, save_heatmaps, export_scene3d
from .stats import player_stats, heatmap, team_possession, presence_intervals, fill_gaps
from .track import (MultiTracker, stitch_tracks, merge_by_number, group_trajectory, _number_of,
                    split_on_number_change, assign_numbers, dedupe_groups)


# Un segment plus long qu'une mi-temps de jeu effectif (2 × 8 min) avec arrêts peut contenir la mi-temps.
HALFTIME_RISK_S = 20 * 60


def halftime_swap(cfg, f_start, stride, fps_src, n, start_s):
    """(tableau booléen « côtés inversés » par image analysée ou None, phrase pour le résumé) — P1-97.

    Les équipes changent de but à la mi-temps : sans cet instant, les zones et la moitié offensive de la 2ᵉ mi-temps
    étaient calculées à l'envers. Instant inconnu = côté du début gardé, et dit si le segment est long."""
    ht = getattr(cfg, "halftime_s", None)
    duration = n * stride / fps_src if fps_src else 0.0
    if ht is None:
        if duration >= HALFTIME_RISK_S:
            return None, ("supposé constant (instant de mi-temps non renseigné) : si le segment contient la mi-temps, "
                          "zones et moitié offensive de la 2e mi-temps sont inversées")
        return None, "constant (segment court, sans changement de côté renseigné)"
    times = (f_start + np.arange(n) * stride) / fps_src
    swapped = times >= float(ht)
    if not swapped.any():
        return None, f"constant (mi-temps à {float(ht):.0f} s, après le segment)"
    if swapped.all():
        return swapped, f"inversé sur tout le segment (mi-temps à {float(ht):.0f} s, avant le début à {start_s:.0f} s)"
    return swapped, f"inversé à la mi-temps ({float(ht):.0f} s de vidéo)"


def run(video, calib, out_dir, cfg: Config, start_s=0.0, end_s=None, overlay=True,
        ocr=True, identities=None, yolo=None, log=print, progress=None):
    """progress(pct 0-100, message) : rappel optionnel pour suivre l'avancement (site web)."""
    def prog(pct, msg):
        if progress:
            progress(int(pct), msg)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    # calib : fichier/Camera (caméra fixe) ou CameraTrack (caméra mobile, calibration automatique)
    track = calib if hasattr(calib, "camera_at") else None
    if track is not None:
        cam = track.camera_at(start_s)
    else:
        cam = Camera.load(calib) if not isinstance(calib, Camera) else calib
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise FileNotFoundError(video)
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    total = cap.get(cv2.CAP_PROP_FRAME_COUNT)
    if not math.isfinite(total) or total <= 0:
        # P2-200 : enregistrement sans durée ni index (WebM de navigateur, flux écrit « en direct ») : OpenCV renvoie
        # un nombre d'images négatif → 0 image lue et une analyse VIDE présentée comme terminée. Refus explicite.
        cap.release()
        raise ValueError("Nombre d'images de la vidéo illisible (enregistrement sans durée, ex. WebM de navigateur) : "
                         "réenregistrer la vidéo en .mp4, ou l'importer sur le site qui la répare automatiquement.")
    total = int(total)
    f_start = int(start_s * fps)
    f_end = total if end_s is None else min(total, int(end_s * fps))
    cap.set(cv2.CAP_PROP_POS_FRAMES, f_start)
    # R27 : une image analysée sur `stride` (60 i/s -> 30 i/s). Tous les calculs en aval
    # utilisent la cadence d'analyse ; les fichiers gardent les numéros d'image de la vidéo.
    stride = max(1, int(round(fps / cfg.analysis_fps))) if getattr(cfg, "analysis_fps", 0) else 1
    fps_src, fps = fps, fps / stride
    n_src = f_end - f_start
    n = (n_src + stride - 1) // stride
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)); h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    if (w, h) != tuple(cam.image_size):
        raise ValueError(f"Calibration faite en {cam.image_size}, vidéo en {(w, h)} : recalibrer.")

    det = Detector(cam, cfg, yolo)
    # caméra mobile : le ballon est suivi dans une caméra « virtuelle » fixe (même centre optique),
    # où ses positions d'une image à l'autre restent comparables.
    vcam = _virtual_camera(track, start_s, (f_end - 1) / fps_src) if track is not None else cam
    sample_cams = []
    if track is not None:
        det.use_static_reference(vcam)    # P2-310 : objets jaunes fixes repérés malgré le panoramique / zoom

    def samples():
        # P1-833 : une image à la fois (40 images 1080p gardées ensemble = 250 Mo)
        for f in np.linspace(f_start, f_end - 1, max(4, int(getattr(cfg, "warmup_samples", 40)))).astype(int):
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(f))
            ok, fr = cap.read()
            if ok:
                sample_cams.append(track.camera_at(f / fps_src) if track is not None else None)
                yield fr

    n_static = det.warmup(samples(), sample_cams if track is not None else None)
    cap.set(cv2.CAP_PROP_POS_FRAMES, f_start)
    log(f"      {n_static} zones jaunes fixes ignorées pour le ballon")
    trk = MultiTracker(cfg, fps)
    ball_dets = []
    t0 = time.time()
    n_ocr = 0
    from services.media import small_server
    # P1-833 : chaque fil garde ses images en attente ; un conteneur de 512 Mo voit les cœurs de toute la machine hôte
    # (8 fils = 1,6 Go en 1080p). Le nombre de fils ne change pas le résultat.
    cpu = 1 if small_server() else os.cpu_count() or 2
    workers = int(getattr(cfg, "detect_workers", 0) or min(8, max(1, cpu - 1)))
    if det.yolo is not None:
        workers = 1                      # modèle réseau : un seul fil (non partagé entre fils)
    ocr_workers = int(getattr(cfg, "ocr_workers", 0) or min(4, max(1, cpu // 2)))
    ocr_every = max(1, int(round(getattr(cfg, "ocr_every_s", cfg.ocr_every_n_frames / 25.0) * fps)))
    ocr_backoff_after = max(1, int(getattr(cfg, "ocr_backoff_after", 12)))
    ocr_backoff_every = max(ocr_every, int(round(getattr(cfg, "ocr_backoff_every_s", 5.0) * fps)))
    settled_n = max(2, int(getattr(cfg, "ocr_settled_reads", 4)))
    # P2-1238 : à l'image k, seules les lectures lancées jusqu'à l'image k - ocr_lag comptent pour décider qu'un numéro
    # est confirmé ; elles sont attendues si besoin. Avant, la décision dépendait des lectures déjà terminées par les
    # fils Tesseract (minutage) : une piste était relue ou non selon la machine, d'où des votes et identités différents.
    ocr_lag = ocr_every
    max_per_frame = max(1, int(getattr(cfg, "ocr_max_per_frame", 4)))
    log(f"[1/4] Détection + tracking sur {n} images ({n * stride / fps_src:.0f} s de vidéo, analyse à {fps:.2f} i/s "
        f"sur {fps_src:.2f}, {workers} fil(s) de détection, {ocr_workers} fil(s) OCR)")

    # Lecture dans un fil séparé (le décodage chevauche la détection), une image sur `stride`.
    frames_q: queue.Queue = queue.Queue(maxsize=2 if cpu == 1 else max(4, 3 * workers))
    stop = threading.Event()

    def reader():
        try:
            for k in range(n):
                if stop.is_set():
                    return
                if k and stride > 1:
                    for _ in range(stride - 1):
                        if not cap.grab():
                            return
                ok, frame = cap.read()
                if not ok:
                    return
                frames_q.put((k, frame))
        finally:
            frames_q.put(None)

    local = threading.local()

    def detect_job(frame, cam_k, mask_cam):
        d = getattr(local, "det", None)
        if d is None:
            d = local.det = det.clone()        # copie par fil : la caméra et les masques lui sont propres
        if cam_k is not None:
            d.use_masks_of(mask_cam, cam_k)    # P2-1237 : masques choisis dans l'ordre des images (fil principal)
        return d.detect_raw(frame)

    plan_masks = det.mask_planner()

    det_pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="t3d-detect")
    ocr_pool = ThreadPoolExecutor(max_workers=ocr_workers, thread_name_prefix="t3d-ocr") if ocr else None
    ocr_pending: deque = deque()          # (piste, image, future)

    def harvest(block=False, upto=None):
        # FIFO : les lectures sont rangées par image de lancement croissante ; `upto` attend celles lancées jusqu'à cette image
        while ocr_pending and (block or ocr_pending[0][2].done() or (upto is not None and ocr_pending[0][1] <= upto)):
            t_, k_, fut_ = ocr_pending.popleft()
            res_ = fut_.result()
            if res_:
                t_.numbers.append((k_, res_[0], res_[1]))

    rd = threading.Thread(target=reader, name="t3d-reader", daemon=True)
    rd.start()
    pending: deque = deque()
    valid_at = getattr(track, "valid_at", None)
    n_skipped = 0
    eof = False
    k_last = -1
    try:
        while True:
            while not eof and len(pending) < 2 * workers:
                item = frames_q.get()
                if item is None:
                    eof = True
                    break
                k, frame = item
                t_k = (f_start + k * stride) / fps_src
                cam_k = track.camera_at(t_k) if track is not None else None
                if valid_at is not None and not valid_at(t_k):
                    # calibration jugée fausse à cet instant (contrôle par le plan d'eau, R29) : aucune
                    # position plutôt qu'une position fausse (joueuses hors du bassin, pistes cassées)
                    n_skipped += 1
                    fut0 = Future()
                    fut0.set_result(([], []))
                    pending.append((k, frame, cam_k, fut0))
                    continue
                pending.append((k, frame, cam_k, det_pool.submit(detect_job, frame, cam_k,
                                                                  plan_masks(cam_k) if cam_k is not None else None)))
            if not pending:
                break
            k, frame, cam_k, fut = pending.popleft()
            caps, balls = fut.result()
            balls = det.filter_static(balls)
            dets = caps + balls
            trk.step(k, dets)
            if track is not None:
                balls = [b for b in (_to_virtual(d, cam_k, vcam) for d in balls) if b is not None]
            ball_dets.append(balls)
            k_last = k
            if ocr:
                # Lecture des numéros planifiée par piste (R28) : toutes les `ocr_every_s` tant que le numéro
                # n'est pas confirmé ; une fois confirmé, plus aucune lecture (la piste garde son identité, et
                # tout nouveau fragment après une occlusion est relu) ; après `ocr_backoff_after` essais sans
                # confirmation, un essai toutes les `ocr_backoff_every_s` seulement. Au plus
                # `ocr_max_per_frame` lectures par image, les pistes non identifiées d'abord. Chaque lecture
                # lance Tesseract : c'était l'essentiel du temps de calcul.
                known_upto = k - ocr_lag
                harvest(upto=known_upto)
                cands = []
                for t in trk.tracks:
                    if t.dead or not t.confirmed or not t.frames or t.frames[-1][0] != k or not t.frames[-1][6]:
                        continue
                    if k < getattr(t, "_ocr_next", 0):
                        continue
                    _, _, _, u, v, r, _ = t.frames[-1]
                    if r < cfg.ocr_min_cap_radius_px:
                        continue
                    last = [x[1] for x in t.numbers if x[0] <= known_upto][-settled_n:]
                    if len(last) == settled_n and len(set(last)) == 1:
                        t._ocr_next = float("inf")   # numéro connu : plus aucune lecture pour cette piste
                        continue
                    tries = getattr(t, "_ocr_tries", 0)
                    cands.append((tries >= ocr_backoff_after, -r, t, u, v, r))
                # d'abord les pistes qui n'ont pas encore beaucoup essayé, puis les plus gros bonnets
                cands.sort(key=lambda c: (c[0], c[1]))
                for backed_off, _, t, u, v, r in cands[:max_per_frame]:
                    t._ocr_tries = getattr(t, "_ocr_tries", 0) + 1
                    # bonnet trop petit ou illisible depuis longtemps : on espace les essais
                    t._ocr_next = k + (ocr_backoff_every if backed_off else ocr_every)
                    ocr_pending.append((t, k, ocr_pool.submit(read_number, frame, u, v, r, t.cls, cfg.roster_numbers)))
                    n_ocr += 1
                harvest()
                if len(ocr_pending) > (2 if cpu == 1 else 8 * ocr_workers):
                    t_, k_, fut_ = ocr_pending.popleft()   # l'OCR ne doit pas accumuler des images en mémoire
                    res_ = fut_.result()
                    if res_:
                        t_.numbers.append((k_, res_[0], res_[1]))
            if k % 25 == 0:
                prog(5 + 75 * k / max(n, 1), f"Détection et tracking : {k}/{n} images")
            if k % 250 == 0 and k:
                el = time.time() - t0
                log(f"      {k}/{n} images  ({k / el:.1f} i/s, reste ~{(n - k) / (k / el) / 60:.1f} min)")
        harvest(block=True)
    finally:
        stop.set()
        while rd.is_alive():
            try:
                frames_q.get(timeout=0.1)
            except queue.Empty:
                pass
        det_pool.shutdown(wait=True)
        if ocr_pool is not None:
            ocr_pool.shutdown(wait=True)
    n = k_last + 1
    for t in trk.tracks:                  # votes OCR remis dans l'ordre des images
        t.numbers.sort(key=lambda x: x[0])
    cap.release()

    prog(80, "Identification des joueuses")
    log("[2/4] Recollage des fragments et identification")
    tracks = split_on_number_change(trk.finished_tracks(), trk, fps)
    groups = merge_by_number(dedupe_groups(stitch_tracks(tracks, cfg, fps)))
    swapped, side_note = halftime_swap(cfg, f_start, stride, fps_src, n, start_s)
    players = _build_players(groups, cfg, fps, n, identities, swapped)
    log(f"      {len(tracks)} fragments -> {len(players)} joueuses identifiées "
        f"({sum(p['number'] is not None for p in players.values())} avec numéro lu ; {n_ocr} lectures OCR)")

    prog(84, "Ballon : possession et reconstruction 3D")
    log("[3/4] Ballon : suivi, possession, reconstruction 3D")
    ball2d = track_ball_2d(ball_dets, fps)
    # P2-311 : caméra mobile — le ballon est suivi dans la caméra virtuelle, les positions à l'image des joueuses
    # (``pix``) restent celles de l'image courante (incrustation vidéo) : la possession les compare dans la MÊME
    # caméra (banc P2-305 en panoramique : possession reconnue sur 3 % des images tenues seulement, 95 % ainsi).
    poss_players = players if track is None else _players_in_virtual(
        players, [track.camera_at((f_start + k * stride) / fps_src) for k in range(n)], vcam)
    holder = compute_possession(vcam, cfg, ball2d, poss_players, fps)
    ball3d, state, flights = reconstruct_ball(vcam, cfg, ball2d, holder, players, fps)
    events = classify_flights(flights, players, cfg, fps, swapped)
    for e in events:
        e["de"] = players[e["de"]]["label"] if e["de"] is not None else None
        e["vers"] = players[e["vers"]]["label"] if e["vers"] is not None else None
        e["t_debut_s"] = round(e["t_debut_s"] + start_s, 2)

    prog(88, "Statistiques et exports")
    log("[4/4] Statistiques et exports")
    attack_right = {"A": cfg.team_a.defends_left_goal, "B": cfg.team_b.defends_left_goal}
    rows, heat = [], {}
    for pid, p in players.items():
        st, tf, present = player_stats(pid, p, cfg, fps, holder, attack_right, swapped)
        p["traj_filled"], p["present"] = tf, present
        rows.append({"id": pid, **st})
        heat[p["label"]] = heatmap(tf, present, cfg, swapped=swapped)
    rows.sort(key=lambda r: (r["equipe"], r["numero"] if r["numero"] is not None else 99))
    _write_csv(out / "joueuses.csv", rows)
    _write_csv(out / "evenements.csv", events)
    with open(out / "trajectoires.csv", "w", newline="", encoding="utf-8") as fh:
        wr = csv.writer(fh)
        wr.writerow(["frame", "t_s", "id", "joueuse", "equipe", "x_m", "y_m", "z_m"])
        for f in range(n):
            for pid, p in players.items():
                xy = p["traj_filled"][f]
                if p["present"][f] and np.isfinite(xy[0]):
                    wr.writerow([f_start + f * stride, round((f_start + f * stride) / fps_src, 3), pid, p["label"], p["team_name"],
                                 round(xy[0], 3), round(xy[1], 3), cfg.cap_height_m])
    with open(out / "ballon.csv", "w", newline="", encoding="utf-8") as fh:
        wr = csv.writer(fh)
        wr.writerow(["frame", "t_s", "u_px", "v_px", "x_m", "y_m", "z_m", "etat", "porteuse"])
        for f in range(n):
            b = ball3d[f]
            wr.writerow([f_start + f * stride, round((f_start + f * stride) / fps_src, 3),
                         *(round(x, 1) if np.isfinite(x) else "" for x in ball2d[f, :2]),
                         *(round(x, 3) if np.isfinite(x) else "" for x in b), state[f],
                         players[holder[f]]["label"] if holder[f] != -1 else ""])
    summary = {
        "video": str(video), "fps": fps_src, "fps_analyse": round(fps, 3), "debut_s": start_s,
        "duree_s": round(n / fps, 1), "duree_traitement_s": round(time.time() - t0, 1),
        "calibration_erreur_px": cam.reproj_error_px if track is None else None,
        "calibration": track.quality if track is not None else {"methode": "manuelle"},
        "images_non_mesurables_pct": round(100 * n_skipped / max(n, 1), 1),
        "cote_attaque": side_note,
        "mi_temps_s": getattr(cfg, "halftime_s", None),       # utilisé aussi par la section tactique (P1-195)
        "cartes_chaleur": ("orientées comme la 1re mi-temps (positions de la 2e mi-temps retournées)"
                           if swapped is not None and swapped.any() and not swapped.all() else None),
        "lecture_numeros": _ocr_state(ocr),
        "possession_equipes": team_possession(holder, players, fps),
        "ballon_detecte_pct": round(100 * float(np.isfinite(ball2d[:, 0]).mean()), 1),
        "nb_passes": sum(e["type"] == "passe" for e in events),
        "nb_tirs": sum(e["type"] == "tir" for e in events),
        "nb_pertes": sum(e["type"] == "perte/interception" for e in events),
        "joueuses": rows,
    }
    (out / "resume.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    save_heatmaps(heat, cfg, out / "cartes_chaleur.png")
    # Section tactique (tracking3d/tactics.py) : situations de jeu, formations, systèmes défensifs,
    # postes, contrôle de l'espace, chronologie -> tactique.json + rapport_tactique.html
    try:
        from .tactics import run_on_results
        tac = run_on_results(out, cfg.pool.length, cfg.pool.width)
        summary["tactique"] = {"couverture_pct": tac.get("couverture_pct"), "observations": tac.get("observations", []),
                               "rapport": "rapport_tactique.html"}
        (out / "resume.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception as e:  # noqa: BLE001 - la section tactique ne doit jamais bloquer l'analyse
        log(f"      section tactique non produite : {e}")
    export_scene3d(out / "scene3d.json", players, ball3d, state, events, cfg, fps, stats=rows, t0=start_s)

    if overlay:
        prog(92, "Vidéo annotée")
        log("      Vidéo annotée…")
        cap = cv2.VideoCapture(str(video))
        cap.set(cv2.CAP_PROP_POS_FRAMES, f_start)
        vw = cv2.VideoWriter(str(out / "video_annotee.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
        for f in range(n):
            # vidéo annotée à la cadence d'analyse (même durée, images non analysées sautées)
            if f and stride > 1 and not all(cap.grab() for _ in range(stride - 1)):
                break
            ok, frame = cap.read()
            if not ok:
                break
            if track is None:
                vw.write(draw_overlay(frame, f, players, ball2d, ball3d, state, cam, cfg, fps))
            else:
                cam_f = track.camera_at((f_start + f * stride) / fps_src)
                b2 = ball2d.copy()
                for kk in range(max(0, f - 8), f + 1):
                    if np.isfinite(b2[kk, 0]):
                        uv = _reproject(vcam, cam_f, b2[kk, :2])
                        b2[kk, :2] = uv if uv is not None else np.nan   # hors du champ de cette image
                vw.write(draw_overlay(frame, f, players, b2, ball3d, state, cam_f, cfg, fps))
        vw.release()
        cap.release()
    prog(100, "Terminé")
    log(f"Terminé en {(time.time() - t0) / 60:.1f} min -> {out}")
    return {"players": players, "ball2d": ball2d, "ball3d": ball3d, "state": state, "holder": holder,
            "flights": flights, "events": events, "rows": rows, "fps": fps, "n": n}


def _ocr_state(enabled):
    if not enabled:
        return "désactivée"
    from .ocr import ocr_status
    ok, msg = ocr_status()
    return msg if ok else f"indisponible : {msg}"


def _virtual_camera(track, t0, t1):
    """Caméra fixe de référence : orientation et focale médianes sur le segment, même centre."""
    from scipy.spatial.transform import Rotation as Rot
    ts = np.linspace(t0, t1, 25)
    cams = [track.camera_at(t) for t in ts]
    R = Rot.from_matrix([c.R for c in cams]).mean().as_matrix()
    f = float(np.median([c.K[0, 0] for c in cams]))
    w, h = track.image_size
    K = np.array([[f, 0, w / 2], [0, f, h / 2], [0, 0, 1.0]])
    return Camera(K, R, -R @ np.asarray(track.center, float), tuple(track.image_size), float("nan"))


def _reproject(src: Camera, dst: Camera, uv):
    """Même centre optique : un pixel de src -> pixel de dst (homographie de rotation)."""
    uv = np.asarray(uv, float)
    p = np.array([uv[0], uv[1], 1.0])
    d = dst.K @ dst.R @ src.R.T @ np.linalg.inv(src.K) @ p
    if d[2] <= 1e-9:
        # direction derrière la caméra de référence (panoramique de plus de 90° depuis son orientation) :
        # la diviser donnerait un pixel en miroir, donc un faux ballon (P1-191)
        return None
    return d[:2] / d[2]


def _players_in_virtual(players: dict, cams: list, vcam: Camera) -> dict:
    """Copie de ``players`` dont les positions à l'image (``pix`` : u, v, rayon) sont ramenées de la caméra de
    chaque image (``cams[k]``, même centre optique) à la caméra virtuelle fixe ``vcam`` (P2-311)."""
    out = {}
    for pid, p in players.items():
        pix = np.asarray(p["pix"], float).copy()
        for k in range(min(len(pix), len(cams))):
            if not np.isfinite(pix[k, 0]):
                continue
            uv = _reproject(cams[k], vcam, pix[k, :2])
            if uv is None:
                pix[k] = np.nan
                continue
            pix[k, :2] = uv
            pix[k, 2] = pix[k, 2] * vcam.K[0, 0] / cams[k].K[0, 0]
        out[pid] = {**p, "pix": pix}
    return out


def _to_virtual(d, cam_k: Camera, vcam: Camera):
    from dataclasses import replace
    uv = _reproject(cam_k, vcam, [d.u, d.v])
    if uv is None:
        return None
    u, v = uv
    return replace(d, u=float(u), v=float(v), r_px=float(d.r_px * vcam.K[0, 0] / cam_k.K[0, 0]))


def _build_players(groups, cfg, fps, n, identities, swapped=None):
    """swapped : booléen par image analysée « côtés inversés » (mi-temps, P1-97) ou None. Les deux gardiennes
    portent la même couleur : leur équipe se déduit du but gardé, donc du côté RAMENÉ à la 1re mi-temps (P1-196 ;
    sans cela, après la mi-temps, chaque gardienne était attribuée à l'équipe adverse)."""
    L = cfg.pool.length
    players = {}
    unk = {"A": 0, "B": 0}
    teams = {"A": cfg.team_a, "B": cfg.team_b}
    groups = sorted(groups, key=lambda g: g[0].frames[0][0])
    numbers = assign_numbers(groups)
    for gi, g in enumerate(groups, start=1):
        cls = g[0].cls
        traj, pix = group_trajectory(g, fps, n)
        if cls == "GK":
            xs = traj[:, 0]
            if swapped is not None:
                xs = np.where(np.asarray(swapped, bool)[:len(xs)], L - xs, xs)
            mx = np.nanmedian(xs)
            left = mx < L / 2
            team = "A" if cfg.team_a.defends_left_goal == left else "B"
        else:
            team = cls
        num = numbers[gi - 1]
        if identities and gi in identities:
            num = identities[gi]
        tc = teams[team]
        if num is None:
            unk[team] += 1
            label = f"{tc.label}?{unk[team]}" if cls != "GK" else f"G{tc.label}"
        else:
            label = f"{tc.label}{num}" if cls != "GK" else f"G{tc.label}{num}"
        players[gi] = {"cls": cls, "team": team, "team_name": tc.name, "number": num, "label": label,
                       "traj": traj, "pix": pix, "track_ids": [t.id for t in g]}
    return players


def _write_csv(path, rows):
    keys = []
    for r in rows:
        for k in r:
            if k not in keys:
                keys.append(k)
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        wr = csv.DictWriter(fh, fieldnames=keys, delimiter=";")
        wr.writeheader()
        for r in rows:
            wr.writerow(r)
