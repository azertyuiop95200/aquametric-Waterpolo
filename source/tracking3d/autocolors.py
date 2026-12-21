"""Couleurs des bonnets et du ballon devinées sur la vidéo, pour un lancement sans écran de réglages.

On échantillonne des images du segment, on garde la zone du plan d'eau (et une marge au-dessus, où dépassent les
têtes), puis on compte pour chaque couleur de bonnet connue les petites taches de la taille d'un bonnet. Les deux
couleurs les plus fréquentes (hors couleurs trop proches l'une de l'autre) donnent les équipes ; le ballon est la
couleur de ballon connue la plus présente, en évitant la couleur d'une équipe.

Le résultat donne aussi un niveau de confiance : en dessous, le rapport de match le signale au lieu de présenter des
statistiques fragiles comme sûres.
"""
from __future__ import annotations

import cv2
import numpy as np

from .video import open_video

# Couleurs trop proches pour être distinguées l'une de l'autre par plages HSV : jamais choisies ensemble.
_SAME_FAMILY = [{"bleu", "bleu_fonce"}, {"noir", "bleu_fonce"}]
WORK_W = 960


def _water_zone(bgr):
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    water = cv2.inRange(hsv, (70, 60, 60), (100, 255, 255))      # pixels d'eau, sans fermeture
    # les bonnets sont entourés d'eau : on ferme fortement le masque pour les inclure dans la zone
    zone = cv2.morphologyEx(water, cv2.MORPH_CLOSE, np.ones((41, 41), np.uint8))
    zone = cv2.erode(zone, np.ones((5, 5), np.uint8))               # pas les bords du bassin
    return hsv, zone, water


def _blobs(mask, min_area, max_area):
    n, _, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    if n <= 1:
        return 0
    a = stats[1:, cv2.CC_STAT_AREA]
    w = stats[1:, cv2.CC_STAT_WIDTH]
    h = stats[1:, cv2.CC_STAT_HEIGHT]
    ok = (a >= min_area) & (a <= max_area) & (np.maximum(w, h) <= 3 * np.maximum(1, np.minimum(w, h)))
    return int(ok.sum())


def _mask(hsv, ranges):
    m = np.zeros(hsv.shape[:2], np.uint8)
    for r in ranges:
        m |= cv2.inRange(hsv, tuple(int(x) for x in r[:3]), tuple(int(x) for x in r[3:]))
    return m


# P1-521 : surface minimale (pixels, image ramenée à 960 de large) d'une tache comptée comme ballon. Toute vidéo réelle
# est compressée (H.264 4:2:0 : couleur stockée par blocs de 2×2 pixels) ; les franges colorées au bord des objets
# rouges ou sombres donnent des taches de 1 à 4 pixels dans la plage « rose », assez nombreuses pour faire choisir un
# ballon rose à la place du ballon jaune réellement présent (constaté sur la vidéo synthétique réencodée en H.264).
# Un ballon (22 cm) au fond d'un bassin de 25 m filmé en 960 px de large fait au moins ~3 px de diamètre (> 6 px²).
BALL_MIN_AREA = 6


def score_frame(bgr, cap_colors: dict, ball_colors: dict):
    h0, w0 = bgr.shape[:2]
    if w0 > WORK_W:
        bgr = cv2.resize(bgr, (WORK_W, int(h0 * WORK_W / w0)), interpolation=cv2.INTER_AREA)
    hsv, zone, water = _water_zone(bgr)
    if zone.mean() < 255 * 0.05:          # pas de plan d'eau visible (gros plan, public…)
        return None
    inside = cv2.bitwise_and(zone, cv2.bitwise_not(water))
    scale = (bgr.shape[1] / 960.0) ** 2
    caps = {k: _blobs(_mask(hsv, v) & inside, 6 * scale, 400 * scale) for k, v in cap_colors.items()}
    balls = {k: _blobs(_mask(hsv, v) & inside, BALL_MIN_AREA * scale, 120 * scale) for k, v in ball_colors.items()}
    return caps, balls


def _compatible(a, b):
    return a != b and not any({a, b} <= fam for fam in _SAME_FAMILY)


# Couleur large -> couleur étroite de la même famille. « bleu foncé » attrape aussi les lignes noires du fond et
# les ombres : si la couleur étroite est assez présente, c'est elle qui décrit vraiment les bonnets.
_NARROWER = {"bleu_fonce": "bleu"}
NARROW_SHARE = 0.3


# P0-887 : la plage « tricolore » cherche les panneaux rouges du ballon, donc aussi le bonnet rouge des deux gardiennes, la
# peau et les franges de compression : sur des vidéos au ballon jaune elle comptait 2 à 5 taches par image et gagnait
# toujours. Une autre couleur de ballon vue dans au moins cette part des images lui est préférée, avec un avertissement.
BALL_SEEN_SHARE = 0.5


def choose(cap_scores: dict, ball_scores: dict, n_frames: int = 0) -> dict:
    cap_scores = dict(cap_scores)
    for broad, narrow in _NARROWER.items():
        if broad in cap_scores and narrow in cap_scores and \
                cap_scores[narrow] >= NARROW_SHARE * cap_scores[broad] and cap_scores[broad] > cap_scores[narrow]:
            cap_scores[narrow], cap_scores[broad] = cap_scores[broad], cap_scores[narrow]
    ranked = sorted(cap_scores, key=lambda k: -cap_scores[k])
    a = ranked[0]
    b = next((k for k in ranked[1:] if _compatible(a, k)), None) or ranked[1]
    tot = sum(cap_scores.values()) or 1
    share = (cap_scores[a] + cap_scores[b]) / tot
    balance = min(cap_scores[a], cap_scores[b]) / max(1, max(cap_scores[a], cap_scores[b]))
    ball_rank = sorted(ball_scores, key=lambda k: -ball_scores[k])
    ball = next((k for k in ball_rank if k not in (a, b) and ball_scores[k]), None) or \
        next((k for k in ball_rank if k not in (a, b)), ball_rank[0])
    warnings = []
    if ball == "tricolore" and n_frames:
        other = next((k for k in ball_rank if k not in (a, b, "tricolore", "autre")
                      and ball_scores[k] >= BALL_SEEN_SHARE * n_frames), None)
        if other:
            ball = other
            warnings.append(f"Ballon supposé « {ball} » : le rouge vu peut être celui des bonnets de gardienne. Si le ballon "
                            "est tricolore (blanc / rouge / bleu), corriger la couleur dans les réglages.")
    if ball in (a, b):
        warnings.append(f"Ballon et bonnets « {ball} » de même couleur : détection du ballon peu fiable.")
    if not ball_scores.get(ball) and "autre" in ball_scores:
        # aucune couleur de ballon connue n'apparaît : ballon d'une autre couleur -> repérage par contraste
        ball = "autre"
        warnings.append("Couleur du ballon non reconnue : repérage par contraste avec l'eau puis tri appris.")
    elif not ball_scores.get(ball):
        warnings.append("Ballon presque jamais vu dans les images échantillonnées.")
    confidence = "bonne" if share >= 0.6 and balance >= 0.3 else ("moyenne" if share >= 0.4 else "faible")
    if confidence != "bonne":
        warnings.append("Couleurs des bonnets incertaines : vérifier les réglages si les équipes semblent mélangées.")
    return {"team_a_color": a, "team_b_color": b, "ball_color": ball, "confidence": confidence,
            "cap_scores": cap_scores, "ball_scores": ball_scores, "warnings": warnings}


def infer_colors(video, cap_colors: dict, ball_colors: dict, start_s: float = 0.0, end_s: float | None = None,
                 n_frames: int = 24) -> dict:
    """Couleurs de bonnets et de ballon les plus probables. Lève ValueError si la vidéo est illisible."""
    cap = open_video(video)
    if not cap.isOpened():
        raise ValueError("Vidéo illisible.")
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    from .videoinfo import duration_s
    dur = duration_s(cap, fps) or 0.0  # P2-201 : enregistrement sans durée = inconnue, jamais négative
    end = min(end_s or dur, dur) if dur else (end_s or 60.0)
    times = np.linspace(start_s + 0.05 * (end - start_s), end - 0.05 * (end - start_s), n_frames)
    caps_tot = {k: 0 for k in cap_colors}
    balls_tot = {k: 0 for k in ball_colors}
    used = 0
    for t in times:
        cap.set(cv2.CAP_PROP_POS_MSEC, float(t) * 1000.0)
        ok, frame = cap.read()
        if not ok:
            continue
        res = score_frame(frame, cap_colors, ball_colors)
        if res is None:
            continue
        used += 1
        for k, v in res[0].items():
            caps_tot[k] += v
        for k, v in res[1].items():
            balls_tot[k] += v
    cap.release()
    if not used:
        raise ValueError("Aucune image exploitable (plan d'eau non visible) pour reconnaître les bonnets.")
    out = choose(caps_tot, balls_tot, used)
    out["images_utilisees"] = used
    return out
