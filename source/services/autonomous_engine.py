"""Autonomous evidence interpreter.

This layer converts low-level visual/OCR observations into candidates. It never
fabricates player/ball events. A goal candidate can only come from a stable
scoreboard increment; visual activity alone can never create or duplicate a goal.
Replay/break/final observations and period resets are excluded from goal counting.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Any
import re

from services.broadcast_status import BREAK_RE, REPLAY_RE, fold, is_final_status, is_shootout_status


@dataclass
class AutoCandidate:
    second: float
    event_type: str
    confidence: float
    confidence_label: str
    summary: str
    evidence: dict[str, Any]

    def to_dict(self):
        return asdict(self)


def confidence_label(value: float) -> str:
    if value >= 0.88:
        return "HIGH"
    if value >= 0.68:
        return "MODERATE"
    return "LOW"


def _valid_score_rows(obs: list[dict]) -> list[dict]:
    rows = []
    for raw in sorted(obs, key=lambda x: float(x.get("second", 0))):
        h, a = raw.get("home_score"), raw.get("away_score")
        if h is None or a is None:
            continue
        try:
            current = (int(h), int(a))
        except (TypeError, ValueError):
            continue
        if not (0 <= current[0] <= 40 and 0 <= current[1] <= 40):
            continue
        row = dict(raw)
        row["home_score"], row["away_score"] = current
        rows.append(row)
    return rows


def _same_period(a: dict, b: dict) -> bool:
    pa, pb = a.get("period"), b.get("period")
    return pa is None or pb is None or int(pa) == int(pb)


def _status_kind(row: dict) -> str:
    if row.get("is_replay"):
        return "replay"
    if row.get("is_break"):
        return "break"
    if row.get("is_final"):
        return "final"
    text = fold(str(row.get("normalized_text") or row.get("raw_text") or ""))
    if REPLAY_RE.search(text):
        return "replay"
    if is_final_status(text):
        return "final"
    if BREAK_RE.search(text):
        return "break"
    return "live_or_unknown"


def _status_blocked(row: dict) -> bool:
    return _status_kind(row) in {"replay", "break", "final"}


def _score_state_confirmed(rows: list[dict], index: int, horizon: int = 3) -> bool:
    """Require nearby scoreboard support before treating an increment as a goal.

    This rejects single OCR spikes. A later equal score or a later monotonic score
    that necessarily contains the candidate state counts as confirmation. A later
    lower live-looking score immediately disproves the candidate, so a one-frame
    OCR spike cannot be retroactively "confirmed" by a genuinely later goal.
    """
    row = rows[index]
    h, a = int(row["home_score"]), int(row["away_score"])
    period = row.get("period")
    seen = 0
    for later in rows[index + 1:]:
        if seen >= max(1, horizon):
            break
        if _status_blocked(later):
            # P1-540 : un ralenti / une pause ne consomme pas l'horizon (avant, trois images de ralenti juste après le
            # but suffisaient à rendre le but « non confirmé »).
            continue
        seen += 1
        lp = later.get("period")
        if period is not None and lp is not None and int(lp) != int(period):
            break
        lh, la = int(later["home_score"]), int(later["away_score"])
        if lh < h or la < a:
            return False
        if (lh, la) == (h, a):
            return True
        if lh >= h and la >= a and (lh - h) + (la - a) <= 2:
            return True
    return False


def _initial_spike(rows: list[dict], index: int, horizon: int = 3) -> bool:
    """Lecture (avant toute référence) contredite juste après par une lecture plus basse RELUE à l'identique (pas une
    lecture plus basse isolée, qui serait elle-même un pic d'OCR)."""
    h, a = int(rows[index]["home_score"]), int(rows[index]["away_score"])
    seen = 0
    for j in range(index + 1, len(rows)):
        later = rows[j]
        if _status_blocked(later):
            continue
        seen += 1
        if seen > horizon:
            break
        lh, la = int(later["home_score"]), int(later["away_score"])
        if (lh < h or la < a) and _jump_confirmed(rows, j, needed=1, horizon=horizon):
            return True
    return False


def _jump_confirmed(rows: list[dict], index: int, needed: int = 2, horizon: int = 4) -> bool:
    """Score relu à l'identique ``needed`` fois parmi les ``horizon`` lectures suivantes, sans lecture plus basse."""
    target = (int(rows[index]["home_score"]), int(rows[index]["away_score"]))
    same = 0
    for later in rows[index + 1:index + 1 + horizon]:
        if _status_blocked(later):
            continue
        score = (int(later["home_score"]), int(later["away_score"]))
        if score[0] < target[0] or score[1] < target[1]:
            return False
        if score == target:
            same += 1
            if same >= needed:
                return True
    return False


REWIND_WINDOW_S = 45.0


def _clock(row: dict):
    try:
        return None if row.get("clock_seconds") is None else int(row["clock_seconds"])
    except (TypeError, ValueError):
        return None


def _forget_impossible_low_clocks(rows: list[dict]) -> None:
    """P1-872 : chrono lu trop BAS une seule fois (« 1:08, 0:00, 1:08 ») : oublié (le score lu est gardé).

    Il devenait la référence : toutes les vraies lectures suivantes, au chrono plus haut, étaient prises pour un ralenti
    pendant 45 s et le but proposé à côté. Exigé : descente plus rapide que la vidéo (sinon : dernière lecture en direct
    avant un ralenti), et lectures d'avant et d'après qui s'accordent entre elles. Un chrono trop
    HAUT n'est pas touché : c'est justement la trace d'un ralenti."""
    live = [r for r in rows if not _status_blocked(r) and _clock(r) is not None]
    for prev, row, after in zip(live, live[1:], live[2:]):
        if _clock(prev) is None or _clock(row) is None or not (_same_period(prev, row) and _same_period(row, after) and _same_period(prev, after)):
            continue
        elapsed = float(after.get("second", 0) or 0) - float(prev.get("second", 0) or 0)
        too_fast = _clock(prev) - _clock(row) > float(row.get("second", 0) or 0) - float(prev.get("second", 0) or 0) + 3
        if too_fast and -3 <= _clock(prev) - _clock(after) <= elapsed + 3 and _clock(row) < _clock(after) - 3:
            row["clock_rejected"], row["clock_seconds"] = row["clock_seconds"], None


REPLAY_MAX_S = 25.0


def _mark_clock_rewind_replays(rows: list[dict]) -> None:
    """P1-540 : ralenti SANS mention « REPLAY » qui rediffuse l'image d'origine avec son bandeau incrusté.

    Juste après un but (bandeau 4-2, chrono arrêté à 4:35), le ralenti montre l'action d'avant : chrono PLUS HAUT
    (4:45, le chrono de période décompte) et ANCIEN score (3-2). Avant, ces images étaient prises pour des lectures en
    jeu : elles « démentaient » le nouveau score (but non confirmé, gardé comme simple fenêtre) puis devenaient la
    référence, et le but était compté une seconde fois avec une fenêtre fausse (pendant le ralenti).
    Une lecture est marquée ralenti seulement si, dans la même période LUE des deux côtés et dans les 45 s qui suivent
    la dernière lecture en jeu, son chrono est strictement plus haut ET son score n'est pas plus haut (plus bas : ralenti
    après la 1re lecture du nouveau score ; identique : ralenti avant elle, qui sinon ouvrait la fenêtre du but pendant
    le ralenti). Une simple erreur d'OCR du score (chrono qui continue de décompter ou arrêté) n'est pas concernée et
    continue de démentir le pic ; une lecture écartée à tort ne fait qu'élargir la fenêtre (jamais un but inventé).
    """
    ref = None
    rewound: list[dict] = []  # lectures du ralenti en cours
    for row in rows:
        if _status_blocked(row):
            continue
        if ref is not None and rewound and _continues_replay(rewound, ref, row):
            # P0-871 : la fin du ralenti rejoint le chrono arrêté au but : elle passait pour du jeu en direct.
            row["is_replay"] = True
            row["replay_reason"] = "clock_rewind_continued"
            rewound.append(row)
            continue
        if ref is not None:
            rc, pc = _clock(row), _clock(ref)
            same_period = row.get("period") is not None and ref.get("period") is not None and int(row["period"]) == int(ref["period"])
            # Score plus bas OU identique : un ralenti diffusé AVANT la première lecture du nouveau score montre aussi
            # l'ancien score ; pris comme lecture en jeu, il déplaçait le début de la fenêtre du but pendant le ralenti.
            not_higher = int(row["home_score"]) <= int(ref["home_score"]) and int(row["away_score"]) <= int(ref["away_score"])
            recent = float(row.get("second", 0) or 0) - float(ref.get("second", 0) or 0) <= REWIND_WINDOW_S
            if same_period and recent and not_higher and rc is not None and pc is not None and rc > pc:
                row["is_replay"] = True
                row["replay_reason"] = "clock_rewind_old_score"
                rewound = [*rewound, row] if rewound else [row]
                continue
        ref, rewound = row, []


def _continues_replay(rewound: list[dict], ref: dict, row: dict) -> bool:
    """Suite d'un ralenti déjà reconnu : même ancien score, chrono qui prolonge celui du ralenti sans jamais avancer plus
    vite que la vidéo, moins de 25 s après son début, et pas plus bas que l'instant du but (chrono de ``ref``, à 5 s près)."""
    first, last = rewound[0], rewound[-1]
    if _clock(row) is None or not _same_period(last, row):
        return False
    if (int(row["home_score"]), int(row["away_score"])) != (int(last["home_score"]), int(last["away_score"])):
        return False
    elapsed = float(row.get("second", 0) or 0) - float(last.get("second", 0) or 0)
    return (float(row.get("second", 0) or 0) - float(first.get("second", 0) or 0) <= REPLAY_MAX_S
            and 0 <= _clock(last) - _clock(row) <= elapsed + 1 and _clock(row) >= _clock(ref) - 5)


def _mark_out_of_time_replays(rows: list[dict]) -> None:
    """P0-870 : ralenti repéré quand la vidéo REVIENT au direct : le chrono saute alors plus vite que la vidéo n'avance.

    « Q1 4:35, 3-2 » à 205 s, puis « 4:16, 3-2 » à 246 s (ralenti du but de 230 s) et « 3:51, 4-2 » à 249 s : la lecture de
    246 s descend, elle n'était donc pas reconnue par ``_mark_clock_rewind_replays``, et la fenêtre du but devenait
    246–249 s, APRÈS le but. Elle est pourtant impossible en direct (25 s de chrono en 3 s de vidéo) alors que 205 s et
    249 s s'accordent. Exigé : la lecture de retour au direct est elle-même confirmée par la suivante (pas une erreur de
    lecture du chrono) et s'accorde avec une lecture d'avant le ralenti (sinon : morceau absent de la vidéo, P1-568)."""
    live = [r for r in rows if not _status_blocked(r) and _clock(r) is not None]

    def fits(a, b):  # le chrono de période s'arrête souvent, ne remonte pas et n'avance jamais plus vite que la vidéo
        return _same_period(a, b) and -3 <= _clock(a) - _clock(b) <= float(b.get("second", 0) or 0) - float(a.get("second", 0) or 0) + 3

    for k in range(2, len(live)):
        back = live[k]
        if back.get("is_replay") or fits(live[k - 1], back) or not _same_period(live[k - 1], back):
            continue
        if k + 1 < len(live) and _same_period(back, live[k + 1]) and not fits(back, live[k + 1]):
            continue
        old = []
        for row in reversed(live[:k]):
            if row.get("is_replay"):
                continue
            late = float(back.get("second", 0) or 0) - float(row.get("second", 0) or 0)
            if fits(row, back):
                for replay in old:
                    replay["is_replay"], replay["replay_reason"] = True, "clock_jump_back_to_live"
                break
            ahead = _clock(row) - _clock(back) > late + 3
            not_higher = int(row["home_score"]) <= int(back["home_score"]) and int(row["away_score"]) <= int(back["away_score"])
            if late > REWIND_WINDOW_S or not ahead or not not_higher or not _same_period(row, back):
                break
            old.append(row)


def mark_unlabelled_replays(rows: list[dict]) -> None:
    """Ralentis reconnus sans la mention « REPLAY » (lignes déjà triées et validées ; marquées sur place)."""
    _forget_impossible_low_clocks(rows)
    _mark_clock_rewind_replays(rows)
    _mark_out_of_time_replays(rows)
    _mark_old_score_replays(rows)


def _mark_old_score_replays(rows: list[dict]) -> None:
    """P1-868 : même ralenti que ``_mark_clock_rewind_replays`` quand le chrono n'est PAS lisible (tableau sans chrono).

    « 3-2, 4-2, 3-2, 3-2, 4-2 » : l'ancien score rediffusé juste après le but démentait le nouveau (but gardé comme simple
    fenêtre), puis le but était proposé une seconde fois avec une fenêtre fausse, APRÈS le ralenti. Lecture marquée ralenti
    seulement si elle montre exactement le score d'avant une montée de +1, et si la montée est relue dans les 45 s.
    Un chrono lu qui continue de descendre prouve du jeu en direct (montée = pic d'OCR) : rien n'est marqué. Chrono arrêté
    au même instant (P1-881, fin du ralenti) : aucun jeu entre les deux, c'est bien l'ancien score rediffusé."""
    live = [r for r in rows if not _status_blocked(r)]

    def score(row):
        return int(row["home_score"]), int(row["away_score"])

    k = 1
    while k < len(live):
        base, high = score(live[k - 1]), score(live[k])
        if (high[0] - base[0], high[1] - base[1]) not in {(1, 0), (0, 1)}:
            k += 1
            continue
        first = k
        while k + 1 < len(live) and score(live[k + 1]) == high:
            k += 1
        dip = k + 1
        while dip < len(live) and score(live[dip]) == base:
            dip += 1
        old = live[k + 1:dip]
        risen, limit = _clock(live[k]), float(live[first].get("second", 0) or 0) + REWIND_WINDOW_S
        back = live[dip] if dip < len(live) else None
        if old:  # P1-881 : but en fin de période, le nouveau score est relu sur l'écran de pause ou de fin
            last = float(old[-1].get("second", 0) or 0)
            until = float(back.get("second", 0) or 0) if back is not None else limit
            back = next((r for r in rows if last < float(r.get("second", 0) or 0) <= min(until, limit)
                         and _status_kind(r) in {"break", "final"} and score(r) == high), back)
        # P1-991 : le nouveau score relu après le « ralenti » doit tenir : « 11-7, 12-7, 11-7 ×6, 12-7, 11-7… » (deux
        # lectures isolées) faisait de 36 s de jeu un ralenti et comptait un but jamais marqué en fin de match.
        held = not (dip < len(live) and back is live[dip] and dip + 1 < len(live)
                    and any(a < b for a, b in zip(score(live[dip + 1]), high)))
        if (old and held and back is not None and score(back) == high and float(back.get("second", 0) or 0) <= limit
                and all(_same_period(live[k], r) for r in old)
                and not any(_clock(r) is not None and risen is not None and _clock(r) < risen for r in old)):
            for row in old:
                row["is_replay"], row["replay_reason"] = True, "old_score_between_new_score_readings"
            k = dip
            continue
        k += 1


DISPROVED_MIN_READINGS = 4
DISPROVED_MIN_SECONDS = 60.0


def _drop_disproved_highs(rows: list[dict]) -> list[dict]:
    """P0-867 : score trop haut lu plusieurs fois d'affilée (« 3 » pris pour « 8 » pendant quelques images), puis démenti
    longuement par la suite du match.

    Un score ne redescend jamais : trois lectures fausses identiques devenaient la référence, toutes les vraies lectures
    suivantes, plus basses, étaient écartées et plus AUCUN but n'était repéré jusqu'à la fin ; à +1, un faux but était
    compté. Une montée est écartée seulement si, juste après, les lectures en jeu restent au-dessous d'elle (sans passer
    sous le score d'avant la montée) au moins deux fois plus souvent qu'elle n'a été lue, au moins quatre fois et pendant
    au moins 60 s : un ralenti qui montre l'ancien score est bien plus court. Sinon rien ne change."""
    rows = list(rows)
    live = [i for i, r in enumerate(rows) if not _status_blocked(r)]

    def score(i):
        return int(rows[i]["home_score"]), int(rows[i]["away_score"])

    def reaches(i, target):
        s = score(i)
        return s[0] >= target[0] and s[1] >= target[1]

    dropped: set[int] = set()
    base, k = (0, 0), 0
    while k < len(live):
        high = score(live[k])
        if high == base or not reaches(live[k], base):
            k += 1
            continue
        end = k
        while end < len(live) and reaches(live[end], high):
            end += 1
        low, last = [], end
        while last < len(live):
            if reaches(live[last], high):
                if last + 1 >= len(live) or reaches(live[last + 1], high):
                    break
            elif reaches(live[last], base):
                low.append(live[last])
            last += 1
        span = float(rows[low[-1]].get("second", 0) or 0) - float(rows[low[0]].get("second", 0) or 0) if low else 0.0
        # P2-1012 : démenti plus court que 60 s (coupé par la fin de la vidéo) mais par un AUTRE score que l'ancien : l'équipe
        # restée au même nombre de buts dans la montée a marqué ensuite (« 2-2, 3-2 ×3, 2-3 ×8 ») ; un ralenti montre
        # l'ancien score, jamais un but de l'autre équipe. Avant, 3-2 restait la référence et ce but était perdu.
        still = [s for s in (0, 1) if high[s] == base[s]]
        moved = sum(1 for i in low if any(score(i)[s] > base[s] for s in still))
        if len(low) >= max(DISPROVED_MIN_READINGS, 2 * (end - k)) and (
                span >= DISPROVED_MIN_SECONDS or moved >= DISPROVED_MIN_READINGS):
            dropped.update(live[k:end])
            k = end
            continue
        base, k = high, k + 1
    return [r for i, r in enumerate(rows) if i not in dropped]


def _most_read_path(values: list[int]) -> list[int]:
    """Suite de scores qui ne redescend jamais et qui contredit le moins de lectures (à égalité : la plus basse)."""
    top = max(values) + 1
    cost, back = [0.5 * v for v in range(top)], []
    for value in values:
        best, choice, step = float("inf"), 0, []
        new = []
        for v in range(top):  # 0,5 par but : une lecture isolée plus haute, jamais relue, ne crée pas un but
            if cost[v] - 0.5 * v < best:
                best, choice = cost[v] - 0.5 * v, v
            step.append(choice)
            new.append(best + 0.5 * v + (v != value))
        back.append(step)
        cost = new
    state = min(range(top), key=lambda v: (cost[v], v))
    path = []
    for step in reversed(back):
        path.append(state)
        state = step[state]
    return path[::-1]


def _drop_scattered_highs(rows: list[dict]) -> list[dict]:
    """P1-873 : même démenti que ``_drop_disproved_highs`` quand la lecture trop haute revient plusieurs fois, séparée par
    des lectures justes (« 5, 6, 5, 5, 6, 6, 5, 5, 5… ») : deux lectures fausses de suite devenaient la référence et tous
    les buts suivants étaient perdus jusqu'à ce que le vrai score la rattrape. La suite de scores croissante qui contredit
    le moins de lectures départage ; une lecture n'est écartée que si elle est AU-DESSUS de cette suite et démentie
    ensuite au moins 4 fois, deux fois plus souvent que lue, pendant au moins 60 s."""
    live = [i for i, r in enumerate(rows) if not _status_blocked(r)]
    dropped: set[int] = set()
    for side in ("home_score", "away_score"):
        values = [int(rows[i][side]) for i in live]
        if len(values) < DISPROVED_MIN_READINGS + 1:
            continue
        path = _most_read_path(values)
        for k, (value, kept) in enumerate(zip(values, path)):
            if value <= kept:
                continue
            low = [j for j in range(k + 1, len(live)) if path[j] < value and values[j] == path[j]]
            high = sum(1 for j in range(len(live)) if values[j] == value and path[j] < value)
            if len(low) < max(DISPROVED_MIN_READINGS, 2 * high):
                continue
            if float(rows[live[low[-1]]].get("second", 0) or 0) - float(rows[live[low[0]]].get("second", 0) or 0) >= DISPROVED_MIN_SECONDS:
                dropped.add(live[k])
    return [r for i, r in enumerate(rows) if i not in dropped]


EARLY_PERIOD_S = 480        # majorant de la durée de Q1 (8 min) : un quart de 7 min donne un temps de jeu plus court
EARLY_GOALS_PER_S = 1 / 10  # majorant très large : 1 but par équipe toutes les 10 s de jeu, plus 1


def impossible_early_scores(rows: list[dict]) -> list[dict]:
    """P1-1457 : lectures du bandeau en Q1 dont un score est impossible à ce moment du match (« GRANVILLE 0 - 6 LILLE
    Q1 7:57 » : 0 pointé lu 6, 6 buts en 3 s de jeu). Sur un extrait court, ces lectures fausses dominaient le démenti
    (``_drop_disproved_highs`` demande 60 s de lectures plus basses) : le score redescendait « 6 → 1 » sans un mot et le
    but adverse était dit « déjà au score à la première lecture ». Le temps de jeu écoulé retenu est le PLUS GRAND de
    deux majorants : celui du chrono de la lecture (8:00 − chrono) et celui de la 1re lecture Q1 prolongé du temps vidéo
    écoulé depuis — un chrono mal lu sur une seule de ces lectures ne suffit pas à écarter un vrai score. Seulement en Q1,
    avant toute lecture d'une période plus avancée, hors ralenti / pause / fin. Rien n'est corrigé : la lecture est écartée."""
    first = None
    later_period = False
    out = []
    for row in rows:
        period = row.get("period")
        try:
            period = None if period is None else int(period)
        except (TypeError, ValueError):
            period = None
        if period is not None and period > 1:
            later_period = True
        if later_period or period != 1 or _status_blocked(row):
            continue
        clock = _clock(row)
        if clock is None or not 0 <= clock <= EARLY_PERIOD_S or not _q1_clock_in_text(row, clock):
            continue
        second = float(row.get("second", 0) or 0)
        if first is None:
            first = (second, clock)
        elapsed = max(EARLY_PERIOD_S - clock, EARLY_PERIOD_S - first[1] + max(0.0, second - first[0]))
        limit = 1 + elapsed * EARLY_GOALS_PER_S
        if max(int(row["home_score"]), int(row["away_score"])) > limit:
            out.append(row)
    return out


_Q1_TEXT_RE = re.compile(r"\b(?:Q|P|PER)\s*1\b|\b1\s*(?:Q|ST)\b")


def _q1_clock_in_text(row: dict, clock: int) -> bool:
    """La période 1 ET le chrono sont lus sur CETTE lecture du bandeau (jamais une période déduite ailleurs : nom de
    fichier, partie, valeur par défaut)."""
    text = str(row.get("raw_text") or row.get("normalized_text") or "").upper()
    if not _Q1_TEXT_RE.search(text):
        return False
    minutes, seconds = divmod(int(clock), 60)
    return re.search(rf"(?<!\d){minutes}\s*[:.]\s*{seconds:02d}(?!\d)", text) is not None


def impossible_early_readings(observations: list[dict]) -> list[dict]:
    """Lectures écartées par ``impossible_early_scores``, après le même tri que ``_stable_score`` (copies)."""
    rows = _valid_score_rows([dict(o) for o in observations or [] if isinstance(o, dict)])
    mark_unlabelled_replays(rows)
    return impossible_early_scores(rows)


def _drop_impossible_early_scores(rows: list[dict]) -> list[dict]:
    dropped = {id(r) for r in impossible_early_scores(rows)}
    return [r for r in rows if id(r) not in dropped] if dropped else rows


def _stable_score(obs: list[dict]) -> list[dict]:
    rows = _valid_score_rows(obs)
    mark_unlabelled_replays(rows)
    rows = _drop_scattered_highs(_drop_disproved_highs(_drop_impossible_early_scores(rows)))
    result: list[dict] = []
    last: tuple[int, int] | None = None
    for idx, row in enumerate(rows):
        current = (int(row["home_score"]), int(row["away_score"]))
        row["score_state_confirmed"] = _score_state_confirmed(rows, idx) or idx == 0
        if last is None and _initial_spike(rows, idx):
            # P1-551 : première lecture fausse (« 10) CNM 0 O GWP » → 10–0) confirmée d'office (idx == 0) : elle
            # devenait la référence, toutes les vraies lectures 0–0, 1–0… plus basses étaient écartées et AUCUN but du
            # match n'était repéré. Écartée quand une lecture plus basse, elle-même relue, la contredit juste après.
            continue
        if last is not None:
            if current[0] < last[0] or current[1] < last[1]:
                continue
            if current[0] - last[0] > 2 or current[1] - last[1] > 2:
                # P1-338 : saut de plus de 2 buts (partie du match non filmée : période absente entre deux fichiers,
                # capture interrompue). Avant, la ligne était écartée SANS changer la référence : toutes les lectures
                # suivantes l'étaient aussi et plus aucun but n'était repéré jusqu'à la fin de la vidéo. Le nouveau
                # score devient la référence s'il est relu à l'identique au moins 2 fois juste après (pas un pic
                # d'OCR) ; il n'est jamais compté comme des buts vus.
                if _status_blocked(row) or not _jump_confirmed(rows, idx):
                    continue
                row["score_rebase"] = True
                row["score_state_confirmed"] = True
        result.append(row)
        if not _status_blocked(row) and (
            last is None or current == last or bool(row.get("score_state_confirmed"))
        ):
            # A one-frame upward OCR spike is kept as a review window but never
            # becomes the live baseline that would invalidate later real readings.
            last = current
    return result


def without_period_spikes(observations: list[dict]) -> list[dict]:
    """P1-811 : une période lue UNE seule fois et contredite des deux côtés (Q1, Q1, **Q3**, Q2, Q2 ; Q2, **Q1**, Q2)
    est une erreur de lecture : les périodes d'un match ne reviennent pas en arrière. Avant, elle créait une période
    fabriquée (« Q1 → Q3, période Q2 absente » puis « Q3 → Q2 ») et des bornes qui se chevauchent. La lecture est gardée
    (score, chrono, texte brut) mais sa période devient inconnue (``period_rejected``). Jamais corrigée ni devinée ;
    une erreur plus longue que 60 s, ou une suite réellement décroissante (parties dans le désordre, deux matchs dans la même
    vidéo), sont laissées telles quelles. Les lignes d'origine ne sont pas modifiées."""
    rows = sorted((dict(r) for r in observations), key=lambda r: float(r.get("second", 0) or 0))
    read = [r for r in rows if r.get("period") in (1, 2, 3, 4) and _status_kind(r) != "replay"]
    runs: list[list[dict]] = []
    for row in read:
        if runs and int(runs[-1][0]["period"]) == int(row["period"]):
            runs[-1].append(row)
        else:
            runs.append([row])
    values = [int(run[0]["period"]) for run in runs]
    for (before, spike, after), (a, p, b) in zip(zip(runs, runs[1:], runs[2:]), zip(values, values[1:], values[2:])):
        # Chaque voisin relu au moins deux fois : une lecture isolée ne départage pas une autre lecture isolée.
        if len(spike) == 1 and len(before) >= 2 and len(after) >= 2 and a <= b and not a <= p <= b:
            spike[0]["period_rejected"], spike[0]["period"] = p, None
    # P1-1010 : plusieurs lectures isolées proches, séparées par une seule bonne lecture (« Q1 ×9, Q4, Q1, Q3, Q1 ×9 ») :
    # aucune n'avait deux voisins relus deux fois, toutes restaient ; « Q1 → Q3 » était pris pour une période Q2 absente
    # et le but marqué à ce moment n'était PAS compté (« buts non filmés »). Chaque lecture isolée est comparée aux
    # périodes relues au moins deux fois de part et d'autre, à moins de 60 s, avec seulement des lectures isolées entre.
    solid = [i for i, run in enumerate(runs) if len(run) >= 2]
    for left, right in zip(solid, solid[1:]):
        a, b = values[left], values[right]
        gap = float(runs[right][0].get("second", 0) or 0) - float(runs[left][-1].get("second", 0) or 0)
        if right - left < 3 or a > b or gap > 60:
            continue
        for k in range(left + 1, right):
            if runs[k][0].get("period") is not None and not a <= values[k] <= b:
                runs[k][0]["period_rejected"], runs[k][0]["period"] = values[k], None
    # Début et fin de vidéo (une partie d'un match en plusieurs vidéos commence souvent au changement de période :
    # « Q1, Q3, Q2 ×n ») : seulement une lecture isolée qui ferait revenir la période en arrière, à moins de 60 s.
    if solid:
        first, last = solid[0], solid[-1]
        for k in range(first):
            late = float(runs[first][0].get("second", 0) or 0) - float(runs[k][0].get("second", 0) or 0)
            if values[k] > values[first] and late <= 60:
                runs[k][0]["period_rejected"], runs[k][0]["period"] = values[k], None
        for k in range(last + 1, len(runs)):
            late = float(runs[k][0].get("second", 0) or 0) - float(runs[last][-1].get("second", 0) or 0)
            if len(runs[k]) == 1 and values[k] < values[last] and late <= 60:
                runs[k][0]["period_rejected"], runs[k][0]["period"] = values[k], None
    # P1-869 : même erreur relue plusieurs fois de suite (relecture serrée : une image toutes les 4 s). Écartée si elle dure
    # au plus 60 s et si chaque voisin est lu au moins deux fois plus. Au début et à la fin : seulement un retour en arrière.
    # P1-1010 : suites recalculées sans les lectures isolées déjà écartées (sinon « Q3 ×9, Q1, Q1, Q3 ×3, Q2, Q3 ×9 » :
    # le voisin coupé en deux par le Q2 isolé semblait trop court, et « Q1 → Q3 » faisait encore perdre un but).
    runs = []
    for row in read:
        if row.get("period") is None:
            continue
        if runs and int(runs[-1][0]["period"]) == int(row["period"]):
            runs[-1].append(row)
        else:
            runs.append([row])
    values = [int(run[0]["period"]) for run in runs]
    for i, run in enumerate(runs):
        p, count = values[i], len(run)
        if run[0].get("period") is None or float(run[-1].get("second", 0) or 0) - float(run[0].get("second", 0) or 0) > 60:
            continue
        before, after = (runs[i - 1] if i else None), (runs[i + 1] if i + 1 < len(runs) else None)
        if not all(len(side) >= max(4, 2 * count) for side in (before, after) if side is not None):
            continue
        a, b = (values[i - 1] if before else None), (values[i + 1] if after else None)
        if before and after:
            wrong = a <= b and not a <= p <= b
        else:
            wrong = (after is not None and p > b) or (before is not None and p < a)
        if wrong:
            for row in run:
                row["period_rejected"], row["period"] = p, None
    return rows


def _play_bounds(rows: list[dict]) -> tuple[float, float]:
    """P1-874 : (début, fin) du JEU d'une période d'après son chrono lu : la pause affichée avec le chrono figé (« Q2 8:00 »
    avant l'engagement, « Q1 0:00 » après la sirène) n'en fait pas partie.

    Avant, 2 à 3 minutes de pause étaient comptées dans la période : bornes affichées fausses, chrono réparti dans la
    fenêtre décalé de plusieurs minutes, et pause envoyée au moteur vidéo payant. Le début n'avance que si le chrono plein
    (minutes rondes, 4:00 au moins) est relu puis descend ; la fin ne recule que si « 0:00 » est relu jusqu'au bout sans que
    le score change (sinon : but à la sirène, séance de tirs au but)."""
    start, end = float(rows[0]["second"]), float(rows[-1]["second"])
    read = [r for r in rows if _clock(r) is not None and not _status_blocked(r)]
    if len(read) < 3 or not float(read[0]["second"]) <= start + 30:
        return start, end
    full = _clock(read[0])
    if full >= 240 and full % 60 == 0:
        same = next((i for i, r in enumerate(read) if _clock(r) != full), len(read))
        if 2 <= same < len(read) and _clock(read[same]) < full:
            start = float(read[same - 1]["second"])
    tail = len(read)
    while tail and _clock(read[tail - 1]) == 0:
        tail -= 1
    zeros = read[tail:]
    if tail and len(zeros) >= 2:
        k = 0
        for i in range(1, len(zeros)):
            if any(zeros[i].get(key) != zeros[i - 1].get(key) for key in ("home_score", "away_score")):
                k = i
        end = float(zeros[k]["second"])
    return (start, end) if end > start else (float(rows[0]["second"]), float(rows[-1]["second"]))


def infer_periods(observations: list[dict], duration: float) -> list[dict]:
    by_period: dict[int, list[dict]] = {}
    for row in without_period_spikes(observations):
        if _status_kind(row) == "replay":
            continue
        q = row.get("period")
        if q in (1, 2, 3, 4):
            by_period.setdefault(int(q), []).append(row)
    periods = []
    for q in sorted(by_period):
        rows = sorted(by_period[q], key=lambda x: float(x.get("second", 0)))
        start, end = _play_bounds(rows)
        periods.append({
            "period": q, "start_second": round(start, 2), "end_second": round(end, 2),
            "confidence": confidence_label(min(0.95, 0.55 + 0.08 * len(rows))),
            "evidence_count": len(rows),
        })
    return periods


def _best_visual_focus(interesting_moments: list[dict], start: float, end: float):
    inside = [item for item in interesting_moments if start <= float(item.get("second", -1)) <= end]
    if not inside:
        return None
    return max(inside, key=lambda item: float(item.get("score", 0) or 0))


def _clock_state(prev: dict, row: dict) -> str:
    if not _same_period(prev, row):
        return "period_reset"
    pc, rc = prev.get("clock_seconds"), row.get("clock_seconds")
    if pc is None or rc is None:
        return "unknown"
    try:
        pc, rc = int(pc), int(rc)
    except (TypeError, ValueError):
        return "unknown"
    if rc > pc + 3:
        return "clock_reset_or_inconsistent"
    if rc < pc:
        return "live_clock_progress"
    return "clock_stopped"


def _sec(value: float) -> str:
    """Instant vidéo à la française dans les résumés affichés : « 39,9 s » (P2-300)."""
    return f"{float(value):.1f}".replace(".", ",") + " s"


def _score_change_candidate(
    prev: dict,
    row: dict,
    side: str,
    delta: int,
    interesting_moments: list[dict],
    *,
    strict_goal: bool,
) -> AutoCandidate:
    start = float(prev.get("second", 0) or 0)
    end = float(row.get("second", start) or start)
    clock_state = _clock_state(prev, row)
    focus = _best_visual_focus(interesting_moments, start, end)
    ocr_conf = min(float(row.get("ocr_confidence", 0.5)), float(prev.get("ocr_confidence", 0.5)))
    before_score = [prev["home_score"], prev["away_score"]]
    after_score = [row["home_score"], row["away_score"]]
    team_label = "home" if side == "home" else "away"
    visual_score = float(focus.get("score", 0) or 0) if focus else 0.0
    second = end
    if strict_goal:
        base = ocr_conf * 0.94
        if clock_state == "live_clock_progress":
            base += 0.03
        conf = min(0.94, base)
        event_type = f"goal_candidate_{team_label}"
        summary = (
            f"Bandeau confirmé {before_score[0]}-{before_score[1]} → {after_score[0]}-{after_score[1]} "
            f"entre {_sec(start)} et {_sec(end)}. Le but est compté depuis le changement du bandeau, "
            "jamais depuis une image de ralenti ; l'instant exact reste dans cette fenêtre."
        )
    else:
        conf = min(0.72, ocr_conf * 0.78)
        event_type = f"score_change_window_{team_label}"
        summary = (
            f"Variation de bandeau {before_score[0]}-{before_score[1]} → {after_score[0]}-{after_score[1]} "
            f"entre {_sec(start)} et {_sec(end)}, conservée comme fenêtre à vérifier et non comme but validé."
        )

    return AutoCandidate(
        second,
        event_type,
        conf,
        confidence_label(conf),
        summary,
        {
            "before": before_score,
            "after": after_score,
            "delta": delta,
            "side": side,
            "signal": "stable_scoreboard_ocr",
            "bracket_start_second": round(start, 2),
            "bracket_end_second": round(end, 2),
            "visual_focus_second": round(float(focus["second"]), 2) if focus else None,
            "visual_activity_score": round(visual_score, 3) if focus else None,
            "time_precision": "score_bracket_only",
            "play_state": clock_state,
            "score_state_confirmed": bool(row.get("score_state_confirmed")),
            "bracket_end_source": row.get("bracket_end_from_status_screen") or "live_scoreboard",
            "replay_guard": "visual peaks never create/count goals; replay/break/final rows are excluded",
            "counting_rule": "one-team +1 scoreboard increment only" if strict_goal else "not counted as a confirmed goal",
        },
    )


def _narrow_bracket_end(prev: dict, row: dict, status_rows: list[dict]) -> dict:
    """Première lecture de pause / ralenti entre ``prev`` et ``row`` qui montre déjà le score de ``row``.

    Ne sert qu'à resserrer la fin de la fenêtre (le score affiché à cet instant est déjà le nouveau) ; la ligne en jeu
    ``row`` reste la confirmation. Période différente de celle de ``prev`` (pause de la période suivante) : ignorée.
    """
    target = (int(row["home_score"]), int(row["away_score"]))
    for status in status_rows:
        if (int(status["home_score"]), int(status["away_score"])) != target:
            continue
        if not _same_period(prev, status):
            continue
        out = dict(row)
        out["second"] = float(status.get("second", row.get("second", 0)) or 0)
        out["bracket_end_from_status_screen"] = _status_kind(status)
        return out
    return row


def _trailing_status_score_window(
    prev: dict | None, status_rows: list[dict], interesting_moments: list[dict]
) -> AutoCandidate | None:
    """P1-539 : la vidéo se termine sur un écran de fin / pause qui montre un score plus élevé que la dernière lecture en
    jeu (but à la sirène finale : « FINAL 10-9 » après « Q4 0:03 9-9 »). Avant, ces lignes étaient écartées et le but
    disparaissait sans trace. Gardé comme fenêtre à vérifier (JAMAIS un but compté), seulement si le même score est lu
    au moins deux fois (pas un pic d'OCR), d'un seul côté, +1 ou +2, dans la même période (ou période illisible).
    """
    if prev is None or not status_rows:
        return None
    base = (int(prev["home_score"]), int(prev["away_score"]))
    for status in status_rows:
        target = (int(status["home_score"]), int(status["away_score"]))
        dh, da = target[0] - base[0], target[1] - base[1]
        if dh < 0 or da < 0 or not (0 < dh + da <= 2) or (dh and da) or not _same_period(prev, status):
            continue
        same = [r for r in status_rows if (int(r["home_score"]), int(r["away_score"])) == target]
        lower = [r for r in status_rows if int(r["home_score"]) < target[0] or int(r["away_score"]) < target[1]]
        if len(same) < 2 or any(float(r.get("second", 0)) > float(status.get("second", 0)) for r in lower):
            continue
        side, delta = ("home", dh) if dh else ("away", da)
        end_row = dict(status)
        end_row["bracket_end_from_status_screen"] = _status_kind(status)
        cand = _score_change_candidate(prev, end_row, side, delta, interesting_moments, strict_goal=False)
        cand.summary += (" Nouveau score lu seulement sur l'écran de fin / de pause qui termine la vidéo "
                         "(but probable à la sirène) : à vérifier sur la vidéo.")
        cand.second = float(prev.get("second", 0) or 0)
        if prev.get("period") is not None:
            cand.evidence["period"] = prev["period"]
        cand.evidence["time_precision"] = "score_bracket_until_end_screen"
        return cand
    return None


UNFILMED_GAP_TOLERANCE_S = 20.0
SHORTEST_PERIOD_S = 180  # P3-1960 : aucune période (même de jeunes) ne dure moins de 3:00 ; la plus courte proposée : 5:00
# P3-1574 : fin de période seule non filmée (dernière lecture de Qp corroborée par une lecture précédente qui décompte,
# Qp+1 lue deux fois) : le reste de Qp au chrono ne peut pas tenir dans moins de vidéo ; seule l'erreur de lecture du
# chrono (± 3 s, `_clocks_agree`) est à absorber, pas la marge de 20 s d'un trou à l'intérieur d'une période. Sinon une
# pause entre périodes filmée (20 s de vidéo pour 0:30 restantes en Q1) cachait 8 s de jeu absentes.
PERIOD_END_GAP_TOLERANCE_S = 5.0


def _clocks_agree(earlier: dict, later: dict, rate: float = 1.0) -> bool:
    """Deux lectures en jeu de la même période LUE dont les chronos sont cohérents avec le temps vidéo écoulé :
    le chrono de période décompte, s'arrête souvent, mais n'avance jamais plus vite que la vidéo (± 3 s d'OCR)."""
    if earlier.get("period") is None or later.get("period") is None or int(earlier["period"]) != int(later["period"]):
        return False
    ce, cl = _clock(earlier), _clock(later)
    if ce is None or cl is None:
        return False
    elapsed = float(later.get("second", 0) or 0) - float(earlier.get("second", 0) or 0)
    return elapsed >= 0 and -3 <= ce - cl <= elapsed * rate + 3


def _bracket_start(stable: list[dict], index_prev: int, row: dict) -> dict:
    """P1-1376 : dernière lecture de l'ANCIEN score dont le chrono a été oublié comme impossible (P1-872 : descente
    plus rapide que la vidéo, voisines cohérentes entre elles) — image de transition mal compressée juste après le but
    (« GRA 3 - 2 » à demi effacé relu « 3-1 », chrono « 4:55 » relu « 3:55 ») : elle ne borne plus le début de la
    fenêtre du but (le but, marqué à 60 s, tombait HORS de la fenêtre « entre 64,1 s et 76,9 s »). La fenêtre part de
    la lecture précédente du même score : elle ne fait que s'élargir ; rien n'est compté ni retiré."""
    if index_prev < 1:
        return stable[index_prev] if index_prev >= 0 else row
    prev = stable[index_prev]
    if prev.get("clock_rejected") is None:
        return prev
    for back in range(index_prev - 1, -1, -1):
        earlier = stable[back]
        if _status_blocked(earlier):
            continue
        if (int(earlier["home_score"]), int(earlier["away_score"])) == (int(prev["home_score"]), int(prev["away_score"])) \
                and _same_period(earlier, prev):
            return earlier
        return prev
    return prev


def _widened_note(skipped: dict) -> str:
    return (f" Lecture de l'ancien score à {_sec(float(skipped.get('second', 0) or 0))} écartée comme début de fenêtre : "
            "son chrono est incompatible avec les lectures voisines (image mal lue).")


def _unfilmed_gap(stable: list[dict], index_prev: int, index_row: int, rate: float = 1.0) -> dict | None:
    """P1-568 : partie du match absente de la vidéo ENTRE deux lectures en jeu de la même période.

    Le chrono de période ne peut pas avancer plus vite que le temps vidéo. Quand il descend nettement plus que la vidéo
    n'avance (« Q2 5:00 » à 120 s puis « Q2 3:00 » à 130 s : 2 min de jeu en 10 s de vidéo), un morceau du match manque :
    jonction de deux fichiers / parties qui ne se suivent pas, coupure de la diffusion ou de la capture. Avant, un but
    marqué pendant ce morceau était compté comme but VU, avec une fenêtre (120–130 s) qui ne le montre pas.
    Exigé pour éviter une erreur d'OCR du chrono : chacune des deux lectures est corroborée par sa voisine (lecture en
    jeu précédente pour ``prev``, suivante pour ``row``) au chrono cohérent avec le temps vidéo.
    ``rate`` : secondes de la source par seconde de la vidéo lue (capture d'onglet accélérée ×2 : 2).
    """
    prev, row = stable[index_prev], stable[index_row]
    if prev.get("period") is None or row.get("period") is None or int(prev["period"]) != int(row["period"]):
        return None
    pc, rc = _clock(prev), _clock(row)
    if pc is None or rc is None:
        return None
    elapsed = float(row.get("second", 0) or 0) - float(prev.get("second", 0) or 0)
    missing = (pc - rc) - max(0.0, elapsed) * rate
    if missing <= UNFILMED_GAP_TOLERANCE_S:
        return None
    before = next((r for r in reversed(stable[:index_prev]) if not _status_blocked(r) and _clock(r) is not None), None)
    after = next((r for r in stable[index_row + 1:] if not _status_blocked(r) and _clock(r) is not None), None)
    if before is None or after is None or not _clocks_agree(before, prev, rate) or not _clocks_agree(row, after, rate):
        return None
    return {"clock_before": pc, "clock_after": rc, "video_elapsed_s": round(max(0.0, elapsed) * rate, 2),
            "missing_play_s": round(missing, 1)}


def _shootout_reading(stable: list[dict], index: int) -> bool:
    """P2-1477 : la lecture ``index`` montre-t-elle déjà la séance de tirs au but ? Libellé de séance lu (« PSO »,
    « TIRS AU BUT », P1-566), ou chrono figé à 0:00 en fin de match (P1-564) avec encore au moins un changement de score
    plus loin dans la même plage figée (un seul changement = but à la sirène, laissé tel quel)."""
    row = stable[index]
    if is_shootout_status(str(row.get("normalized_text") or row.get("raw_text") or "")):
        return True
    second = float(row.get("second", 0) or 0)
    for t0, t1 in _frozen_end_stretches(stable):
        if t0 <= second <= t1:
            scores = set()
            for r in stable[index:]:
                s = float(r.get("second", 0) or 0)
                if s > t1:
                    break
                if not _status_blocked(r) and r.get("home_score") is not None and r.get("away_score") is not None:
                    scores.add((r.get("home_score"), r.get("away_score")))
            return len(scores) >= 2
    return False


def _gap_scores(gap: dict, stable: list[dict], index_prev: int, index_row: int) -> None:
    """Score retenu juste avant (``score_before``) et juste après (``score_after``) un morceau absent de la vidéo.

    P2-1477 : quand la vidéo reprend sur la séance de tirs au but (fin de Q4 / de prolongation non filmée), le score du
    bandeau après le morceau peut déjà compter des tirs au but réussis : il n'est pas le score du match à la fin du
    temps de jeu. ``score_after`` est alors omis (``after_shootout``) : aucun but du match déduit du morceau."""
    for key, src in (("score_before", stable[index_prev]), ("score_after", stable[index_row])):
        if key == "score_after" and _shootout_reading(stable, index_row):
            gap["after_shootout"] = True
            continue
        try:
            gap[key] = [int(src["home_score"]), int(src["away_score"])]
        except (KeyError, TypeError, ValueError):
            pass


def unfilmed_gaps(observations: list[dict], rate: float = 1.0) -> list[dict]:
    """P2-569 : TOUS les morceaux du match absents de la vidéo entre deux lectures en jeu de la même période (même
    détection que P1-568, y compris quand le score ne change pas). Avant, un morceau absent sans but n'était signalé
    nulle part : le rapport laissait croire que la vidéo couvrait le match en continu (temps de jeu, actions…).
    Chaque morceau : position dans la vidéo (``second_before`` → ``second_after``), période, chronos et durée de jeu
    manquante estimée. ``rate`` : secondes de la source par seconde de ``second`` (observations enregistrées déjà
    remises à l'échelle de la source : 1)."""
    stable = _stable_score([dict(o) for o in observations or []])
    gaps: list[dict] = []
    prev_index = -1
    for index, row in enumerate(stable):
        if _status_blocked(row):
            continue
        if prev_index >= 0:
            gap = _unfilmed_gap(stable, prev_index, index, max(1.0, float(rate or 1.0)))
            if gap is not None:
                gap = dict(gap)
                gap.update({"period": int(row["period"]),
                            "second_before": float(stable[prev_index].get("second", 0) or 0),
                            "second_after": float(row.get("second", 0) or 0)})
                # P2-1474 : score retenu juste avant / juste après le morceau absent (but marqué pendant le morceau ?)
                _gap_scores(gap, stable, prev_index, index)
                gaps.append(gap)
        prev_index = index
    return gaps


def period_end_gaps(observations: list[dict], rate: float = 1.0, period_s: int | None = None) -> list[dict]:
    """P2-1260 : FIN de période absente de la vidéo. Dernière lecture en jeu de Qp avec encore ``clock_before`` au chrono,
    puis première lecture de Qp+1 seulement ``video_elapsed_s`` plus tard : le reste de Qp dure au moins ``clock_before``
    de jeu (le chrono décompte et ne s'arrête que plus souvent), donc au moins ``clock_before - video_elapsed_s`` de jeu
    manquent (fichiers Q1 puis Q2 dont le premier s'arrête avant la fin de la période…). Avant, seul un trou À
    L'INTÉRIEUR d'une période était signalé. Exigé contre une erreur d'OCR : la lecture de Qp est corroborée par une
    lecture précédente de Qp au chrono cohérent ET qui DÉCOMPTE (un chrono qui monte n'indique pas le temps restant), et
    celle de Qp+1 par la lecture suivante, aussi en Qp+1. Rien n'est compté : morceau signalé « à vérifier ».

    P2-1261 : DÉBUT de période absent. Seulement avec une durée de période RÉGLÉE (``period_s`` ; jamais le défaut
    480 s : un match à 4 × 7 min ferait signaler 60 s à tort) et pour Q2 à Q4 (la prolongation a sa propre durée) :
    première lecture de Qp+1 à ``clock_after`` (corroborée par la suivante, qui décompte) → ``period_s - clock_after``
    de jeu déjà joués avant. Si la fin de Qp manque aussi à la même jonction : UN seul morceau
    (``clock_before + period_s - clock_after - video_elapsed_s``), sinon la vidéo écoulée serait comptée deux fois."""
    stable = [r for r in _stable_score([dict(o) for o in observations or []]) if not _status_blocked(r)]
    rate = max(1.0, float(rate or 1.0))
    length = int(period_s) if period_s else None
    gaps: list[dict] = []
    for i in range(len(stable) - 1):
        prev, row = stable[i], stable[i + 1]
        before = stable[i - 1] if i > 0 else None
        after = stable[i + 2] if i + 2 < len(stable) else None
        if prev.get("period") is None or row.get("period") is None or after is None or after.get("period") is None:
            continue
        p = int(prev["period"])
        if int(row["period"]) != p + 1 or int(after["period"]) != p + 1:
            continue
        pc = _clock(prev)
        if pc is not None and before is not None:
            # P2-1970 : chrono FIGÉ en fin de Qp (arrêt de jeu, pause filmée : « Q1 0:30 » lu 30 s de suite, puis Q2 8:00) :
            # la lecture qui décompte est celle d'avant ce chrono figé ; le temps écoulé reste compté depuis la DERNIÈRE
            # lecture de Qp (le chrono n'a pu tourner qu'après elle).
            back = i - 1
            while (back > 0 and stable[back].get("period") is not None and int(stable[back]["period"]) == p
                   and _clock(stable[back]) is not None and abs(_clock(stable[back]) - pc) <= 1):
                back -= 1
            if back != i - 1 and stable[back].get("period") is not None and int(stable[back]["period"]) == p:
                before = stable[back]
        bc = _clock(before) if before is not None else None
        end_ok = (pc is not None and bc is not None and _clocks_agree(before, prev, rate) and bc - pc >= 2)
        rc = _clock(row)
        if rc is not None:
            # P2-1971 : chrono FIGÉ au début de Qp+1 (arrêt de jeu filmé dès l'ouverture du 2ᵉ fichier) : la lecture qui
            # décompte est celle d'après ce chrono figé.
            fwd = i + 2
            while (fwd < len(stable) - 1 and stable[fwd].get("period") is not None and int(stable[fwd]["period"]) == p + 1
                   and _clock(stable[fwd]) is not None and abs(_clock(stable[fwd]) - rc) <= 1):
                fwd += 1
            if (fwd != i + 2 and stable[fwd].get("period") is not None and int(stable[fwd]["period"]) == p + 1
                    and _clock(stable[fwd]) is not None):
                after = stable[fwd]
        ac = _clock(after)
        start_ok = (length is not None and p + 1 <= 4 and rc is not None and ac is not None
                    and _clocks_agree(row, after, rate) and rc - ac >= 2 and rc < length)
        if not end_ok and not start_ok:
            continue
        elapsed = max(0.0, float(row.get("second", 0) or 0) - float(prev.get("second", 0) or 0)) * rate
        missing = (pc if end_ok else 0) + ((length - rc) if start_ok else 0) - elapsed
        # P3-1575 : début de période (durée réglée) et jonction : mêmes preuves (lectures corroborées qui décomptent), même marge
        if missing <= PERIOD_END_GAP_TOLERANCE_S:
            continue
        kind = "period_junction" if end_ok and start_ok else ("period_end" if end_ok else "period_start")
        gap = {"kind": kind, "period": p, "clock_before": pc if end_ok else None,
               "clock_after": rc if start_ok else None, "period_length_s": length if start_ok else None,
               "video_elapsed_s": round(elapsed, 2), "missing_play_s": round(missing, 1),
               "second_before": float(prev.get("second", 0) or 0), "second_after": float(row.get("second", 0) or 0)}
        # P2-1475 : score retenu juste avant / juste après (but marqué pendant la fin / le début de période non filmé ?)
        _gap_scores(gap, stable, i, i + 1)
        if not start_ok and rc is not None and p + 1 <= 4:
            # P2-2561 : fin de Qp seule affirmée (durée non réglée) : chrono lu à l'ouverture de Qp+1, pour dire « et début
            # de Qp+1 si les périodes durent plus de … » dans le rapport statistique (information, rien n'est compté)
            gap["clock_next_read"] = rc
        gaps.append(gap)
    return gaps


def period_length_evidenced(observations: list[dict], length: int, rate: float = 1.0) -> bool:
    """P2-1262 : la vidéo montre-t-elle qu'une période dure bien ``length`` ? Deux lectures en jeu consécutives de la
    même période, aux chronos cohérents, toutes deux à plus de ``length - 60`` s restantes (8 min réglées : au moins
    une période vue au-delà de 7:00). Sert à écarter une durée qui peut n'être que la valeur par défaut enregistrée par
    la page de codage (un match à 4 × 7 min aurait 60 s « absentes » signalées au début de chaque période)."""
    stable = [r for r in _stable_score([dict(o) for o in observations or []]) if not _status_blocked(r)]
    floor = int(length) - 60
    rate = max(1.0, float(rate or 1.0))
    for a, b in zip(stable, stable[1:]):
        ca, cb = _clock(a), _clock(b)
        if ca is not None and cb is not None and ca > floor and cb > floor and _clocks_agree(a, b, rate):
            return True
    return False


def period_length_contradicted(observations: list[dict], length: int | None, rate: float = 1.0) -> dict | None:
    """P1-2573 : durée de période RÉGLÉE (7:00) contredite par le tableau : deux lectures en jeu consécutives d'une même
    période réglementaire (1–4), aux chronos cohérents, toutes deux au-dessus de ``length`` + 5 s (Q2 7:48 puis 7:35 pour
    des périodes réglées à 7:00). Renvoie la plus haute lecture ainsi corroborée ({period, clock, second}), sinon None.
    Rien n'est changé : la durée du match reste celle réglée, la contradiction est dite."""
    if not length:
        return None
    stable = [r for r in _stable_score([dict(o) for o in observations or []]) if not _status_blocked(r)]
    rate = max(1.0, float(rate or 1.0))
    best = None
    for a, b in zip(stable, stable[1:]):
        ca, cb = _clock(a), _clock(b)
        if (ca is None or cb is None or a.get("period") is None or b.get("period") is None
                or int(a["period"]) != int(b["period"]) or not 1 <= int(a["period"]) <= 4):
            continue
        if ca > length + 5 and cb > length + 5 and _clocks_agree(a, b, rate):
            top = a if ca >= cb else b
            if best is None or _clock(top) > best["clock"]:
                best = {"period": int(top["period"]), "clock": int(_clock(top)), "second": float(top.get("second", 0) or 0)}
    return best


def _mmss(seconds: int) -> str:
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


def _period_end_corroborated(stable: list[dict], prev_index: int, row_index: int, rate: float = 1.0) -> bool:
    """P3-1574 : mêmes preuves que ``period_end_gaps`` pour une fin de période : la dernière lecture de Qp est précédée
    d'une lecture de Qp au chrono cohérent qui DÉCOMPTE, et Qp+1 est relue juste après la première lecture."""
    prev, row = stable[prev_index], stable[row_index]
    before = next((r for r in reversed(stable[:prev_index]) if not _status_blocked(r)), None)
    after = next((r for r in stable[row_index + 1:] if not _status_blocked(r)), None)
    if before is None or after is None or after.get("period") is None or row.get("period") is None:
        return False
    pc, bc = _clock(prev), _clock(before)
    return (int(after["period"]) == int(row["period"]) and pc is not None and bc is not None
            and _clocks_agree(before, prev, max(1.0, float(rate or 1.0))) and bc - pc >= 2)


def _across_period_jump_note(prev: dict, row: dict, time_scale: float = 1.0, period_s: int | None = None,
                             corroborated: bool = False) -> str | None:
    """P1-1525 : score changé entre la dernière lecture de Qp et la première de Qp+1, mais Qp+1 est déjà bien entamée à
    sa première lecture alors que la vidéo n'a presque pas avancé (2ᵉ fichier commencé en cours de Q2, sonde du passage
    570 : Q1 0:00 à 89,9 s puis Q2 5:56 à 93,1 s). Le but n'est alors pas forcément « à la sirène » : il a pu être marqué
    pendant le début de Qp+1 (ou la fin de Qp) absent de la vidéo, où il ne se voit pas. La durée de période n'est pas
    connue ici : le début de Qp+1 manquant est dit sous condition (« si les périodes durent plus de … »), jamais affirmé ;
    la fin de Qp manquante est sûre (le chrono restant de Qp dépasse la vidéo écoulée).
    P2-1528 : ``period_s`` = durée de période RÉGLÉE pour le match : le début manquant de Qp+1 est alors affirmé."""
    before, after = _clock(prev), _clock(row)
    if before is None or after is None:
        return None
    elapsed = max(0.0, (float(row.get("second", 0) or 0) - float(prev.get("second", 0) or 0)) * float(time_scale or 1.0))
    # P3-1574 : fin de Qp corroborée (comme ``period_end_gaps``) : seule l'erreur de lecture du chrono est absorbée
    end_missing = before > (PERIOD_END_GAP_TOLERANCE_S if corroborated else UNFILMED_GAP_TOLERANCE_S) + elapsed
    start_floor = after + elapsed  # au-delà, le début de Qp+1 manque forcément
    start_maybe = start_floor + UNFILMED_GAP_TOLERANCE_S < (period_s or 480)
    # P3-2150 (lacune 653 (2)) : fin de Qp entamée (lue au-delà de la tolérance) mais couvrable par la vidéo du saut : si
    # elle occupe cette vidéo, c'est le début de Qp+1 qui manque d'autant ; un morceau manque dès que les périodes durent
    # plus que ``any_floor`` (comme ``analytics.scoreboard_clock.video_jump_between``, P3-2132).
    end_started = not end_missing and before > UNFILMED_GAP_TOLERANCE_S
    any_floor = max(after, start_floor - before) if end_started else start_floor
    any_maybe = any_floor + UNFILMED_GAP_TOLERANCE_S < (period_s or 480)
    if not (end_missing or start_maybe or any_maybe):
        return None
    p, q = int(prev["period"]), int(row["period"])
    head = (f" Mais Q{p} est lue pour la dernière fois à {_mmss(before)} et Q{q} dès {_mmss(after)}, "
            f"{_sec(elapsed)} de vidéo plus tard (saut de la vidéo) : ")
    if period_s and end_started:
        missing = before + period_s - start_floor
        if missing <= UNFILMED_GAP_TOLERANCE_S:
            return None
        return head + (f"fin de Q{p} et début de Q{q} absents de la vidéo (au moins {int(round(missing))} s de jeu, "
                       f"périodes de {_mmss(period_s)}) ; le but a pu y être marqué, hors de la vidéo (pas forcément à la "
                       "sirène) : instant non affiné, à vérifier.")
    if period_s:  # P2-1528 : durée réglée : plus de « si les périodes durent … »
        if end_missing:
            # P3-2581 : « fin de Q2 absents » → accord au singulier quand seule la fin manque
            # P3-2750 (sonde 715) : quantité de jeu absente dite (« au moins … s de jeu », comme le diagnostic `unfilmed_gaps`)
            gone = int(round(max(before - elapsed, before + max(0.0, period_s - after) - elapsed)))
            body = (f"fin de Q{p}{f' et début de Q{q} absents' if start_maybe else ' absente'} de la vidéo (périodes de "
                    f"{_mmss(period_s)}), soit au moins {gone} s de jeu ; le but a pu y être marqué, hors de la vidéo")
        else:
            body = (f"le début de Q{q} n'est pas filmé (environ {int(round(period_s - start_floor))} s de jeu, périodes de "
                    f"{_mmss(period_s)}) et le but a pu y être marqué, hors de la vidéo (pas forcément à la sirène)")
        return head + body + " : instant non affiné, à vérifier."
    # P3-2031 (sonde 643) : Qp+1 lue dès 1:30 juste après la fin de Qp : aucune période ne dure 1:30 (plus courte : 3:00),
    # le début de Qp+1 manque forcément ; seule sa durée reste inconnue (comme le début de Q1, P3-1960).
    start_sure = start_floor + UNFILMED_GAP_TOLERANCE_S <= SHORTEST_PERIOD_S
    if end_missing:
        body = (f"fin de Q{p} absente de la vidéo"
                + ((f" (et début de Q{q} : une période dure au moins {_mmss(SHORTEST_PERIOD_S)})" if start_sure else
                    f" (et début de Q{q} si les périodes durent plus de {_mmss(round(start_floor))})") if start_maybe else "")
                + " ; le but a pu y être marqué, hors de la vidéo")
    elif start_sure:
        body = (f"le début de Q{q} n'est pas filmé (une période dure au moins {_mmss(SHORTEST_PERIOD_S)}) et le but a pu y "
                "être marqué, hors de la vidéo (pas forcément à la sirène)")
    elif end_started:
        cond = (f"une période dure au moins {_mmss(SHORTEST_PERIOD_S)}"
                if any_floor + UNFILMED_GAP_TOLERANCE_S <= SHORTEST_PERIOD_S else
                f"si les périodes durent plus de {_mmss(round(any_floor))}"
                + (f" ; début de Q{q} s'ils durent plus de {_mmss(round(start_floor))}" if start_maybe else ""))
        body = (f"la fin de Q{p} ou le début de Q{q} n'est pas filmé ({cond}) et le but a pu y être marqué, hors de la "
                "vidéo (pas forcément à la sirène)")
    else:
        body = (f"si les périodes durent plus de {_mmss(round(start_floor))}, le début de Q{q} n'est pas filmé et le but a "
                "pu y être marqué, hors de la vidéo (pas forcément à la sirène)")
    return head + body + " : instant non affiné, à vérifier."


def _unfilmed_note(gap: dict) -> str:
    return (f" Chrono passé de {_mmss(gap['clock_before'])} à {_mmss(gap['clock_after'])} alors que la vidéo n'avance que "
            f"de {_sec(gap['video_elapsed_s'])} : environ {int(round(gap['missing_play_s']))} s de jeu absentes de la "
            "vidéo (fichiers / parties qui ne se suivent pas, coupure de diffusion ou de capture). Le but a pu être marqué "
            "hors de la vidéo : non compté, à vérifier.")


_RESET_NOTE = (" Le chrono a remonté entre les deux lectures (nouvelle période probable, période illisible) : "
               "à vérifier sur la vidéo.")


def _both_sides_scored(dh: int, da: int) -> bool:
    """Les deux côtés du bandeau ont augmenté (au plus 2 chacun, 3 au total) entre deux lectures."""
    return 1 <= dh <= 2 and 1 <= da <= 2 and dh + da <= 3


def _both_sides_windows(prev: dict, row: dict, dh: int, da: int, interesting_moments: list[dict]) -> list[AutoCandidate]:
    """P1-541 : une fenêtre à vérifier PAR côté (jamais un but compté : l'ordre des buts et le score intermédiaire sont
    inconnus). ``before`` / ``after`` gardent les deux scores lus réellement."""
    out = []
    for side, delta in (("home", dh), ("away", da)):
        cand = _score_change_candidate(prev, row, side, delta, interesting_moments, strict_goal=False)
        cand.summary += (" Les deux équipes ont marqué entre ces deux lectures : ordre des buts et score intermédiaire "
                         "inconnus.")
        cand.evidence["both_sides_changed"] = True
        out.append(cand)
    return out


def _frozen_end_stretches(rows: list[dict]) -> list[tuple[float, float]]:
    """Plages où le bandeau reste à « 0:00 » en fin de match (Q4, ou période inconnue après Q4 : prolongation)."""
    stretches: list[tuple[float, float]] = []
    last_period = None
    start = end = None
    for row in rows:
        if _status_blocked(row):
            continue
        period = row.get("period")
        if period is not None:
            last_period = int(period)
        clock = row.get("clock_seconds")
        end_period = (period is not None and int(period) >= 4) or (period is None and (last_period or 0) >= 4)
        if clock is not None and int(clock) == 0 and end_period:
            second = float(row.get("second", 0) or 0)
            start = second if start is None else start
            end = second
        elif clock is not None or (period is not None and int(period) < 4):
            if start is not None:
                stretches.append((start, end))
            start = end = None
    if start is not None:
        stretches.append((start, end))
    return stretches


def _relabel_shootout(rows: list[dict], candidates: list[AutoCandidate]) -> None:
    """P1-564 : séance de tirs au but affichée au bandeau avec le chrono figé à « 0:00 » en fin de match.

    Avant, chaque tir au but réussi devenait un « but candidat » confirmé (10-10 → 13-13 : 6 buts du match fabriqués).
    Plusieurs changements de score pendant que le chrono de Q4 (ou de la prolongation) reste à 0:00, à partir d'une
    égalité = séance de tirs au but : ces changements sont gardés comme « tir au but de la séance », jamais comptés
    comme buts du match. Un seul changement (but à la sirène) ou un changement qui amène l'égalité reste inchangé.
    """
    _relabel_explicit_shootout(rows, candidates)
    for t0, t1 in _frozen_end_stretches(rows):
        inside = sorted(
            (c for c in candidates
             if c.event_type.startswith(("goal_candidate", "score_change_window"))
             and t0 <= float(c.evidence.get("bracket_start_second", -1)) and float(c.evidence.get("bracket_end_second", 1e12)) <= t1),
            key=lambda c: float(c.evidence.get("bracket_start_second", 0)),
        )
        first_tied = next((i for i, c in enumerate(inside)
                           if len(c.evidence.get("before") or []) == 2 and c.evidence["before"][0] == c.evidence["before"][1]), None)
        if first_tied is None or len(inside) - first_tied < 2:
            continue
        shootout = inside[first_tied:]
        tied = shootout[0].evidence["before"]
        reason = (f"chrono figé à 0:00 en fin de match depuis {tied[0]}-{tied[1]}, "
                  f"{len(shootout)} changements du bandeau")
        for cand in shootout:
            _mark_shootout(cand, reason, "penalty_shootout_frozen_clock", tied)


def _mark_shootout(cand: AutoCandidate, reason: str, play_state: str, start_score) -> None:
    side = cand.evidence.get("side") or ("home" if cand.event_type.endswith("home") else "away")
    cand.event_type = f"shootout_goal_candidate_{side}"
    cand.confidence = min(float(cand.confidence), 0.6)
    cand.confidence_label = confidence_label(cand.confidence)
    cand.summary = (
        f"Séance de tirs au but probable ({reason}) : tir au but réussi, jamais compté comme but du match — "
        f"à vérifier. {cand.summary}"
    )
    cand.evidence["counting_rule"] = "penalty shootout: never a match goal"
    cand.evidence["play_state"] = play_state
    if start_score is not None:
        cand.evidence["shootout_start_score"] = list(start_score)


def _relabel_explicit_shootout(rows: list[dict], candidates: list[AutoCandidate]) -> None:
    """P1-566 : changement de score lu sur un bandeau qui AFFICHE la séance (« PSO 0:00 », « SHOOT-OUT », « TIRS AU BUT »).

    Une vidéo, une partie ou un extrait qui commence à la séance n'a aucune ligne de Q4 avant (`_frozen_end_stretches`
    ne la voit pas) : chaque tir au but réussi devenait un but du match. Le libellé suffit : ni égalité de départ ni
    nombre minimal de changements exigés. Le libellé doit être lu dans l'intervalle du changement (avant ou après).
    """
    labelled = [float(r.get("second", 0) or 0) for r in rows
                if is_shootout_status(str(r.get("normalized_text") or r.get("raw_text") or ""))]
    if not labelled:
        return
    for cand in candidates:
        if not cand.event_type.startswith(("goal_candidate", "score_change_window")):
            continue
        t0 = float(cand.evidence.get("bracket_start_second", cand.second))
        t1 = float(cand.evidence.get("bracket_end_second", cand.second))
        if any(t0 <= s <= t1 for s in labelled):
            before = cand.evidence.get("before")
            start = before if isinstance(before, (list, tuple)) and len(before) == 2 else None
            _mark_shootout(cand, "libellé de séance de tirs au but lu au bandeau", "penalty_shootout_label", start)


# P1-834 : au-delà, la vidéo continue sans lecture du tableau : la période sautée n'est pas forcément absente.
UNREAD_GAP_S = 60.0


def _unread_between(observations: list[dict], prev: dict, row: dict, time_scale: float) -> list[float] | None:
    """[début, fin] du passage de la VIDÉO sans aucune lecture du tableau entre deux lectures de périodes éloignées ;
    ``None`` si les lectures se suivent au rythme habituel (la période sautée est alors bien absente de la vidéo)."""
    start, end = float(prev.get("second", 0) or 0), float(row.get("second", 0) or 0)
    times = sorted({float(o.get("second", 0) or 0) for o in observations})
    longest = max(((b - a, a, b) for a, b in zip(times, times[1:]) if a >= start - 0.01 and b <= end + 0.01),
                  default=(0.0, start, end))
    steps = sorted(b - a for a, b in zip(times, times[1:]))
    usual = steps[len(steps) // 2] if steps else 0.0
    if longest[0] * max(1.0, float(time_scale or 1.0)) < UNREAD_GAP_S or longest[0] <= 4 * usual:
        return None
    return [longest[1], longest[2]]


def disproved_spike_pairs(rows: list[dict], items: list[tuple[str, dict, float]]) -> list[tuple[int, int, float, int]]:
    """P1-990 : une lecture isolée plus haute (« 1-4 » lu « 2-4 » sur UNE image) reste une fenêtre à vérifier ; mais quand
    le tableau relit ensuite l'ancien score de cette équipe au moins deux fois en jeu, puis passe VRAIMENT au même
    nombre de buts, il y avait deux candidats pour le même but (un match sur trois avec 3 % de lectures bruitées ; plus
    encore pour un match en plusieurs vidéos, où la fin de la vidéo coupe le démenti de 60 s de ``_drop_scattered_highs``).

    ``items`` : (type, preuves, instant) dans l'ordre chronologique ; ``rows`` : lectures retenues, triées. Renvoie
    (fenêtre démentie, candidat gardé, instant de la lecture isolée, lectures contraires)."""
    pairs = []
    used: set[int] = set()
    for i, (kind, ev, second) in enumerate(items):
        if (not str(kind).startswith("score_change_window_") or ev.get("score_state_confirmed")
                or ev.get("time_precision") != "score_bracket_only" or ev.get("unfilmed_gap") or ev.get("across_parts")):
            continue
        side = ev.get("side")
        before, after = ev.get("before") or (), ev.get("after") or ()
        if side not in ("home", "away") or len(before) != 2 or len(after) != 2:
            continue
        k = 0 if side == "home" else 1
        if after[1 - k] != before[1 - k]:
            continue
        end = float(ev.get("bracket_end_second") or second)
        for j in range(i + 1, len(items)):
            kind2, ev2, second2 = items[j]
            b2, a2 = ev2.get("before") or (), ev2.get("after") or ()
            if (j in used or not str(kind2).startswith(("goal_candidate_", "score_change_window_")) or ev2.get("side") != side
                    or len(b2) != 2 or len(a2) != 2 or (b2[k], a2[k]) != (before[k], after[k])):
                continue
            start = float(ev2.get("bracket_start_second") or second2)
            between = [int(r["home_score" if k == 0 else "away_score"]) for r in rows
                       if end < float(r.get("second", 0) or 0) <= start and not _status_blocked(r)]
            low = sum(1 for v in between if v == before[k])
            high = sum(1 for v in between if v >= after[k])
            # Démenti : l'ancien score relu au moins deux fois et deux fois plus souvent que le score du pic (d'autres
            # lectures isolées peuvent tomber entre les deux sur un long intervalle).
            if low >= max(2, 2 * high) and low + high >= len(between) - max(1, len(between) // 10):
                pairs.append((i, j, end, low))
                used.add(j)
            elif between == [before[k]]:
                # P2-992 : « 0-2, 1-2, 0-2, 1-2 » : une seule lecture contraire ne départage pas (règle « truth gate v7 » :
                # la fenêtre reste à vérifier) ; elle renvoie au but suivant pour qu'il ne soit pas compté deux fois
                # (instant négatif = fenêtre gardée, liée au candidat ``j``).
                pairs.append((i, j, -float(second2), 1))
                used.add(j)
            break
    return pairs


def spike_note(second: float, count: int) -> str:
    return (f" Une lecture isolée de ce score à {_sec(second)}, démentie ensuite {count} fois par le tableau, "
            "a été écartée.")


def same_goal_note(second: float) -> str:
    return (f" Même changement de score que le but proposé à {_sec(second)} (une seule lecture contraire entre les deux) : "
            "un seul but au plus, à ne pas compter deux fois.")


def apply_spike_pairs(candidates: list, pairs: list, *, get, put) -> list:
    """Applique ``disproved_spike_pairs`` : pic démenti retiré (trace gardée dans le candidat suivant), ou fenêtre gardée
    et liée au but suivant (P2-992, instant négatif). ``get``/``put`` : lire / remplacer (preuves, résumé) d'un candidat."""
    drop = set()
    for i, j, second, count in pairs:
        if second < 0:
            ev, summary = get(candidates[i])
            put(candidates, i, dict(ev, same_score_change_as_second=round(-second, 2)), summary + same_goal_note(-second))
        else:
            ev, summary = get(candidates[j])
            put(candidates, j, dict(ev, earlier_disproved_reading={"second": round(second, 2), "disproved_by": count}),
                summary + spike_note(second, count))
            drop.add(i)
    return [c for n, c in enumerate(candidates) if n not in drop]


def _drop_disproved_spike_windows(stable: list[dict], candidates: list[AutoCandidate]) -> list[AutoCandidate]:
    def put(items, n, evidence, summary):
        items[n].evidence, items[n].summary = evidence, summary

    pairs = disproved_spike_pairs(stable, [(c.event_type, c.evidence, c.second) for c in candidates])
    return apply_spike_pairs(candidates, pairs, get=lambda c: (c.evidence, c.summary), put=put)


def infer_candidates(observations: list[dict], interesting_moments: list[dict], *,
                     time_scale: float = 1.0, period_s: int | None = None) -> list[AutoCandidate]:
    """``time_scale`` : secondes de la source par seconde de ``second`` (capture accélérée ×2 lue avant remise à
    l'échelle : 2). Sert seulement à reconnaître un morceau du match absent de la vidéo (P1-568)."""
    candidates: list[AutoCandidate] = []
    # P1-811 : lecture à la période contredite : pas une référence sûre ; l'écarter ne fait qu'élargir une fenêtre.
    stable = _stable_score([r for r in without_period_spikes(observations) if "period_rejected" not in r])
    prev = None
    prev_index = -1
    skipped_status_rows: list[dict] = []
    for index, row in enumerate(stable):
        # P1-536 : une ligne de ralenti / pause / fin ne devient jamais la référence de comparaison. Avant, le
        # bandeau « END OF Q1 4-2 » (but à la sirène affiché pendant la pause) remplaçait la dernière lecture en
        # jeu (3-2) puis la reprise 4-2 était comparée à lui : le but disparaissait sans trace.
        if prev is not None and _status_blocked(row):
            skipped_status_rows.append(row)
            continue
        # P1-538 : un écran de pause / temps mort / ralenti qui affiche DÉJÀ le nouveau score borne la fenêtre plus tôt
        # que la reprise du jeu (but à la sirène : « END OF Q1 4-2 » lu bien avant le début de Q2).
        if (prev is not None and not _status_blocked(row) and not prev.get("score_state_confirmed")
                and (int(row["home_score"]) < int(prev["home_score"]) or int(row["away_score"]) < int(prev["away_score"]))):
            # P1-990 : la lecture précédente était un pic isolé (gardé comme fenêtre à vérifier) et celle-ci le dément :
            # comparer à la dernière lecture sûre. Avant, « 0-0, 1-0 (pic), 0-1 » ne donnait rien : le but adverse marqué
            # juste après le pic disparaissait sans trace.
            for back in range(prev_index - 1, -1, -1):
                if not _status_blocked(stable[back]) and stable[back].get("score_state_confirmed"):
                    prev, prev_index = stable[back], back
                    break
        narrowed = _narrow_bracket_end(prev, row, skipped_status_rows) if prev is not None else row
        skipped_status_rows = []
        if prev is not None:
            period_changed = (
                row.get("period") is not None
                and prev.get("period") is not None
                and int(row["period"]) != int(prev["period"])
            )
            if period_changed:
                conf = min(float(row.get("ocr_confidence", 0.5)), float(prev.get("ocr_confidence", 0.5))) * 0.85
                summary = f"Changement de période au tableau d'affichage : Q{prev['period']} → Q{row['period']}."
                skipped = [q for q in range(int(prev["period"]) + 1, int(row["period"]))]
                unread = _unread_between(observations, prev, row, time_scale) if skipped else None
                if skipped and unread:
                    names = ", ".join(f"Q{q}" for q in skipped)
                    summary += (f" {names} jamais lue{'s' if len(skipped) > 1 else ''} : tableau de score non lu pendant "
                                f"{int(round((unread[1] - unread[0]) * max(1.0, float(time_scale or 1.0))))} s de vidéo (illisible, masqué, ou période non filmée) : "
                                "ce passage est à vérifier")
                    if (row["home_score"], row["away_score"]) != (prev["home_score"], prev["away_score"]):
                        summary += (f" ; bandeau {prev['home_score']}-{prev['away_score']} → "
                                    f"{row['home_score']}-{row['away_score']}, buts non comptés")
                    summary += "."
                elif skipped:
                    # P1-338 : période(s) sautée(s) = partie du match absente de la vidéo ; le score qui a changé
                    # entre-temps n'est pas compté comme des buts vus.
                    summary += (f" {'Période' if len(skipped) < 2 else 'Périodes'} "
                                f"{', '.join(f'Q{q}' for q in skipped)} absente{'s' if len(skipped) > 1 else ''} de la vidéo")
                    if (row["home_score"], row["away_score"]) != (prev["home_score"], prev["away_score"]):
                        summary += (f" : bandeau {prev['home_score']}-{prev['away_score']} → "
                                    f"{row['home_score']}-{row['away_score']}, buts non filmés, non comptés")
                    summary += "."
                candidates.append(AutoCandidate(
                    float(row["second"]), "period_change_candidate", conf, confidence_label(conf),
                    summary,
                    {
                        "before_period": prev["period"], "after_period": row["period"],
                        "signal": "scoreboard_ocr", "bracket_start_second": float(prev.get("second", 0)),
                        "bracket_end_second": float(row.get("second", 0)),
                        "play_state": "quarter_break_or_period_transition",
                        "skipped_periods": skipped,
                        "unread_between": unread,
                        "before": [prev["home_score"], prev["away_score"]],
                        "after": [row["home_score"], row["away_score"]],
                    },
                ))
                dh = int(row["home_score"]) - int(prev["home_score"])
                da = int(row["away_score"]) - int(prev["away_score"])
                if not skipped and not _status_blocked(prev) and _both_sides_scored(dh, da):
                    # P1-541 : les deux équipes ont marqué entre la dernière lecture d'une période et la première de la
                    # suivante : deux fenêtres à vérifier (jamais comptées), rattachées à la période qui se termine.
                    jump = _across_period_jump_note(prev, row, time_scale, period_s,
                                                   _period_end_corroborated(stable, prev_index, index, time_scale))
                    for cand in _both_sides_windows(prev, narrowed, dh, da, interesting_moments):
                        cand.summary += (f" Changement vu de part et d'autre de la fin de la période Q{prev['period']}"
                                         + (f".{jump}" if jump else " : à vérifier sur la vidéo."))
                        cand.second = float(prev.get("second", 0) or 0)
                        cand.evidence["period"] = prev["period"]
                        cand.evidence["time_precision"] = "score_bracket_across_period_end"
                        if jump:
                            cand.evidence["unfilmed_jump"] = True
                        candidates.append(cand)
                elif not skipped and not _status_blocked(prev) and dh >= 0 and da >= 0 and 0 < dh + da <= 2 and (dh == 0 or da == 0):
                    # P1-536 : score changé entre la dernière lecture d'une période et la première de la suivante
                    # (but à la sirène, ou correction du bandeau pendant la pause) : jamais compté comme but (règle
                    # « truth gate v7 »), mais gardé comme fenêtre à vérifier au lieu de disparaître sans trace.
                    side, delta = ("home", dh) if dh else ("away", da)
                    cand = _score_change_candidate(prev, narrowed, side, delta, interesting_moments, strict_goal=False)
                    jump = _across_period_jump_note(prev, row, time_scale, period_s,
                                                   _period_end_corroborated(stable, prev_index, index, time_scale))
                    cand.summary += (f" Changement vu de part et d'autre de la fin de la période Q{prev['period']}"
                                     + (f".{jump}" if jump else " (but probable à la sirène) : à vérifier sur la vidéo."))
                    # Rattaché à la période qui se termine (le but n'a pas pu être marqué pendant la pause).
                    cand.second = float(prev.get("second", 0) or 0)
                    cand.evidence["period"] = prev["period"]
                    cand.evidence["time_precision"] = "score_bracket_across_period_end"
                    if jump:
                        cand.evidence["unfilmed_jump"] = True
                    candidates.append(cand)
                prev, prev_index = row, index
                continue

            if _status_blocked(prev) or _status_blocked(row):
                prev, prev_index = row, index
                continue

            dh = row["home_score"] - prev["home_score"]
            da = row["away_score"] - prev["away_score"]
            clock_state = _clock_state(prev, row)
            reset_like = clock_state in {"period_reset", "clock_reset_or_inconsistent"}
            # P1-568 : morceau du match absent de la vidéo entre les deux lectures (jamais un but vu).
            gap = _unfilmed_gap(stable, prev_index, index, max(1.0, float(time_scale or 1.0))) if (dh or da) and not reset_like and prev_index >= 0 else None
            before_count = len(candidates)
            start_ref = _bracket_start(stable, prev_index, row) if (dh or da) and not reset_like else prev
            if start_ref is not prev:
                prev_for_window, prev = prev, start_ref
            else:
                prev_for_window = None
            if not reset_like and dh == 1 and da == 0:
                strict = bool(row.get("score_state_confirmed")) and gap is None
                candidates.append(_score_change_candidate(prev, narrowed, "home", 1, interesting_moments, strict_goal=strict))
            elif not reset_like and da == 1 and dh == 0:
                strict = bool(row.get("score_state_confirmed")) and gap is None
                candidates.append(_score_change_candidate(prev, narrowed, "away", 1, interesting_moments, strict_goal=strict))
            elif not reset_like and ((dh in (1, 2) and da == 0) or (da in (1, 2) and dh == 0)):
                side, delta = ("home", dh) if dh else ("away", da)
                candidates.append(_score_change_candidate(prev, narrowed, side, delta, interesting_moments, strict_goal=False))
            elif not row.get("score_rebase") and _both_sides_scored(dh, da):
                # P1-541 : 3-2 → 4-3 entre deux lectures (bandeau masqué pendant un temps mort plein écran, lectures
                # espacées d'un long match) : avant, AUCUNE trace et le score final lu différait des buts listés.
                for cand in _both_sides_windows(prev, narrowed, dh, da, interesting_moments):
                    if reset_like:
                        cand.summary += _RESET_NOTE
                    candidates.append(cand)
            if prev_for_window is not None:
                for cand in candidates[before_count:]:
                    cand.summary += _widened_note(prev_for_window)
                    cand.evidence["bracket_start_widened_from"] = round(float(prev_for_window.get("second", 0) or 0), 2)
                prev = prev_for_window
            if gap is not None:
                for cand in candidates[before_count:]:
                    cand.summary += _unfilmed_note(gap)
                    cand.evidence["unfilmed_gap"] = gap
                    cand.evidence["counting_rule"] = "not counted as a confirmed goal"
            elif reset_like and not row.get("score_rebase") and ((dh in (1, 2) and da == 0) or (da in (1, 2) and dh == 0)):
                # P1-541 : chrono remonté sans période lue (nouvelle période probable, but à la sirène) : avant, le
                # changement de score disparaissait sans trace. Fenêtre à vérifier, jamais comptée.
                side, delta = ("home", dh) if dh else ("away", da)
                cand = _score_change_candidate(prev, narrowed, side, delta, interesting_moments, strict_goal=False)
                cand.summary += _RESET_NOTE
                candidates.append(cand)
        prev, prev_index = row, index

    candidates = _drop_disproved_spike_windows(stable, candidates)
    from services.scoreboard_refine import replay_doubts
    doubts = replay_doubts(stable)
    for cand in candidates:
        start = cand.evidence.get("bracket_start_second")
        if start in doubts and cand.event_type.startswith(("goal_candidate_", "score_change_window_")):
            cand.evidence["replay_possible_before"] = True
            cand.summary += (" Images trop espacées juste avant pour écarter un ralenti sans mention : si le but n'est pas "
                             "dans cette fenêtre, regarder les 25 secondes qui la précèdent.")

    trailing = _trailing_status_score_window(prev, skipped_status_rows, interesting_moments)
    if trailing is not None:
        candidates.append(trailing)
    _relabel_shootout(stable, candidates)

    for item in interesting_moments[:16]:
        sec = float(item.get("second", 0))
        score = float(item.get("score", 0))
        if any(abs(sec - c.second) < 4 for c in candidates):
            continue
        conf = min(0.55, max(0.2, score * 0.55))
        candidates.append(AutoCandidate(
            sec, "unclassified_action_candidate", conf, "LOW",
            "Forte activité visuelle détectée ; le type d'action nécessite des modèles ballon / joueuses / son et n'est jamais compté comme un but à lui seul.",
            {"visual_activity_score": round(score, 3), "signal": "visual_baseline", "counting_rule": "never a goal without scoreboard transition"},
        ))
    return sorted(candidates, key=lambda x: x.second)


def build_auto_summary(observations: list[dict], periods: list[dict], candidates: list[AutoCandidate]) -> dict:
    goals = [c for c in candidates if c.event_type.startswith("goal_candidate")]
    score_windows = [c for c in candidates if c.event_type.startswith("score_change_window")]
    replay_rows = [row for row in observations if _status_kind(row) == "replay"]
    break_rows = [row for row in observations if _status_kind(row) == "break"]
    final_rows = [row for row in observations if _status_kind(row) == "final"]
    return {
        "scoreboard_observations": len(observations),
        "periods_observed": len(periods),
        "goal_candidates": len(goals),
        "multi_goal_score_windows": len(score_windows),
        "score_changes_with_visual_focus": len([c for c in goals + score_windows if c.evidence.get("visual_focus_second") is not None]),
        "action_candidates": len(candidates),
        "replay_observations_ignored_for_goals": len(replay_rows),
        "break_observations_ignored_for_goals": len(break_rows),
        "final_observations_ignored_for_goals": len(final_rows),
        "autonomy_level": "Score lu sur un tableau d'affichage stable, ralentis et pauses écartés, revue visuelle à faire",
        "next_required_models": ["lecture fine du tableau d'affichage", "détection des joueuses / équipes", "suivi du ballon", "classification possession / événements"],
        "scientific_honesty": (
            "Un but ne peut venir que d'un passage stable à +1 au tableau d'affichage pour une seule équipe. "
            "Ralentis, pauses entre périodes, écrans finaux, remises à zéro et pics visuels ne créent jamais de but. "
            "L'activité visuelle peut indiquer où revoir, mais ne prouve jamais l'instant réel du but."
        ),
    }
