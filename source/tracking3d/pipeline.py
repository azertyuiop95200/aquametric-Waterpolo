"""Orchestration : vidéo -> détections -> pistes -> identités -> ballon 3D -> statistiques."""
from __future__ import annotations

import csv
import json
import time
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
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    f_start = int(start_s * fps)
    f_end = total if end_s is None else min(total, int(end_s * fps))
    cap.set(cv2.CAP_PROP_POS_FRAMES, f_start)
    n = f_end - f_start
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)); h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    if (w, h) != tuple(cam.image_size):
        raise ValueError(f"Calibration faite en {cam.image_size}, vidéo en {(w, h)} : recalibrer.")

    det = Detector(cam, cfg, yolo)
    # caméra mobile : le ballon est suivi dans une caméra « virtuelle » fixe (même centre optique),
    # où ses positions d'une image à l'autre restent comparables.
    vcam = _virtual_camera(track, start_s, (f_end - 1) / fps) if track is not None else cam
    samples = []
    for f in np.linspace(f_start, f_end - 1, 40).astype(int):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(f))
        ok, fr = cap.read()
        if ok:
            samples.append(fr)
    n_static = det.warmup(samples)
    del samples
    cap.set(cv2.CAP_PROP_POS_FRAMES, f_start)
    log(f"      {n_static} zones jaunes fixes ignorées pour le ballon")
    trk = MultiTracker(cfg, fps)
    ball_dets = []
    t0 = time.time()
    n_ocr = 0
    log(f"[1/4] Détection + tracking sur {n} images ({n / fps:.0f} s de vidéo, {fps:.2f} i/s)")
    for k in range(n):
        ok, frame = cap.read()
        if not ok:
            n = k
            break
        if track is not None:
            cam_k = track.camera_at((f_start + k) / fps)
            if k % 2 == 0:
                det.set_camera(cam_k)
            else:
                det.cam = cam_k
        dets = det.detect(frame)
        trk.step(k, dets)
        balls = [d for d in dets if d.cls == "ball"]
        if track is not None:
            balls = [_to_virtual(d, cam_k, vcam) for d in balls]
        ball_dets.append(balls)
        if ocr and k % cfg.ocr_every_n_frames == 0:
            for t in trk.tracks:
                if t.dead or not t.confirmed or not t.frames or t.frames[-1][0] != k or not t.frames[-1][6]:
                    continue
                _, _, _, u, v, r, _ = t.frames[-1]
                last = [x[1] for x in t.numbers[-6:]]
                settled = len(last) == 6 and len(set(last)) == 1
                if settled and k % int(2 * fps) >= cfg.ocr_every_n_frames:
                    continue          # identité stable : simple vérification toutes les 2 s
                if r >= cfg.ocr_min_cap_radius_px:
                    res = read_number(frame, u, v, r, t.cls, cfg.roster_numbers)
                    n_ocr += 1
                    if res:
                        t.numbers.append((k, res[0], res[1]))
        if k % 25 == 0:
            prog(5 + 75 * k / max(n, 1), f"Détection et tracking : {k}/{n} images")
        if k % 250 == 0 and k:
            el = time.time() - t0
            log(f"      {k}/{n} images  ({k / el:.1f} i/s, reste ~{(n - k) / (k / el) / 60:.1f} min)")
    cap.release()

    prog(80, "Identification des joueuses")
    log("[2/4] Recollage des fragments et identification")
    tracks = split_on_number_change(trk.finished_tracks(), trk, fps)
    groups = merge_by_number(dedupe_groups(stitch_tracks(tracks, cfg, fps)))
    players = _build_players(groups, cfg, fps, n, identities)
    log(f"      {len(tracks)} fragments -> {len(players)} joueuses identifiées "
        f"({sum(p['number'] is not None for p in players.values())} avec numéro lu ; {n_ocr} lectures OCR)")

    prog(84, "Ballon : possession et reconstruction 3D")
    log("[3/4] Ballon : suivi, possession, reconstruction 3D")
    ball2d = track_ball_2d(ball_dets, fps)
    holder = compute_possession(vcam, cfg, ball2d, players, fps)
    ball3d, state, flights = reconstruct_ball(vcam, cfg, ball2d, holder, players, fps)
    events = classify_flights(flights, players, cfg, fps)
    for e in events:
        e["de"] = players[e["de"]]["label"] if e["de"] is not None else None
        e["vers"] = players[e["vers"]]["label"] if e["vers"] is not None else None
        e["t_debut_s"] = round(e["t_debut_s"] + start_s, 2)

    prog(88, "Statistiques et exports")
    log("[4/4] Statistiques et exports")
    attack_right = {"A": cfg.team_a.defends_left_goal, "B": cfg.team_b.defends_left_goal}
    rows, heat = [], {}
    for pid, p in players.items():
        st, tf, present = player_stats(pid, p, cfg, fps, holder, attack_right)
        p["traj_filled"], p["present"] = tf, present
        rows.append({"id": pid, **st})
        heat[p["label"]] = heatmap(tf, present, cfg)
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
                    wr.writerow([f + f_start, round((f + f_start) / fps, 3), pid, p["label"], p["team_name"],
                                 round(xy[0], 3), round(xy[1], 3), cfg.cap_height_m])
    with open(out / "ballon.csv", "w", newline="", encoding="utf-8") as fh:
        wr = csv.writer(fh)
        wr.writerow(["frame", "t_s", "u_px", "v_px", "x_m", "y_m", "z_m", "etat", "porteuse"])
        for f in range(n):
            b = ball3d[f]
            wr.writerow([f + f_start, round((f + f_start) / fps, 3),
                         *(round(x, 1) if np.isfinite(x) else "" for x in ball2d[f, :2]),
                         *(round(x, 3) if np.isfinite(x) else "" for x in b), state[f],
                         players[holder[f]]["label"] if holder[f] != -1 else ""])
    summary = {
        "video": str(video), "fps": fps, "debut_s": start_s, "duree_s": round(n / fps, 1),
        "calibration_erreur_px": cam.reproj_error_px if track is None else None,
        "calibration": track.quality if track is not None else {"methode": "manuelle"},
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
            ok, frame = cap.read()
            if not ok:
                break
            if track is None:
                vw.write(draw_overlay(frame, f, players, ball2d, ball3d, state, cam, cfg, fps))
            else:
                cam_f = track.camera_at((f_start + f) / fps)
                b2 = ball2d.copy()
                for kk in range(max(0, f - 8), f + 1):
                    if np.isfinite(b2[kk, 0]):
                        b2[kk, :2] = _reproject(vcam, cam_f, b2[kk, :2])
                vw.write(draw_overlay(frame, f, players, b2, ball3d, state, cam_f, cfg, fps))
        vw.release()
        cap.release()
    prog(100, "Terminé")
    log(f"Terminé en {(time.time() - t0) / 60:.1f} min -> {out}")
    return {"players": players, "ball2d": ball2d, "ball3d": ball3d, "state": state, "holder": holder,
            "flights": flights, "events": events, "rows": rows, "fps": fps, "n": n}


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
    return d[:2] / d[2]


def _to_virtual(d, cam_k: Camera, vcam: Camera):
    from dataclasses import replace
    u, v = _reproject(cam_k, vcam, [d.u, d.v])
    return replace(d, u=float(u), v=float(v), r_px=float(d.r_px * vcam.K[0, 0] / cam_k.K[0, 0]))


def _build_players(groups, cfg, fps, n, identities):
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
            mx = np.nanmedian(traj[:, 0])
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
