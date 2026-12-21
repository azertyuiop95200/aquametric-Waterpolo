"""P2-541 : relecture dense du bandeau autour des changements de score.

La première passe OCR lit au plus 96 images réparties sur toute la vidéo (une lecture toutes les ~25–50 s sur un
match complet) : chaque fenêtre de but est aussi large que l'écart entre deux lectures, et deux buts marqués entre deux
lectures (un de chaque côté) ne peuvent pas être séparés. Ici, on relit le bandeau au MILIEU de l'écart le plus large
entre deux lectures en jeu dont le score diffère, puis on recommence (dichotomie), dans un budget borné d'images.

Aucune lecture n'est inventée : seules des images réellement décodées et lues par l'OCR sont ajoutées ; le moteur de
score (``autonomous_engine``) applique ensuite ses règles habituelles (ralentis, pauses, pics d'OCR).
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable, Iterable

from services.broadcast_status import BREAK_RE, REPLAY_RE, fold, is_final_status

DEFAULT_BUDGET = 32
MIN_GAP_SECONDS = 4.0
PERIOD_BUDGET = 18  # 3 changements de période × ~4 lectures (50 s -> 4 s), plus quelques images sans lecture


def _blocked(row: dict) -> bool:
    if row.get("is_replay") or row.get("is_break") or row.get("is_final"):
        return True
    text = fold(str(row.get("normalized_text") or row.get("raw_text") or ""))
    return bool(REPLAY_RE.search(text) or is_final_status(text) or BREAK_RE.search(text))


def _replay(row: dict) -> bool:
    return bool(row.get("is_replay") or REPLAY_RE.search(fold(str(row.get("normalized_text") or row.get("raw_text") or ""))))


def _score(row: dict):
    h, a = row.get("home_score"), row.get("away_score")
    if h is None or a is None:
        return None
    try:
        return int(h), int(a)
    except (TypeError, ValueError):
        return None


def score_gaps(observations: list[dict], min_gap: float = MIN_GAP_SECONDS) -> list[tuple[float, float]]:
    """Écarts (début, fin) entre deux lectures en jeu consécutives dont le score diffère, plus larges que ``min_gap``."""
    live = [r for r in sorted(observations, key=lambda r: float(r.get("second", 0) or 0))
            if _score(r) is not None and not _blocked(r)]
    gaps = []
    for prev, row in zip(live, live[1:]):
        if _score(prev) == _score(row):
            continue
        start, end = float(prev.get("second", 0) or 0), float(row.get("second", 0) or 0)
        if end - start > min_gap:
            gaps.append((start, end))
    return gaps


def _anchor_gaps(observations: list[dict], min_gap: float) -> list[tuple[float, float]]:
    """P1-559 (c) : écarts entre deux lectures AVEC score dont le score diffère, en comptant aussi les écrans de pause /
    fin de match qui affichent un score (bornes de lecture seulement, jamais de but : le moteur de score garde ses règles).
    Un écart entre deux écrans de pause n'est pas relu (rien en jeu à y trouver)."""
    rows = [r for r in sorted(observations, key=lambda r: float(r.get("second", 0) or 0))
            if _score(r) is not None and not _replay(r)]
    gaps = []
    for prev, row in zip(rows, rows[1:]):
        if _score(prev) == _score(row) or (_blocked(prev) and _blocked(row)):
            continue
        start, end = float(prev.get("second", 0) or 0), float(row.get("second", 0) or 0)
        if end - start > min_gap:
            gaps.append((start, end))
    return gaps


def with_replays_marked(observations: list[dict]) -> list[dict]:
    """P0-870 : copies triées, ralentis sans mention « REPLAY » marqués comme le fera le moteur de score."""
    from services.autonomous_engine import _valid_score_rows, mark_unlabelled_replays
    rows = [dict(r) for r in observations]
    marked = _valid_score_rows([dict(r, _origin=i) for i, r in enumerate(rows)])
    mark_unlabelled_replays(marked)
    for row in marked:
        if row.get("is_replay"):
            rows[row["_origin"]]["is_replay"] = True
    return sorted(rows, key=lambda r: float(r.get("second", 0) or 0))


def _before_replay(gap: tuple[float, float], rows: list[dict]) -> tuple[float, float]:
    """Partie de l'écart à relire : le but est AVANT le premier ralenti lu dans l'écart (il montre l'action déjà jouée)."""
    inside = [float(r.get("second", 0) or 0) for r in rows if _replay(r) and gap[0] < float(r.get("second", 0) or 0) < gap[1]]
    return gap[0], min(inside, default=gap[1])


def refine_observations(
    observations: list[dict],
    read_at: Callable[[float], dict | None],
    *,
    budget: int = DEFAULT_BUDGET,
    min_gap: float = MIN_GAP_SECONDS,
) -> list[dict]:
    """Ajoute des lectures réelles par dichotomie dans les écarts où le score change. ``read_at(second)`` renvoie une
    observation (dict) ou ``None`` si l'image n'a pas donné de lecture exploitable. Retourne la liste complète triée."""
    rows = [dict(r) for r in observations]
    failed: set[tuple[float, float]] = set()
    spent = 0
    while spent < max(0, int(budget)):
        marked = with_replays_marked(rows)
        gaps = [_before_replay(g, marked) for g in _anchor_gaps(marked, min_gap)]
        gaps = [g for g in gaps if g[1] - g[0] > min_gap and g not in failed]
        if not gaps:
            break
        start, end = max(gaps, key=lambda g: g[1] - g[0])
        mid = round((start + end) / 2.0, 2)
        spent += 1
        obs = read_at(mid)
        if not obs or _score(obs) is None:
            # Image sans lecture (bandeau masqué, plan large) : on essaie les quarts avant d'abandonner l'écart.
            found = None
            for second in (round(start + (end - start) / 4.0, 2), round(end - (end - start) / 4.0, 2)):
                if spent >= budget:
                    break
                spent += 1
                cand = read_at(second)
                if cand and _score(cand) is not None:
                    found = cand
                    break
            if found is None:
                failed.add((start, end))
                continue
            obs = found
        obs = dict(obs)
        obs["refined"] = True
        rows.append(obs)
        if _blocked(obs) and _score(obs) is None and not _replay(obs):
            # Écran de pause sans score lisible : utile au moteur mais ne réduit pas l'écart.
            failed.add((start, end))
        elif _replay(obs):  # ralenti étiqueté : l'écart est abandonné (P1-559), y compris sa partie d'avant le ralenti
            failed.add((start, float(obs.get("second", 0) or 0)))
        # P1-559 (c) : avec un score lisible, il borne l'écart (la partie en jeu de chaque côté reste à relire) : une
        # pause entre deux lectures n'arrête plus la relecture des buts marqués juste avant ou juste après.
    return sorted(rows, key=lambda r: float(r.get("second", 0) or 0))


def period_gaps(observations: list[dict], min_gap: float = MIN_GAP_SECONDS) -> list[tuple[float, float]]:
    """P2-830 : écarts entre la dernière lecture d'une période et la première de la suivante, plus larges que
    ``min_gap``. Une période lue une seule fois et contredite des deux côtés (P1-811) n'ouvre pas d'écart, ni un ralenti,
    ni un retour en arrière (parties dans le désordre)."""
    from services.autonomous_engine import without_period_spikes
    rows = [r for r in without_period_spikes(observations) if r.get("period") in (1, 2, 3, 4) and not _replay(r)]
    gaps = []
    for prev, row in zip(rows, rows[1:]):
        start, end = float(prev.get("second", 0) or 0), float(row.get("second", 0) or 0)
        if int(row["period"]) > int(prev["period"]) and end - start > min_gap:
            gaps.append((start, end))
    return gaps


def refine_period_changes(
    observations: list[dict],
    read_at: Callable[[float], dict | None],
    *,
    budget: int = PERIOD_BUDGET,
    min_gap: float = MIN_GAP_SECONDS,
) -> list[dict]:
    """P2-830 : même dichotomie que les buts, aux changements de période. Avant, le début d'une période était la première
    lecture qui la montrait, jusqu'à ~50 s trop tard sur un match entier : une action du début de Q2 tombait en Q1.
    Lectures réelles uniquement ; une image sans période lisible (pause, bandeau masqué) n'est jamais interprétée :
    on lit alors aux quarts de l'écart, puis on s'arrête (l'écart restant est la pause elle-même)."""
    rows = [dict(r) for r in observations]
    failed: set[tuple[float, float]] = set()
    spent = 0
    while spent < max(0, int(budget)):
        gaps = [g for g in period_gaps(rows, min_gap) if g not in failed]
        if not gaps:
            break
        start, end = max(gaps, key=lambda g: g[1] - g[0])
        found = False
        for part in (0.5, 0.25, 0.75):
            if spent >= budget:
                break
            spent += 1
            obs = read_at(round(start + (end - start) * part, 2))
            if not obs:
                continue
            rows.append({**obs, "refined": True})
            if obs.get("period") in (1, 2, 3, 4) and not _replay(obs):
                found = True
                break
        if not found or (start, end) in period_gaps(rows, min_gap):
            failed.add((start, end))
    return sorted(rows, key=lambda r: float(r.get("second", 0) or 0))


def refine_video_observations(
    video_path: Path,
    rois: Iterable[dict],
    observations: list[dict],
    *,
    budget: int = DEFAULT_BUDGET,
) -> list[dict]:
    """Relecture dense sur une vidéo locale (mêmes zones de bandeau que la première passe)."""
    from services.scoreboard_ocr import ocr_available, read_frame_observation

    candidates = list(rois)[:3]  # 3ᵉ zone : complément d'un bandeau scindé (P1-542)
    if not candidates or not observations or not ocr_available():
        return list(observations)
    import cv2

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return list(observations)
    try:
        def read_at(second: float):
            obs = read_frame_observation(cap, second, candidates)
            return obs.to_dict() if obs is not None else None

        rows = refine_observations(observations, read_at, budget=budget)
        return refine_period_changes(rows, read_at, budget=min(PERIOD_BUDGET, max(0, int(budget))))
    finally:
        cap.release()
