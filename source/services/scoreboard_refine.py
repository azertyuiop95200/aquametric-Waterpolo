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
PERIOD_BUDGET = 30  # 3 changements de période + 4 engagements × ~4 lectures (50 s -> 4 s), plus quelques images sans lecture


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


HIDDEN_REPLAY_SPAN_S = 30.0  # but -> début du ralenti (~4-12 s) + durée du ralenti (~8-18 s)
HIDDEN_REPLAY_STEP_S = 5.0
HIDDEN_REPLAY_STEP_NO_CLOCK_S = 4.0
HIDDEN_REPLAY_PROOF_S = 18.0  # plus long qu'un ralenti : le chrono suivi seconde par seconde prouve le jeu en direct


def _live_clock_proof(before: dict, last: dict) -> bool:
    """Chrono qui avance EXACTEMENT comme la vidéo entre deux lectures : ni arrêt après un but, ni ralenti entre elles."""
    a, b = before.get("clock_seconds"), last.get("clock_seconds")
    if a is None or b is None or (before.get("period") or last.get("period")) != (last.get("period") or before.get("period")):
        return False
    elapsed = float(last.get("second", 0) or 0) - float(before.get("second", 0) or 0)
    return HIDDEN_REPLAY_PROOF_S <= elapsed <= 90 and abs((int(a) - int(b)) - elapsed) <= 1.5


def hidden_replay_checks(marked: list[dict]) -> list[tuple[float, list[float]]]:
    """P0-871 : ralenti sans mention pris pour la dernière lecture en jeu avant un but.

    Le chrono s'arrête à chaque but : au retour du direct, il montre l'instant du but et la fin du ralenti (chrono à peine
    plus haut, ancien score) s'enchaîne sans saut visible. Rien, dans les lectures déjà faites, ne distingue cette suite
    d'un but marqué juste après la dernière lecture : la fenêtre proposée était APRÈS le ralenti. Seule une lecture du
    nouveau score AVANT cette « dernière lecture » le montre. Pour chaque changement de score : (instant de la dernière
    lecture d'avant, instants à relire en remontant). Vide si le chrono prouve que le jeu était en direct."""
    scored = [r for r in marked if _score(r) is not None and not _replay(r)]
    live = [r for r in scored if not _blocked(r)]
    after = {}  # P1-881 : but à la sirène : le nouveau score n'est souvent lu que sur l'écran de pause ou de fin
    for before, row in zip(scored, scored[1:]):
        if not _blocked(before) and _blocked(row):
            after[id(before)] = row
    checks = []
    for i in range(1, len(live) + 1):
        prev = live[i - 1]
        row = after.get(id(prev)) or (live[i] if i < len(live) else prev)
        if _score(row) == _score(prev) and i < len(live):
            row = live[i]
        old, new = _score(prev), _score(row)
        if old == new or new[0] < old[0] or new[1] < old[1] or sum(new) - sum(old) > 3:
            continue
        at = float(prev.get("second", 0) or 0)
        floor, seen, proven = at - HIDDEN_REPLAY_SPAN_S, [], False
        for other in reversed(live[:i - 1]):
            second = float(other.get("second", 0) or 0)
            if _score(other) != old:
                lost = old[0] - _score(other)[0], old[1] - _score(other)[1]
                if min(lost) < 0 or sum(lost) > 2:
                    continue  # chiffre mal lu (« 7 » pris pour « 1 ») : pas le score d'avant
                floor = max(floor, second)
                break
            if at - second > 90:
                break
            proven = proven or _live_clock_proof(other, prev)
            seen.append(second)
        if proven:
            continue
        # D'abord 20 s plus tôt (preuve par le chrono en une lecture), puis en remontant ; jamais à côté d'une lecture faite.
        offsets = [20.0] + [k * HIDDEN_REPLAY_STEP_S for k in range(1, 7) if k != 4]
        if prev.get("clock_seconds") is None:
            # P1-881 : sans chrono, le nouveau score n'est visible que 4 à 10 s avant le ralenti ; un pas de 5 s le manquait.
            offsets = [k * HIDDEN_REPLAY_STEP_NO_CLOCK_S for k in range(1, 7)]
        elif row.get("clock_seconds") is None or int(row["clock_seconds"]) <= 1:
            # P1-881 : but juste avant la sirène : le ralenti déborde sur la pause, le chrono ne prouve plus rien.
            offsets += [k * HIDDEN_REPLAY_STEP_S - 2.5 for k in range(1, 6)]
        probes = [round(at - d, 2) for d in offsets if at - d > max(0.0, floor)]
        probes = [p for p in probes if all(abs(p - s) > 1.5 for s in seen)]
        if not probes and prev.get("clock_seconds") is None:  # P1-881 : dernier trou de plus de 4 s entre deux lectures
            near = [at] + [s for s in seen if s >= at - HIDDEN_REPLAY_SPAN_S + 5.0]
            probes = [round((a + b) / 2.0, 2) for a, b in zip(near, near[1:]) if a - b > HIDDEN_REPLAY_STEP_NO_CLOCK_S]
        if probes:
            checks.append((at, probes))
    return checks


REPLAY_DOUBT_WINDOW_S = 12.0


def replay_doubts(marked: list[dict]) -> set[float]:
    """P1-884 : instants (dernière lecture de l'ancien score) d'où part une fenêtre étroite que rien ne prouve : ni chrono
    qui suit la vidéo, ni images assez rapprochées juste avant pour voir le nouveau score avant un ralenti (images d'une
    capture YouTube en 4 vues ×2 espacées de 6 s, par exemple). La fenêtre n'est pas changée : le doute est écrit."""
    live = [r for r in marked if _score(r) is not None and not _blocked(r)]
    doubts = set()
    for i in range(2, len(live)):
        prev, row = live[i - 1], live[i]
        old, new = _score(prev), _score(row)
        at = float(prev.get("second", 0) or 0)
        if old == new or new[0] < old[0] or new[1] < old[1] or float(row.get("second", 0) or 0) - at > REPLAY_DOUBT_WINDOW_S:
            continue
        before = [r for r in live[:i - 1] if at - float(r.get("second", 0) or 0) <= 90 and _score(r) == old]
        if not before or any(_live_clock_proof(r, prev) for r in before):
            continue
        times = [t for t in (float(r.get("second", 0) or 0) for r in marked) if at - 24.0 <= t <= at]
        times = sorted({*times, at - 24.0})
        if max((b - a for a, b in zip(times, times[1:])), default=0.0) > HIDDEN_REPLAY_STEP_NO_CLOCK_S + 0.5:
            doubts.add(round(at, 2))
    return doubts


def _near_known_score(obs: dict, marked: list[dict]) -> bool:
    """Score lu déjà vu ailleurs dans le match (sinon : chiffre probablement mal lu)."""
    return any(_score(r) == _score(obs) for r in marked if not _blocked(r))


def refine_observations(
    observations: list[dict],
    read_at: Callable[[float], dict | None],
    *,
    budget: int = DEFAULT_BUDGET,
    min_gap: float = MIN_GAP_SECONDS,
    replay_budget: int = 0,
) -> list[dict]:
    """Ajoute des lectures réelles par dichotomie dans les écarts où le score change. ``read_at(second)`` renvoie une
    observation (dict) ou ``None`` si l'image n'a pas donné de lecture exploitable. Retourne la liste complète triée.
    ``replay_budget`` : lectures de plus pour chercher les ralentis sans mention (P0-871), une fois les écarts resserrés."""
    rows = [dict(r) for r in observations]
    failed: set[tuple[float, float]] = set()
    probed: set[float] = set()
    retry: list[float] = []
    spent = 0
    budget = max(0, int(budget))
    replay_budget = max(0, int(replay_budget)) if budget else 0
    budget += replay_budget
    while spent < budget:
        marked = with_replays_marked(rows)
        gaps = [_before_replay(g, marked) for g in _anchor_gaps(marked, min_gap)]
        gaps = [g for g in gaps if g[1] - g[0] > min_gap and g not in failed]
        if not gaps:
            probe = retry.pop() if retry else next(
                (p for _at, probes in hidden_replay_checks(marked) for p in probes if p not in probed), None) if replay_budget else None
            if probe is None:
                break
            spent += 1
            obs = read_at(probe)
            if obs:
                rows.append({**obs, "refined": True})
            if probe not in probed and (not obs or _score(obs) is None or not _near_known_score(obs, marked)):
                retry.append(round(probe + 2.0, 2))  # image illisible ou mal lue : une seconde image juste à côté
                probed.add(retry[-1])
            probed.add(probe)
            continue
        start, end = max(gaps, key=lambda g: g[1] - g[0])
        mid = round((start + end) / 2.0, 2)
        spent += 1
        obs = read_at(mid)
        if not obs or _score(obs) is None:
            # Image sans lecture (bandeau masqué, plan large) : on essaie les quarts, puis les bords d'un écart encore
            # large (P1-881 : ralenti plein écran de ~15 s, fenêtre laissée à 30–40 s), avant d'abandonner l'écart.
            found = None
            width = end - start
            for part in (0.25, 0.75) + ((0.125, 0.875) if replay_budget and width / 8.0 >= 2.0 else ()):
                second = round(start + width * part, 2)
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
        elif _replay(obs) and not replay_budget:  # ralenti étiqueté : écart abandonné (P1-559), partie d'avant comprise
            failed.add((start, float(obs.get("second", 0) or 0)))
        # P0-871 : avec ``replay_budget``, la partie d'AVANT le ralenti étiqueté reste à relire (le but y est).
        # P1-559 (c) : avec un score lisible, il borne l'écart (la partie en jeu de chaque côté reste à relire) : une
        # pause entre deux lectures n'arrête plus la relecture des buts marqués juste avant ou juste après.
    return sorted(rows, key=lambda r: float(r.get("second", 0) or 0))


def period_gaps(observations: list[dict], min_gap: float = MIN_GAP_SECONDS) -> list[tuple[float, float]]:
    """P2-830 : écarts entre la dernière lecture d'une période et la première de la suivante, plus larges que
    ``min_gap``. Une période lue une seule fois et contredite des deux côtés (P1-811) n'ouvre pas d'écart, ni un ralenti,
    ni un retour en arrière (parties dans le désordre)."""
    from services.autonomous_engine import without_period_spikes
    ordered = without_period_spikes(observations)
    rows = [r for r in ordered if r.get("period") in (1, 2, 3, 4) and not _replay(r)]
    breaks = [float(r.get("second", 0) or 0) for r in ordered if _blocked(r) and not _replay(r) and r.get("period") not in (1, 2, 3, 4)]
    gaps = []
    for prev, row in zip(rows, rows[1:]):
        start, end = float(prev.get("second", 0) or 0), float(row.get("second", 0) or 0)
        # P1-874 : écran de pause lu entre les deux : la période suivante commence après lui.
        start = max([start, *(b for b in breaks if start < b < end)])
        if int(row["period"]) > int(prev["period"]) and end - start > min_gap:
            gaps.append((start, end))
    return gaps


def _kick_off_gaps(observations: list[dict], min_gap: float) -> list[tuple[float, float]]:
    """P1-874 : écarts entre la dernière lecture du chrono plein (« Q2 8:00 » affiché pendant la pause) et la première du
    chrono en marche : l'engagement est entre les deux."""
    from services.autonomous_engine import without_period_spikes
    rows = [r for r in without_period_spikes(observations)
            if r.get("period") in (1, 2, 3, 4) and r.get("clock_seconds") is not None and not _blocked(r)]
    gaps = []
    for prev, row in zip(rows, rows[1:]):
        full, clock = int(prev["clock_seconds"]), int(row["clock_seconds"])
        start, end = float(prev.get("second", 0) or 0), float(row.get("second", 0) or 0)
        if prev["period"] == row["period"] and full >= 240 and full % 60 == 0 and full - 90 <= clock < full and end - start > min_gap:
            if not any(r["period"] == prev["period"] and int(r["clock_seconds"]) > full for r in rows):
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
        gaps = [g for g in period_gaps(rows, min_gap) + _kick_off_gaps(rows, min_gap) if g not in failed]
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
            if not _replay(obs) and (obs.get("period") in (1, 2, 3, 4) or _blocked(obs)):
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
    replay_budget: int = 0,
    time_offset: float = 0.0,
    time_scale: float = 1.0,
) -> list[dict]:
    """Relecture dense sur une vidéo locale (mêmes zones de bandeau que la première passe). ``observations`` en secondes
    de match : instant du fichier × ``time_scale`` + ``time_offset`` (capture lue en accéléré, P1-882)."""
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
            obs = read_frame_observation(cap, max(0.0, (second - time_offset) / time_scale), candidates)
            return {**obs.to_dict(), "second": round(float(second), 2)} if obs is not None else None

        rows = refine_observations(observations, read_at, budget=budget, replay_budget=replay_budget)
        return refine_period_changes(rows, read_at, budget=min(PERIOD_BUDGET, max(0, int(budget))))
    finally:
        cap.release()
