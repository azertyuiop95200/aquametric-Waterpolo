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

from .video import open_video
from .ball3d import track_ball_2d, compute_possession, reconstruct_ball, classify_flights, classify_flights_context, ball_moves, ball_ground_xy, derive_events, link_sequences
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


def _vote_numbers(groups, shots, num_reader, num_cnn, log, out, f_start, stride):
    """Vote du numéro sur les meilleurs moments de chaque joueuse (groupe de morceaux), puis règles logiques :
    effectif de l'équipe et pas deux joueuses de la même équipe avec le même numéro en même temps."""
    from collections import Counter as _Counter
    decisions = {}
    pooled = {}
    reads = []        # R69 : chaque lecture de bonnet (image, piste, numéro, confiance) pour le raisonnement 3D
    for gi, g in enumerate(groups):
        tids = [id(t) for t in g]
        pk = shots.pooled(tids)
        if not pk:
            continue
        pooled[gi] = pk
        try:
            _ans, _P = num_reader.answers([c for _, c in pk])
            _own = {int(f[0]): t.id for t in g for f in t.frames}
            for (kk, _c), a_, pr_ in zip(pk, _ans, _P):
                lab = num_reader.classes[int(pr_.argmax())]
                if lab != "x" and float(pr_.max()) >= 0.5:
                    reads.append({"k": int(kk), "track": _own.get(int(kk)), "numero": int(lab), "poids": float(pr_.max())})
        except Exception:  # noqa: BLE001
            pass
        cls = Counter_cls(g)
        allowed = (1, 13) if cls == "GK" else tuple(range(1, 15))
        num, marg, lus = num_reader.vote([c for _, c in pk], allowed)
        decisions[gi] = {"cls": cls, "frames": {f[0] for t in g for f in t.frames}, "num": num, "marg": marg,
                         "ranking": list(getattr(num_reader, "last_ranking", [])), "lus": lus}
    roster = {}
    for cls in ("A", "B"):
        cnt = _Counter(d["num"] for d in decisions.values() if d["cls"] == cls and d["num"] is not None)
        roster[cls] = tuple(sorted(n for n, c in cnt.items() if c >= 2))
    for gi, d in decisions.items():
        if d["num"] is None and d["cls"] in roster and len(roster[d["cls"]]) >= 3:
            num, marg, _ = num_reader.vote([c for _, c in pooled[gi]], roster[d["cls"]])
            if num is not None:
                d.update(num=num, marg=marg, ranking=list(getattr(num_reader, "last_ranking", [])))
    final = num_cnn.resolve_conflicts(decisions) if decisions else {}
    n_dec = 0
    for gi, num in final.items():
        for t in groups[gi]:
            t.numbers = [x for x in t.numbers if x[2] < 1.0]     # votes du lecteur remplacés par la décision
        if num is None:
            continue
        n_dec += 1
        frs = [kk for kk, _ in pooled[gi]]
        for t in groups[gi]:
            own = {f[0] for f in t.frames}
            for kk in (frs if any(k in own for k in frs) else []):
                if kk in own:
                    t.numbers.append((kk, num, 1.0))
            if not any(x[2] >= 1.0 for x in t.numbers) and t.frames:
                t.numbers += [(t.frames[0][0], num, 1.0), (t.frames[-1][0], num, 1.0)]
    log(f"      numéros (lecteur R51, vote par joueuse) : {n_dec}/{len(decisions)} joueuses avec meilleurs moments")
    _vote_numbers.reads = reads
    try:
        import json as _json
        mm = out / "meilleurs_moments"
        mm.mkdir(exist_ok=True)
        index = []
        for gi, d in decisions.items():
            name = f"joueuse_{gi}.jpg"
            cv2.imwrite(str(mm / name), cv2.hconcat([c for _, c in pooled[gi][:8]]), [cv2.IMWRITE_JPEG_QUALITY, 85])
            index.append({"groupe": gi, "pistes": [int(t.id) for t in groups[gi]], "equipe": d["cls"],
                          "numero": final.get(gi), "marge": round(float(d["marg"]), 2), "lus": d["lus"],
                          "images": [int(f_start + kk * stride) for kk, _ in pooled[gi]], "vignettes": name})
        (mm / "index.json").write_text(_json.dumps(index, ensure_ascii=False), encoding="utf-8")
    except Exception as exc:  # noqa: BLE001
        log(f"      (meilleurs moments non enregistrés : {exc})")
    return groups


def Counter_cls(group):
    from collections import Counter as _Counter
    c = _Counter()
    for t in group:
        c[t.cls] += len(t.frames)
    return c.most_common(1)[0][0] if c else None


def run(video, calib, out_dir, cfg: Config, start_s=0.0, end_s=None, overlay=True,
        ocr=True, identities=None, yolo=None, log=print, progress=None, ball_sorter=None):
    """progress(pct 0-100, message) : rappel optionnel pour suivre l'avancement (site web)."""
    _vote_numbers.reads = []
    def prog(pct, msg):
        if progress:
            progress(int(pct), msg)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    # calib : fichier/Camera (caméra fixe) ou CameraTrack (caméra mobile, calibration automatique)
    track = calib if hasattr(calib, "camera_at") else None
    from .world_fit import track_k1, undistort_image
    k1 = track_k1(track) if track is not None else 0.0
    if track is not None:
        cam = track.camera_at(start_s)
    else:
        cam = Camera.load(calib) if not isinstance(calib, Camera) else calib
    cap = open_video(video)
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
    try:
        from . import cap_learn
        det.cap_sorter = cap_learn.load_sorter(Path(out_dir).parent)   # R41 : tri appris des bonnets du match
        if det.cap_sorter is not None:
            log("      bonnets : tri appris (planches étiquetées)")
    except Exception:  # noqa: BLE001
        det.cap_sorter = None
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
                yield undistort_image(fr, k1)

    n_static = det.warmup(samples(), sample_cams if track is not None else None)
    cap.set(cv2.CAP_PROP_POS_FRAMES, f_start)
    log(f"      {n_static} zones jaunes fixes ignorées pour le ballon")
    trk = MultiTracker(cfg, fps)
    ball_dets = []
    ball_world = _BallWorldFilter(cfg.pool.length, cfg.pool.width)
    t0 = time.time()
    n_ocr = 0
    contexte = getattr(cfg, "profil", "site") == "local"      # P0-887 : voir ``Config.profil``
    full_every = max(1, int(getattr(cfg, "full_every", 1)))
    caps_every = max(1, int(getattr(cfg, "caps_every", 1)))      # R52 : bonnets 1 image sur n, ballon à chaque image
    shots = num_reader = None
    from tracking3d import num_cnn
    try:
        if num_cnn.available() and getattr(cfg, "num_cnn", True):
            num_reader = num_cnn.Reader.load()
            shots = num_cnn.BestShots(k=16, rmin=11.0, gap=max(1, int(round(0.5 * fps))))
    except Exception as exc:  # noqa: BLE001
        log(f"      (lecteur de numéros R51 indisponible : {exc})")
    from services.media import small_server
    # P1-833 : chaque fil garde ses images en attente ; un conteneur de 512 Mo voit les cœurs de toute la machine hôte.
    # Le nombre de fils ne change pas le résultat.
    cpu = 1 if small_server() else os.cpu_count() or 2
    # R45 : 3 fils au plus — avec 7 fils, le PC de l'utilisateur a manqué de mémoire vive (« Could not allocate
    # memory », navigateur bloqué) pendant l'analyse de Q2
    workers = int(getattr(cfg, "detect_workers", 0) or min(3 if contexte else 8, max(1, cpu - 1)))
    if det.yolo is not None:
        workers = 1                      # modèle réseau : un seul fil (non partagé entre fils)
    ocr_workers = int(getattr(cfg, "ocr_workers", 0) or min(2, max(1, cpu // 2)))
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
    frames_q: queue.Queue = queue.Queue(maxsize=2 if cpu == 1 else max(4, (2 if contexte else 3) * workers))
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
                # R37 : image redressée (objectif grand angle) pour que le modèle de caméra soit juste
                frames_q.put((k, undistort_image(frame, k1)))
        finally:
            frames_q.put(None)

    local = threading.local()

    def detect_job(frame, cam_k, mask_cam, hints=None):
        d = getattr(local, "det", None)
        if d is None:
            d = local.det = det.clone()        # copie par fil : la caméra et les masques lui sont propres
        if cam_k is not None:
            d.use_masks_of(mask_cam, cam_k)    # P2-1237 : masques choisis dans l'ordre des images (fil principal)
        caps_, balls_ = d.detect_raw(frame, hints=hints) if hints is not None else d.detect_raw(frame)
        if balls_ and sorter is not None:
            # R38 : tri appris du ballon (vignettes du match, cf. ball_learn) : écarte plots, flotteurs et
            # publicités jaunes, et donne au vrai ballon (souvent tenu, à moitié caché) la meilleure note
            try:
                ps = sorter.score(frame, balls_, [ball_learn.ball_radius(d.cam, cfg, b_) for b_ in balls_])
                # ballon multicolore (beaucoup de candidats : visages, bonnets, flotteurs) : seuil plus strict et 3
                # meilleurs seulement — mesuré sur les planches : ballon ≥ 0,8 dans 21 cas sur 27, fausse
                # alerte ≥ 0,8 dans 4 images sans ballon sur 20
                thr_ = 0.5 if len(cfg.ball.ranges) >= 2 else 0.35     # R40 : 0,5 gardé, 0,8 pour démarrer
                balls_ = sorted((replace(b_, score=p_) for b_, p_ in zip(balls_, ps) if p_ >= thr_),
                                key=lambda b_: -b_.score)[:4 if len(cfg.ball.ranges) >= 2 else None]
                caps_ = Detector.drop_caps_on_ball(caps_, balls_)       # R48 : pas de bonnet sur le ballon
            except Exception:  # noqa: BLE001
                pass
        if not balls_ and yolo is not None and cam_k is not None:
            # R38 : le détecteur par couleur ne voit rien : réseau appris, centré sur le jeu (médiane des bonnets)
            ctr = (float(np.median([c.u for c in caps_])), float(np.median([c.v for c in caps_]))) if caps_ else None
            try:
                for u, v, r, sc in yolo.detect(frame, ctr):
                    X = cam_k.backproject_to_height(np.array([u, v], float), cfg.hand_height_m)
                    if np.all(np.isfinite(X)):
                        balls_.append(det_mod.Detection("ball", u, v, max(r, 2.0), 0.8 * sc, X))
            except Exception:  # noqa: BLE001 - le réseau ne doit jamais casser l'analyse
                pass
        return caps_, balls_

    from dataclasses import replace
    from . import ball_learn, ball_yolo
    from . import detect as det_mod
    yolo = ball_yolo.get()
    sorter = ball_learn.load_sorter(ball_sorter)
    if sorter is not None:
        log("      ballon : tri appris (vignettes du match) sur les candidats jaunes")
    if yolo is not None:
        log("      ballon : réseau appris YOLO11n en complément de la couleur")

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
                hints = None
                if caps_every > 1 and k % caps_every:
                    hints = "ballon"
                elif full_every > 1 and k % full_every:
                    # R50 : image légère — bonnets cherchés seulement autour des joueuses suivies (vues il y a
                    # moins d'1 s) ; une image complète toutes les `full_every` pour les nouvelles venues
                    hints = [(t.frames[-1][3], t.frames[-1][4], t.frames[-1][5]) for t in trk.tracks
                             if not t.dead and t.frames and t.frames[-1][6] and k - t.frames[-1][0] <= fps]
                    if len(hints) < 4:
                        hints = None
                pending.append((k, frame, cam_k, det_pool.submit(detect_job, frame, cam_k,
                                                                  plan_masks(cam_k) if cam_k is not None else None, hints)))
            if not pending:
                break
            k, frame, cam_k, fut = pending.popleft()
            caps, balls = fut.result()
            balls = det.filter_static(balls, trust=0.85 if sorter is not None else None)
            if cam_k is not None:
                balls = ball_world.filter(balls, cam_k)
            dets = caps + balls
            trk.step(k, dets, caps_measured=not (caps_every > 1 and k % caps_every))
            if track is not None:
                balls = [b for b in (_to_virtual(d, cam_k, vcam) for d in balls) if b is not None]
            ball_dets.append(balls)
            k_last = k
            if shots is not None:
                # R51 : meilleurs moments de chaque piste (gros bonnet net), vignettes pleine résolution
                for t in trk.tracks:
                    if t.dead or not t.frames or t.frames[-1][0] != k or not t.frames[-1][6] or t.cls not in ("A", "B", "GK"):
                        continue
                    _, _, _, u, v, r, _ = t.frames[-1]
                    shots.offer(id(t), k, frame, u, v, r)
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
                el = time.time() - t0
                eta = f" · {k / el:.1f} i/s · reste ~{max(1, round((n - k) / (k / el) / 60))} min" if k >= 100 and el > 0 else ""
                prog(5 + 75 * k / max(n, 1), f"Suivi des joueuses : {k}/{n} images{eta}")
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

    phases = {"detection_suivi": round(time.time() - t0, 1)}
    _tp = time.time()
    prog(80, "Identification des joueuses")
    log("[2/4] Recollage des fragments et identification")
    tracks = split_on_number_change(trk.finished_tracks(), trk, fps)
    groups = dedupe_groups(stitch_tracks(tracks, cfg, fps))
    if shots is not None:
        # R51 : numéro voté par JOUEUSE (morceaux de piste recollés) et non par morceau : sur Q2, 2 563 morceaux
        # de piste pour ~14 joueuses — chacun n'avait que quelques vignettes, trop peu pour décider
        groups = _vote_numbers(groups, shots, num_reader, num_cnn, log, out, f_start, stride)
        shots = None
    groups = merge_by_number(groups)
    swapped, side_note = halftime_swap(cfg, f_start, stride, fps_src, n, start_s)
    players = _build_players(groups, cfg, fps, n, identities, swapped)
    log(f"      {len(tracks)} fragments -> {len(players)} joueuses identifiées "
        f"({sum(p['number'] is not None for p in players.values())} avec numéro lu ; {n_ocr} lectures OCR)")

    phases["identification"] = round(time.time() - _tp, 1); _tp = time.time()
    try:
        # R39 : étape mise de côté pour rejouer la reconstruction du ballon en quelques secondes (replay_ball)
        # sans refaire les 40 minutes de détection et de suivi
        import copy as _copy
        import pickle as _pickle
        (out / "etape_ballon.pkl").write_bytes(_pickle.dumps({
            "ball_dets": ball_dets, "players": _copy.deepcopy(players), "vcam": vcam, "cfg": _copy.deepcopy(cfg),
            "fps": fps, "fps_src": fps_src, "f_start": f_start, "stride": stride, "start_s": start_s, "n": n,
            "lectures": getattr(_vote_numbers, "reads", None), "swapped": swapped,
            "cams": None if track is None else [track.camera_at((f_start + k * stride) / fps_src) for k in range(n)]}))
    except Exception as exc:  # noqa: BLE001
        log(f"      (étape ballon non sauvegardée : {exc})")
    try:
        from tracking3d.roster import consolidate
        try:   # numéros déjà lus sur une analyse précédente, reportés sur les nouvelles pistes (ancres)
            from tracking3d import num_learn
            _nums = {k: a.get("numero") for k, a in num_learn.labels(out.parent).items()}
        except Exception:  # noqa: BLE001
            _nums = None
        _r70 = None
        try:   # R70 : effectif construit sur le raisonnement 3D (lectures de bonnet + réponses + feuille)
            _reads = getattr(_vote_numbers, "reads", None) or []
            _tid2pid = {t: pid for pid, p in players.items() for t in p.get("track_ids", [])}
            _ev = [dict(r, pid=_tid2pid.get(r["track"])) for r in _reads if _tid2pid.get(r["track"]) is not None]
            (out / "lectures_numeros.json").write_text(json.dumps(_ev), encoding="utf-8")
            from tracking3d import identity as _identity
            _auto_sides(players, cfg, lambda *a: None)
            _p3, _r70 = _identity.roster_3d(players, cfg, fps, n, _ev, job_dir=out.parent, results_dir=out,
                                            f_start=f_start, stride=stride, start_s=start_s, log=log)
        except Exception as exc:  # noqa: BLE001
            _r70 = None
            log(f"      (identités 3D non calculées : {exc})")
        if _r70 is not None:
            players = _p3
            (out / "effectif.json").write_text(json.dumps(_r70, ensure_ascii=False, default=str), encoding="utf-8")
        else:
            players, _roster = consolidate(players, cfg, fps, n, numbers=_nums, log=log)
            (out / "effectif.json").write_text(json.dumps(_roster, ensure_ascii=False), encoding="utf-8")
    except Exception as exc:  # noqa: BLE001
        log(f"      (effectif non consolidé : {exc})")
    prog(84, "Ballon : possession et reconstruction 3D")
    log("[3/4] Ballon : suivi, possession, reconstruction 3D")
    ball2d = track_ball_2d(ball_dets, fps, start_min=0.8 if (contexte and sorter is not None and len(cfg.ball.ranges) >= 2) else None)
    # P2-311 : caméra mobile — le ballon est suivi dans la caméra virtuelle, les positions à l'image des joueuses
    # (``pix``) restent celles de l'image courante (incrustation vidéo) : la possession les compare dans la MÊME
    # caméra (banc P2-305 en panoramique : possession reconnue sur 3 % des images tenues seulement, 95 % ainsi).
    poss_players = players if track is None else _players_in_virtual(
        players, [track.camera_at((f_start + k * stride) / fps_src) for k in range(n)], vcam)
    holder = compute_possession(vcam, cfg, ball2d, poss_players, fps)
    ball3d, state, flights = reconstruct_ball(vcam, cfg, ball2d, holder, players, fps)
    if swapped is not None or not contexte:
        # Mi-temps renseignée dans CE fichier : les équipes changent de but en cours de route. La lecture par le contexte
        # (R53 et suivants) suppose un seul sens de jeu par fichier : classement image par image, qui connaît le changement.
        events = classify_flights(flights, players, cfg, fps, swapped)
    else:
        _auto_sides(players, cfg, log)
        flights = list(flights) + ball_moves(vcam, cfg, ball2d, players, fps, flights)
        _bxy = ball_ground_xy(vcam, cfg, ball2d)
        try:
            np.save(out / "ballon_sol.npy", _bxy.astype(np.float32))      # R55 : calage du chrono officiel
        except Exception:  # noqa: BLE001
            pass
        events = classify_flights_context(flights, players, cfg, fps, ball_xy=_bxy)
        events = derive_events(events, _bxy, cfg, fps)
        events = link_sequences(events, players, _bxy, cfg, fps)
        try:
            events = _audio_goals(Path(video), Path(out), events, _bxy, players, cfg, fps, float(start_s), log)
        except Exception as exc:  # noqa: BLE001
            log(f"      (buts au son non lus : {exc})")
        try:
            from tracking3d.identity import merge_same_numbers
            _nm = merge_same_numbers(players, events, holder)
            if _nm:
                log(f"      joueuses réunies par numéro (feuille + raisonnement 3D) : {_nm}")
        except Exception as exc:  # noqa: BLE001
            log(f"      (réunion par numéro impossible : {exc})")
        try:
            from tracking3d.identity import credit_saves, fill_actors
            log(f"      actions attribuées à la joueuse la plus proche du ballon (R80) : {fill_actors(events, players, fps, ball_xy=_bxy)}")
            log(f"      arrêts crédités à la gardienne en poste (R80) : {credit_saves(events, players, cfg, fps)}")
        except Exception as exc:  # noqa: BLE001
            log(f"      (actions non attribuées : {exc})")
    for e in events:
        k3 = int(round(e.get("t_debut_s", 0) * fps))
        for role in ("de", "vers"):
            pid_ = e[role]
            if pid_ is None:
                continue
            a3 = players[pid_].get("num3d")
            if a3 is not None and 0 <= k3 < len(a3) and a3[k3] > 0:
                # R69 : numéro déduit à cet instant par le raisonnement 3D (prime sur le regroupement en effectif)
                pref = "G" if players[pid_].get("cls") == "GK" else ""
                e[f"numero_{role}_3d"] = int(a3[k3])
                e[role] = f"{pref}{(cfg.team_a if players[pid_]['team'] == 'A' else cfg.team_b).label}{int(a3[k3])}"
            else:
                e[role] = players[pid_]["label"]
        for role in ("arret_par", "contre_par"):        # R80 : gardienne qui arrête, défenseuse qui contre
            if isinstance(e.get(role), (int, np.integer)) and e[role] in players:
                e[role] = players[e[role]]["label"]
        e["t_debut_s"] = round(e["t_debut_s"] + start_s, 2)

    phases["ballon"] = round(time.time() - _tp, 1); _tp = time.time()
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
        "terrain_m": [float(cfg.pool.length), float(cfg.pool.width)],
        "images_non_mesurables_pct": round(100 * n_skipped / max(n, 1), 1),
        "cote_attaque": side_note,
        "mi_temps_s": getattr(cfg, "halftime_s", None),       # utilisé aussi par la section tactique (P1-195)
        "cartes_chaleur": ("orientées comme la 1re mi-temps (positions de la 2e mi-temps retournées)"
                           if swapped is not None and swapped.any() and not swapped.all() else None),
        "lecture_numeros": _ocr_state(ocr),
        "possession_equipes": team_possession(holder, players, fps),
        "ballon_detecte_pct": round(100 * float(np.isfinite(ball2d[:, 0]).mean()), 1),
        # temps où le ballon a une position plausible (vu, tenu ou vol cohérent) — R39
        "ballon_localise_pct": round(100 * float(np.isfinite(ball3d[:, 0]).mean()), 1),
        "nb_passes": sum(e["type"] == "passe" for e in events),
        "nb_tirs": sum(e["type"] == "tir" for e in events),
        "nb_pertes": sum(e["type"] == "perte/interception" for e in events),
        "nb_buts": sum(e["type"] == "tir" and e.get("issue") == "but" for e in events),
        "nb_contre_attaques": sum(e["type"] == "contre-attaque" for e in events),
        "nb_coups_francs": sum(e["type"] == "coup franc" for e in events),
        "sprint": next((e.get("equipe") for e in events if e["type"] == "sprint"), None),
        "nb_changements_possession": sum(bool(e.get("changement_possession")) for e in events),
        "nb_fautes_offensives": sum(e.get("source") == "faute offensive" for e in events),
        "joueuses": rows,
        "durees_phases_s": phases,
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
    phases["stats_tactique_3d"] = round(time.time() - _tp, 1); _tp = time.time()

    if overlay:
        prog(92, "Vidéo annotée")
        log("      Vidéo annotée…")
        cap = open_video(video)
        cap.set(cv2.CAP_PROP_POS_FRAMES, f_start)
        vw = cv2.VideoWriter(str(out / "video_annotee.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
        for f in range(n):
            # vidéo annotée à la cadence d'analyse (même durée, images non analysées sautées)
            if f and stride > 1 and not all(cap.grab() for _ in range(stride - 1)):
                break
            ok, frame = cap.read()
            if not ok:
                break
            frame = undistort_image(frame, k1)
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
        phases["video_annotee"] = round(time.time() - _tp, 1)
    summary["durees_phases_s"] = phases
    summary["duree_traitement_s"] = round(time.time() - t0, 1)
    (out / "resume.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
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


def _audio_goals(video, out, events, ball_xy, players, cfg, fps, start_s, log=print):
    """R56 : buts lus au son (sifflet de reprise après une scène de remise en jeu au centre) — vérifié sur
    Q2 GWP–CNM : 7 buts sur 7 au bon moment (± 5 s) et à la bonne équipe. Le tir correspondant devient
    « but » ; s'il n'a pas été vu, un tir « but » est ajouté. Les sifflets sont gardés dans sifflets.json."""
    from .audio import extract_audio, read_wav, whistles
    from .reference import detect_goals
    sf = out / "sifflets.json"
    if sf.exists():
        sw = json.loads(sf.read_text(encoding="utf-8"))
    else:
        wav = out / "son.wav"
        if not wav.exists():
            extract_audio(video, wav, sr=16000)
        x, sr = read_wav(wav)
        W, horn = whistles(x, sr)
        sw = {"sifflets_s": W, "sirene_s": horn}
        sf.write_text(json.dumps(sw), encoding="utf-8")
    # sifflets en temps vidéo -> temps de l'analyse (le ballon est indexé depuis start_s)
    W = [w - start_s for w in sw["sifflets_s"] if w >= start_s]
    goals = detect_goals(W, ball_xy, players, cfg, fps, t_start=(W[0] if W else 0.0))
    if W:
        # un « but » déduit autrement (tir suivi d'un ballon immobile au centre) n'est gardé que s'il est
        # confirmé par une reprise au son
        for e in events:
            if e.get("type") == "tir" and e.get("issue") == "but":
                e["issue"], e["but_par"] = "cadré (issue à vérifier)", None
    for g in goals:
        f_goal = int(round(g["but_s"] * fps))
        shot = None
        for e in events:
            if e["type"] == "tir" and -6 * fps <= e["frame_debut"] - f_goal <= 4 * fps:
                shot = e
        if shot is None:
            shot = {"type": "tir", "frame_debut": f_goal, "frame_fin": f_goal + int(fps), "t_debut_s": round(f_goal / fps, 2),
                    "duree_s": 1.0, "de": None, "vers": None, "distance_m": None, "hauteur_max_m": None,
                    "vitesse_kmh": None, "contre_par": None, "distance_tir_m": None, "statut": "candidat à vérifier",
                    "erreur_reproj_px": None, "source": "remise au centre (son)"}
            if g.get("cage_x_m") is not None:
                shot["cage_x_m"] = g["cage_x_m"]
            events.append(shot)
        shot["reprise_frame"] = int(round(g["reprise_s"] * fps))
        shot.update({"issue": "but", "cadre": True, "equipe": g["equipe"], "equipe_par": "cage du but",
                     "but_par": "sifflet de reprise au centre", "reprise_s": round(g["reprise_s"] + start_s, 1)})
    events.sort(key=lambda e: e["frame_debut"])
    log(f"      buts lus au son : {len(goals)} ({len(sw['sifflets_s'])} coups de sifflet)")
    # R58 : feuille de match officielle (si elle existe pour ces équipes) calée sur la vidéo
    from .official_ids import find_reference, official_events, apply_confirmed
    found = find_reference(cfg, Path(video).name if Path(video).stem != "video" else _job_title(out))
    if found:
        ref, per = found
        anchors = {}
        af = Path(out).parent / "reference_ancrages.jsonl"
        if af.exists():
            for line in af.read_text(encoding="utf-8").splitlines():
                try:
                    a = json.loads(line)
                except ValueError:
                    continue
                if a.get("periode") == per and a.get("frame") is not None:
                    anchors[a["temps_jeu_s"]] = a["frame"] / fps + start_s
        # R58 : les réponses de la page de validation des actions (« exclusion », « penalty ») recalent
        # l'événement officiel du même type le plus proche (à 12 s près), s'il n'a pas déjà un point donné
        vf = Path(out).parent / "actions_avis.jsonl"
        if vf.exists():
            from .reference import align_period
            evs = [e for e in ref["evenements"] if e["periode"] == per]
            Wa = [w - start_s for w in sw["sifflets_s"] if w >= start_s]
            est, _ = align_period(evs, Wa, (sw["sirene_s"] - start_s) if sw.get("sirene_s") else None,
                                  ball_xy, players, cfg, fps)
            for line in vf.read_text(encoding="utf-8").splitlines():
                try:
                    a = json.loads(line)
                except ValueError:
                    continue
                kind = {"exclusion": "exclusion", "penalty": "faute penalty"}.get(a.get("type_reel") or "")
                if not kind or a.get("frame_debut") in (None, ""):
                    continue
                t_ans = int(a["frame_debut"]) / fps
                best = None
                for e, p_ in zip(evs, est):
                    if e["type"].startswith(kind) and e["temps_jeu_s"] not in anchors and abs(p_["t_video_s"] - t_ans) <= 12:
                        if best is None or abs(p_["t_video_s"] - t_ans) < best[0]:
                            best = (abs(p_["t_video_s"] - t_ans), e["temps_jeu_s"])
                if best:
                    anchors[best[1]] = t_ans + start_s
        events, hyps = official_events(events, ref, per, sw["sifflets_s"], sw.get("sirene_s"), ball_xy, players,
                                       cfg, fps, start_s=start_s, anchors=anchors)
        n_conf = apply_confirmed(hyps, players)
        # R64 : numéros déduits de la feuille pour les identités suivies sans numéro lu (preuve dans le champ)
        from .official_ids import deduce_numbers
        from .reference import align_period
        evs_p = [e for e in ref["evenements"] if e["periode"] == per]
        Wa = [w - start_s for w in sw["sifflets_s"] if w >= start_s]
        placed_p, _ = align_period(evs_p, Wa, (sw["sirene_s"] - start_s) if sw.get("sirene_s") else None,
                                   ball_xy, players, cfg, fps)
        t_p = [anchors[e["temps_jeu_s"]] - start_s if e["temps_jeu_s"] in anchors else pp["t_video_s"]
               for e, pp in zip(evs_p, placed_p)]
        deduced = deduce_numbers(evs_p, t_p, players, ball_xy, cfg, fps)
        eff = ref.get("effectifs") or {}
        for dd in deduced:
            pl_ = players[dd["piste_id"]]
            if pl_.get("number") is not None:
                continue
            tc = cfg.team_a if dd["equipe"] == "A" else cfg.team_b
            pl_["number"] = dd["numero"]
            pl_["label"] = f"{tc.label}{dd['numero']}"
            pl_["numero_source"] = "déduit de la feuille officielle"
            pl_["nom_officiel"] = (eff.get(dd["equipe"], {}).get("joueuses") or {}).get(str(dd["numero"]))
        for p_ in players.values():
            if p_.get("number") is not None and not p_.get("nom_officiel"):
                p_["nom_officiel"] = (eff.get(p_.get("team"), {}).get("joueuses") or {}).get(str(p_["number"]))
        hyps = hyps + deduced
        (Path(out) / "identites_officielles.json").write_text(json.dumps(hyps, ensure_ascii=False, indent=1, default=float),
                                                               encoding="utf-8")
        log(f"      feuille officielle, période {per} : {sum(h['statut'] == 'confirmée' for h in hyps)} identité(s) "
            f"confirmée(s), {sum(h['statut'] == 'déduite' for h in hyps)} déduite(s), "
            f"{sum(h['statut'] == 'en suspens' for h in hyps)} en suspens ({n_conf} appliquée(s))")
    events = _drop_goal_dead_time(events, fps, start_s)
    # R66 : décision de l'arbitre lue autour de chaque coup de sifflet (avant / sifflet / reprise)
    from .whistles import classify as classify_whistles
    from .ball3d import _holder_timeline
    hold = _holder_timeline(players, ball_xy, fps, cfg=cfg)
    events = classify_whistles(events, W, hold, ball_xy, cfg, fps)
    log(f"      coups de sifflet lus : {sum(e.get('type') == 'coup de sifflet' for e in events)}")
    return events


def _drop_goal_dead_time(events, fps, start_s=0.0):
    """R65 : entre un but et la reprise au centre (et 10 s après), le ballon revient à l'équipe qui a encaissé :
    ce n'est ni une perte de balle ni un contre ni un tir caché. Les candidats déduits de la possession tombant
    dans cet intervalle sont retirés (vu sur Q2 : 3 « interceptions » autour de la reprise de 490,9 s)."""
    deduced = ("changement de possession", "changement de possession devant la cage", "règle des 28 s")
    wins = []
    for e in events:
        if e.get("type") == "tir" and e.get("issue") == "but":
            r = e.get("reprise_s")
            f1 = (float(r) - start_s + 10.0) * fps if r not in (None, "") else e["frame_debut"] + 30 * fps
            wins.append((e["frame_debut"] - 2 * fps, f1))
    return [e for e in events if not (e.get("source") in deduced and e.get("issue") != "but"
                                      and any(f0 <= e["frame_debut"] <= f1 for f0, f1 in wins))]


def _job_title(out):
    """Titre du fichier d'origine (titre.txt du job : « GWP CNM · Q2.mp4 »), pour y lire la période."""
    f = Path(out).parent / "titre.txt"
    return f.read_text(encoding="utf-8").strip() if f.exists() else ""


def _auto_sides(players, cfg, log=lambda *a: None):
    """Quel but chaque équipe défend dans CE fichier (les équipes changent de côté à la mi-temps).

    R56 : d'abord les JOUEUSES DE CHAMP aux moments où les deux équipes sont séparées, chacune dans sa moitié
    (sprint de début de période, remise en jeu après un but) : la couleur des bonnets de champ est fiable,
    alors que l'équipe des gardiennes (bonnet rouge pour les deux) ne l'est pas — sur Q2 GWP–CNM les
    gardiennes étaient interverties, ce qui inversait tirs, contre-attaques et buteuses. Les gardiennes sont
    ensuite rattachées à l'équipe qui défend leur cage. À défaut de moment séparé : gardiennes, puis équipe."""
    L = cfg.pool.length
    field = {"A": [], "B": []}
    n = 0
    for p in players.values():
        if p.get("team") in field and p.get("cls") != "GK" and p.get("traj") is not None:
            field[p["team"]].append(np.asarray(p["traj"], float)[:, 0])
            n = max(n, len(p["traj"]))
    votes = 0.0
    if field["A"] and field["B"] and n:
        def stack(lst):
            M = np.full((len(lst), n), np.nan)
            for i, x in enumerate(lst):
                M[i, :len(x)] = x
            return M
        XA, XB = stack(field["A"]), stack(field["B"])
        win = 30
        for f in range(0, n - win, win):
            xa, xb = XA[:, f:f + win], XB[:, f:f + win]
            xa, xb = xa[np.isfinite(xa)], xb[np.isfinite(xb)]
            if len(xa) < 20 or len(xb) < 20:
                continue
            la, lb = float(np.mean(xa < L / 2)), float(np.mean(xb < L / 2))
            if abs(la - lb) >= 0.6:                       # chacune dans sa moitié
                votes += (la - lb)
    a_left = None
    if abs(votes) >= 1.0:
        a_left = votes > 0
        src = "joueuses de champ séparées"
    else:
        med = {}
        for team in ("A", "B"):
            gk, allx = [], []
            for p in players.values():
                if p.get("team") != team:
                    continue
                xs = np.asarray(p["traj"], float)[:, 0]
                xs = xs[np.isfinite(xs)]
                (gk if p.get("cls") == "GK" else allx).extend(xs.tolist())
            srcx = gk if len(gk) > 100 else allx
            if srcx:
                med[team] = float(np.median(srcx))
        if "A" in med and "B" in med and abs(med["A"] - med["B"]) > 0.5:
            a_left = med["A"] < med["B"]
        elif "A" in med:
            a_left = med["A"] < L / 2
        src = "gardiennes"
    if a_left is None:
        return
    if a_left != cfg.team_a.defends_left_goal:
        log(f"      sens du jeu lu sur la vidéo ({src}) : l'équipe A défend le but de {'gauche' if a_left else 'droite'}")
    cfg.team_a.defends_left_goal = a_left
    cfg.team_b.defends_left_goal = not a_left
    if src.startswith("joueuses"):
        for p in players.values():
            if p.get("cls") != "GK" or p.get("traj") is None:
                continue
            xs = np.asarray(p["traj"], float)[:, 0]
            xs = xs[np.isfinite(xs)]
            if len(xs) < 30:
                continue
            gk_left = float(np.median(xs)) < L / 2
            team = "A" if gk_left == a_left else "B"
            if p.get("team") != team:
                log(f"      gardienne {p.get('label', '')} rattachée à l'équipe {team} (elle garde la cage de {'gauche' if gk_left else 'droite'})")
                p["team"] = team
                tc = cfg.team_a if team == "A" else cfg.team_b
                p["team_name"] = getattr(tc, "name", p.get("team_name"))
                num = p.get("number")
                p["label"] = f"G{tc.label}{num}" if num is not None else f"G{tc.label}"


class _BallWorldFilter:
    """R37 : écarte les « ballons » posés hors de l'eau ou immobiles DANS LE BASSIN. Avec une caméra qui
    pivote, le filtre en pixels ne voit pas qu'un plot jaune est fixe : sur Q1 réel, 88 % des détections de
    ballon étaient les plots jaunes de la plage (5–6 m) et les flotteurs jaunes de la ligne d'eau."""
    CELL = 0.5

    def __init__(self, L, W):
        self.L, self.W = float(L), float(W)
        self.x0, self.y0 = -3.0, -3.0
        self.grid = np.zeros((int((L + 6) / self.CELL) + 1, int((W + 8) / self.CELL) + 1), np.float32)

    def filter(self, balls, cam):
        self.grid *= 0.985                         # mémoire d'environ 65 images analysées
        keep = []
        for d in balls:
            try:
                P = cam.backproject_to_height(np.array([d.u, d.v], float), 0.1)
            except Exception:  # noqa: BLE001
                keep.append(d)
                continue
            if not np.all(np.isfinite(P)):
                keep.append(d)
                continue
            x, y = float(P[0]), float(P[1])
            if not (-0.5 <= x <= self.L + 0.5 and -0.8 <= y <= self.W + 0.3):
                continue                           # sur la plage ou derrière le bord : pas le ballon en jeu
            i, j = int((x - self.x0) / self.CELL), int((y - self.y0) / self.CELL)
            if not (0 <= i < self.grid.shape[0] and 0 <= j < self.grid.shape[1]):
                continue
            blk = self.grid[max(0, i - 1):i + 2, max(0, j - 1):j + 2]
            self.grid[i, j] += 1.0
            if blk.max() > 25:                     # vu au même endroit dans plus de ~40 % des images récentes
                continue
            keep.append(d)
        return keep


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


def apply_numbers(players, numbers, cfg):
    """R42 : numéros lus (par une personne, Claude ou le lecteur appris) sur des pistes : chaque piste prend son
    numéro, puis les pistes d'une même équipe portant le même numéro sont réunies en une seule joueuse (la plus
    longue garde ses positions quand deux pistes se recouvrent). « melange » : piste laissée telle quelle."""
    teams = {"A": cfg.team_a, "B": cfg.team_b}
    by_key = {}
    for pid, p in players.items():
        num = numbers.get(str(pid))
        if isinstance(num, int):
            by_key.setdefault((p["team"], p["cls"] == "GK", num), []).append(pid)
    out = {pid: p for pid, p in players.items()}
    for (team, gk, num), pids in by_key.items():
        pids = sorted(pids, key=lambda q: -int(np.isfinite(players[q]["traj"][:, 0]).sum()))
        keep = out[pids[0]]
        tr, px = keep["traj"].copy(), keep["pix"].copy() if keep.get("pix") is not None else None
        tids = list(keep.get("track_ids", []))
        for q in pids[1:]:
            o = out.pop(q)
            m = ~np.isfinite(tr[:, 0]) & np.isfinite(o["traj"][:, 0])
            tr[m] = o["traj"][m]
            if px is not None and o.get("pix") is not None:
                px[m] = o["pix"][m]
            tids += list(o.get("track_ids", []))
        tc = teams[team]
        keep.update({"traj": tr, "pix": px, "track_ids": tids, "number": num,
                     "label": (f"G{tc.label}{num}" if gk else f"{tc.label}{num}")})
    return out


def replay_ball(out_dir, log=print, min_score=None, start_min=0.8, numbers=None, effectif=True, reread=False):
    """R39 : rejoue seulement la partie ballon (suivi 2D, possession, vols, événements) à partir de
    etape_ballon.pkl. Réécrit ballon.csv et evenements.csv et met à jour les compteurs de resume.json.
    Les statistiques par joueuse (joueuses.csv) ne sont pas recalculées."""
    import pickle
    out = Path(out_dir)
    c = pickle.loads((out / "etape_ballon.pkl").read_bytes())
    cfg, vcam, players, fps = c["cfg"], c["vcam"], c["players"], c["fps"]
    n, f_start, stride, fps_src, start_s = c["n"], c["f_start"], c["stride"], c["fps_src"], c["start_s"]
    roster = None
    _id3 = {}
    done3 = False
    if effectif:
        try:   # R70 : effectif construit sur le raisonnement 3D (lectures enregistrées, sinon relues dans la vidéo)
            from tracking3d import identity as _identity
            cache = out / "lectures_numeros.json"
            reads = None if reread else c.get("lectures")     # R89b : relire = nouveau lecteur, même si l'étape a des lectures
            if reads:
                tid2pid = {t: pid for pid, p in players.items() for t in p.get("track_ids", [])}
                reads = [dict(r, pid=tid2pid.get(r["track"])) for r in reads if tid2pid.get(r.get("track")) is not None]
            elif cache.exists() and not reread:
                reads = json.loads(cache.read_text(encoding="utf-8"))
            else:
                reads = _identity.reread(out.parent, players, f_start, stride, log=log)
                cache.write_text(json.dumps(reads), encoding="utf-8")
            _auto_sides(players, cfg, lambda *a: None)
            p3, st3 = _identity.roster_3d(players, cfg, fps, n, reads, job_dir=out.parent, results_dir=out,
                                          f_start=f_start, stride=stride, start_s=start_s, log=log)
            if st3 is not None:
                players, roster, done3 = p3, st3, True
                _id3 = {k: st3.get(k) for k in ("lectures", "reponses_utilisatrice", "indices_feuille", "chaines",
                                                 "chaines_numerotees", "part_temps_numerote_pct", "joueuses_numerotees_3d")}
                (out / "effectif.json").write_text(json.dumps(roster, ensure_ascii=False, default=str), encoding="utf-8")
        except Exception as exc:  # noqa: BLE001
            log(f"      (identités 3D non calculées : {exc})")
    if effectif and not done3:
        # R43 : au plus 6 de champ + 1 gardienne par équipe ; numéros lus pris en compte dans le rangement
        from tracking3d.roster import consolidate
        players, roster = consolidate(players, cfg, fps, n, numbers=numbers, log=log)
        (out / "effectif.json").write_text(json.dumps(roster, ensure_ascii=False), encoding="utf-8")
    elif numbers:
        n0 = len(players)
        players = apply_numbers(players, numbers, cfg)
        log(f"      numéros appliqués : {n0} pistes -> {len(players)} joueuses")
    dets = c["ball_dets"]
    if min_score is not None:
        dets = [[b for b in fr if b.score >= min_score] for fr in dets]
    multi = len(cfg.ball.ranges) >= 2
    ball2d = track_ball_2d(dets, fps, start_min=start_min if multi else None)
    # P2-311 : même caméra pour le ballon et les joueuses (étape enregistrée avant la fusion : caméras absentes)
    poss_players = _players_in_virtual(players, c["cams"], vcam) if c.get("cams") else players
    holder = compute_possession(vcam, cfg, ball2d, poss_players, fps)
    ball3d, state, flights = reconstruct_ball(vcam, cfg, ball2d, holder, players, fps)
    if c.get("swapped") is not None or getattr(cfg, "profil", "local") != "local":      # mi-temps dans ce fichier : même classement que l'analyse (voir ``run``)
        events = classify_flights(flights, players, cfg, fps, c["swapped"])
    else:
        _auto_sides(players, cfg, log)
        flights = list(flights) + ball_moves(vcam, cfg, ball2d, players, fps, flights)
        _bxy = ball_ground_xy(vcam, cfg, ball2d)
        try:
            np.save(out / "ballon_sol.npy", _bxy.astype(np.float32))      # R55 : calage du chrono officiel
        except Exception:  # noqa: BLE001
            pass
        events = classify_flights_context(flights, players, cfg, fps, ball_xy=_bxy)
        events = derive_events(events, _bxy, cfg, fps)
        events = link_sequences(events, players, _bxy, cfg, fps)
        try:
            _vid = next(Path(out).parent.glob("video.*"), None)
            if _vid is not None:
                events = _audio_goals(_vid, Path(out), events, _bxy, players, cfg, fps, float(start_s), log)
        except Exception as exc:  # noqa: BLE001
            log(f"      (buts au son non lus : {exc})")
        try:
            from tracking3d.identity import merge_same_numbers
            _nm = merge_same_numbers(players, events, holder)
            if _nm:
                log(f"      joueuses réunies par numéro (feuille + raisonnement 3D) : {_nm}")
        except Exception as exc:  # noqa: BLE001
            log(f"      (réunion par numéro impossible : {exc})")
        try:
            from tracking3d.identity import credit_saves, fill_actors
            log(f"      actions attribuées à la joueuse la plus proche du ballon (R80) : {fill_actors(events, players, fps, ball_xy=_bxy)}")
            log(f"      arrêts crédités à la gardienne en poste (R80) : {credit_saves(events, players, cfg, fps)}")
        except Exception as exc:  # noqa: BLE001
            log(f"      (actions non attribuées : {exc})")
    for e in events:
        k3 = int(round(e.get("t_debut_s", 0) * fps))
        for role in ("de", "vers"):
            pid_ = e[role]
            if pid_ is None:
                continue
            a3 = players[pid_].get("num3d")
            if a3 is not None and 0 <= k3 < len(a3) and a3[k3] > 0:
                # R69 : numéro déduit à cet instant par le raisonnement 3D (prime sur le regroupement en effectif)
                pref = "G" if players[pid_].get("cls") == "GK" else ""
                e[f"numero_{role}_3d"] = int(a3[k3])
                e[role] = f"{pref}{(cfg.team_a if players[pid_]['team'] == 'A' else cfg.team_b).label}{int(a3[k3])}"
            else:
                e[role] = players[pid_]["label"]
        for role in ("arret_par", "contre_par"):        # R80 : gardienne qui arrête, défenseuse qui contre
            if isinstance(e.get(role), (int, np.integer)) and e[role] in players:
                e[role] = players[e[role]]["label"]
        e["t_debut_s"] = round(e["t_debut_s"] + start_s, 2)
    _write_csv(out / "evenements.csv", events)
    with open(out / "ballon.csv", "w", newline="", encoding="utf-8") as fh:
        wr = csv.writer(fh)
        wr.writerow(["frame", "t_s", "u_px", "v_px", "x_m", "y_m", "z_m", "etat", "porteuse"])
        for f in range(n):
            b = ball3d[f]
            wr.writerow([f_start + f * stride, round((f_start + f * stride) / fps_src, 3),
                         *(round(x, 1) if np.isfinite(x) else "" for x in ball2d[f, :2]),
                         *(round(x, 3) if np.isfinite(x) else "" for x in b), state[f],
                         players[holder[f]]["label"] if holder[f] != -1 else ""])
    # statistiques par joueuse et trajectoires (recalculées : les numéros peuvent avoir réuni des pistes)
    attack_right = {"A": cfg.team_a.defends_left_goal, "B": cfg.team_b.defends_left_goal}
    rows = []
    for pid, p in players.items():
        st, tf, present = player_stats(pid, p, cfg, fps, holder, attack_right)
        p["traj_filled"], p["present"] = tf, present
        rows.append({"id": pid, **st})
    rows.sort(key=lambda r: (r["equipe"], r["numero"] if r["numero"] is not None else 99))
    _write_csv(out / "joueuses.csv", rows)
    with open(out / "trajectoires.csv", "w", newline="", encoding="utf-8") as fh:
        wr = csv.writer(fh)
        wr.writerow(["frame", "t_s", "id", "joueuse", "equipe", "x_m", "y_m", "z_m"])
        for f in range(n):
            for pid, p in players.items():
                xy = p["traj_filled"][f]
                if p["present"][f] and np.isfinite(xy[0]):
                    wr.writerow([f_start + f * stride, round((f_start + f * stride) / fps_src, 3), pid, p["label"],
                                 p["team_name"], round(xy[0], 3), round(xy[1], 3), cfg.cap_height_m])
    try:      # R92 : position à l'image de chaque joueuse finale (diagnostic de la justesse des numéros affichés)
        keep = [pid for pid, p in players.items() if p.get("pix") is not None]
        if keep:
            np.savez_compressed(out / "pix_joueuses.npz", ids=np.array([str(k) for k in keep]),
                                labels=np.array([str(players[k].get("label") or "") for k in keep]),
                                pix=np.stack([np.asarray(players[k]["pix"], np.float32)[:, :3] for k in keep]),
                                f_start=f_start, stride=stride)
    except Exception:  # noqa: BLE001 - diagnostic seulement
        pass
    res = out / "resume.json"
    summary = json.loads(res.read_text(encoding="utf-8")) if res.exists() else {}
    summary["joueuses"] = rows
    summary["identites_3d"] = dict(_id3, actions_avec_joueuse=sum(1 for e in events if e.get("de")),
                                   actions_numero_3d=sum(1 for e in events if e.get("numero_de_3d") or e.get("numero_vers_3d")))
    summary.update({
        "ballon_detecte_pct": round(100 * float(np.isfinite(ball2d[:, 0]).mean()), 1),
        "ballon_localise_pct": round(100 * float(np.isfinite(ball3d[:, 0]).mean()), 1),
        "nb_passes": sum(e["type"] == "passe" for e in events),
        "nb_tirs": sum(e["type"] == "tir" for e in events),
        "nb_pertes": sum(e["type"] == "perte/interception" for e in events),
        "nb_buts": sum(e["type"] == "tir" and e.get("issue") == "but" for e in events),
        "nb_contre_attaques": sum(e["type"] == "contre-attaque" for e in events),
        "nb_coups_francs": sum(e["type"] == "coup franc" for e in events),
        "sprint": next((e.get("equipe") for e in events if e["type"] == "sprint"), None),
        "nb_changements_possession": sum(bool(e.get("changement_possession")) for e in events),
        "nb_fautes_offensives": sum(e.get("source") == "faute offensive" for e in events),
        "possession_equipes": team_possession(holder, players, fps),
        "ballon_rejoue": time.strftime("%Y-%m-%d %H:%M:%S"),
    })
    if roster:
        summary["effectif"] = {k: v for k, v in roster.items() if k != "composition"}
    res.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    res_out = {k: summary[k] for k in ("ballon_detecte_pct", "ballon_localise_pct", "nb_passes", "nb_tirs", "nb_pertes")}
    if roster:
        res_out["effectif"] = summary["effectif"]
    return res_out
