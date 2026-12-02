"""Statistiques dérivées des actions automatiques (R21).

Les détections du moteur vidéo donnent des actions isolées (tirs, buts, arrêts, passes,
sanctions…). Les tableaux « performance » attendent en plus des possessions, des situations
(6c6, 6c5, 5c6, penalty, contre-attaque), des engagements, des buts encaissés, des fins
d'attaque classées… Ce module les reconstruit à partir des règles du water-polo :

* possession : l'équipe qui tire, passe, perd le ballon… a le ballon ; celle qui arrête,
  contre, commet une faute ou une exclusion défend. Un but, un arrêt, un tir non cadré, une
  perte ou une interception terminent l'attaque ; un trou de plus de 35 s sans observation la
  termine en « non classée » (rien n'est inventé entre deux observations) ;
* situation : tir de penalty -> penalty ; exclusion de la défense pendant l'attaque -> 6c5 (et
  5c6 pour l'autre équipe) ; attaque lancée après un arrêt, une interception, une perte ou un
  tir manqué et conclue par un tir en moins de 12 s APRÈS LA RÉCUPÉRATION du ballon (fin de
  l'attaque adverse) -> contre-attaque ; sinon 6c6. Le délai part de la récupération et non de
  la première action vue : le moteur voit surtout les tirs, si bien qu'une attaque « commence »
  souvent par son tir, ce qui classait à tort presque tout en contre-attaque (R25) ;
* faute offensive : une faute de l'équipe en possession termine son attaque (« faute offensive ») ;
* engagement : première possession de chaque période ;
* buts encaissés, fautes subies, sanctions miroir, erreurs non provoquées, chrono expiré ;
* replis : contre-attaque adverse conclue par un tir en moins de 10 s = repli tardif,
  sinon repli rapide.

Chaque élément produit porte ``derived=True`` : il est déduit, pas observé directement.
Distances, vitesses, sprints, temps de jeu et fatigue ne sont PAS déduits : ils exigent un
suivi calibré des joueuses.
"""
from __future__ import annotations

from collections import Counter

OTHER = {"for": "against", "against": "for"}
SHOTS = {"goal", "shot_on_target", "shot_off_target", "shot_blocked", "shot_unknown"}
ATTACK = SHOTS | {"pass_complete", "bad_pass", "pass_unknown", "assist", "key_pass", "possession_start",
                  "touch", "centre_touch", "action_created", "turnover", "counterattack_start",
                  "power_play_start", "exclusion_earned", "penalty_earned", "duel_won"}
DEFENCE = {"save", "block", "exclusion_committed", "penalty_committed", "foul", "penalty_kill_start",
           "defensive_recovery_start"}
GAIN = {"interception", "recovery", "goalkeeper_restart"}       # l'équipe récupère le ballon
MAX_GAP = 35.0
COUNTER_WINDOW = 12.0     # récupération -> tir : contre-attaque
LATE_RECOVERY = 10.0      # contre-attaque adverse conclue en moins de 10 s : repli tardif


def _is_penalty_shot(a):
    return a["event_type"] in SHOTS and (a.get("shot_type") == "penalty" or a.get("zone") == "penalty")


def _possession_owner(a):
    t, s = a["event_type"], a.get("side")
    if s not in OTHER:
        return None
    if t in ATTACK or t in GAIN:
        return s
    if t in DEFENCE:
        return OTHER[s]
    return None


def _terminal(a):
    """(issue, équipe qui récupère) si l'action termine l'attaque en cours."""
    t, s = a["event_type"], a.get("side")
    if s not in OTHER:
        return None
    if t == "goal":
        return "goal", OTHER[s]
    if t == "save":
        return "save", s
    if t == "shot_off_target":
        return "off_target", OTHER[s]
    if t in {"turnover", "bad_pass"}:
        cause = a.get("cause")
        return ("offensive_foul" if cause == "offensive_foul" else
                "shot_clock" if cause == "shot_clock" else
                "handling" if cause in {"handling", "technical"} else "bad_pass"), OTHER[s]
    if t == "interception":
        return "steal", s
    if t == "possession_end" and a.get("possession_outcome") not in (None, "unknown"):
        return a["possession_outcome"], None
    return None


def build_possessions(actions, boundaries=()):
    """Découpe les actions comptées en attaques. ``boundaries`` : instants de reprise
    (début de période) qui ferment l'attaque en cours."""
    # Les buts déduits du seul score final (heure inconnue) restent dans les totaux mais ne
    # servent pas à découper les attaques : leur instant n'est pas observé.
    rows = sorted((a for a in actions if a.get("counted") and not a.get("time_unknown")), key=lambda a: a["second"])
    bounds = sorted(boundaries)
    poss, cur = [], None

    def close(outcome, end):
        nonlocal cur
        if cur:
            cur["end"] = end
            cur["outcome"] = cur.get("outcome") or outcome
            poss.append(cur)
        cur = None

    next_owner, last_t = None, None
    for a in rows:
        t = a["second"]
        if cur and (t - cur["last"] > MAX_GAP or any(cur["last"] < b <= t for b in bounds)):
            crossed = any(cur["last"] < b <= t for b in bounds)
            close("period_end" if crossed else "unknown", cur["last"])
            next_owner = None
        if cur and a.get("side") == cur["side"] and a["event_type"] == "foul":
            # Faute sifflée contre l'équipe en possession : faute offensive, le ballon change.
            cur["actions"].append(a)
            close("offensive_foul", t)
            next_owner = OTHER[a["side"]]
            continue
        owner = _possession_owner(a)
        if owner is None and a["event_type"] not in {"possession_end"}:
            if cur:
                cur["actions"].append(a)
            continue
        if owner is not None and (cur is None or owner != cur["side"]):
            if cur:
                close("unknown", cur["last"])
            started_by, gain = None, t
            if poss and poss[-1]["end"] >= t - MAX_GAP and poss[-1]["side"] != owner:
                # Récupération = fin de l'attaque adverse (arrêt, interception, perte…).
                started_by, gain = poss[-1]["outcome"], poss[-1]["end"]
            cur = {"side": owner, "start": t, "last": t, "actions": [], "outcome": None,
                   "after": started_by, "gain": gain, "first_shot": None}
        if cur is None:
            continue
        cur["actions"].append(a)
        cur["last"] = t
        if a["event_type"] in SHOTS and a.get("side") == cur["side"] and cur["first_shot"] is None:
            cur["first_shot"] = t
        term = _terminal(a)
        if term and (a.get("side") == cur["side"] or a["event_type"] in {"save", "interception"}):
            close(term[0], t)
            next_owner = term[1]
        last_t = t
    if cur:
        close("unknown", cur["last"])
    return poss


def _counter_delay(p):
    """Secondes entre la récupération du ballon et le premier tir de l'attaque."""
    if p["first_shot"] is None:
        return None
    return p["first_shot"] - p.get("gain", p["start"])


def _situation(p, actions):
    side, other = p["side"], OTHER[p["side"]]
    acts = p["actions"]
    if any(_is_penalty_shot(a) and a.get("side") == side for a in acts):
        return "penalty"
    if any(a["event_type"] in {"exclusion_committed", "penalty_kill_start"} and a.get("side") == other for a in acts) \
            or any(a["event_type"] in {"exclusion_earned", "power_play_start"} and a.get("side") == side for a in acts):
        return "power_play"
    if any(a["event_type"] == "counterattack_start" and a.get("side") == side for a in acts):
        return "counterattack"
    delay = _counter_delay(p)
    if p["after"] in {"save", "steal", "bad_pass", "handling", "off_target", "offensive_foul", "shot_clock"} \
            and delay is not None and delay <= COUNTER_WINDOW:
        return "counterattack"
    return "even_attack"


def period_boundaries(actions, segments, readings):
    """Débuts de période : changement de période lu au tableau, ou reprise après une pause."""
    out = set()
    timed = sorted((r for r in readings if r.get("period")), key=lambda r: r["second"])
    for a, b in zip(timed, timed[1:]):
        if b["period"] > a["period"]:
            out.add(b["second"])
    segs = sorted(segments, key=lambda s: s["start"])
    for a, b in zip(segs, segs[1:]):
        if a.get("state") in {"break", "pre_match"} and b.get("state") in {"in_play", "mixed", "unknown"}:
            out.add(b["start"])
    return sorted(out)


def _event(kind, side, second, phase, period, clock=None, outcome=None):
    note = []
    if period:
        note.append(f"period={int(period)}")
    if clock is not None:
        note.append(f"game_clock_s={round(float(clock), 1)}")
    if outcome:
        note.append(f"outcome={outcome}")
    return {"event_type": kind, "perspective": side, "phase": phase, "second": second,
            "note": " ".join(note), "confidence": "AUTOMATIC", "derived": True}


def derive(actions, segments=(), readings=()):
    """Renvoie (événements au format des tableaux de performance, résumé des dérivations)."""
    counted = [a for a in actions if a.get("counted") and not a.get("is_replay")]
    bounds = period_boundaries(counted, segments, readings)
    poss = build_possessions(counted, bounds)
    stats = Counter()
    phase_of = {}
    events = []
    for p in poss:
        sit = _situation(p, counted)
        p["situation"] = sit
        for a in p["actions"]:
            if a.get("phase") in (None, "unknown", "auto"):
                phase_of[id(a)] = sit if a.get("side") == p["side"] else (
                    "penalty_kill" if sit == "power_play" else "penalty" if sit == "penalty"
                    else "even_defence" if sit == "even_attack" else "defensive_recovery")
        period = next((a.get("period") for a in p["actions"] if a.get("period")), None)
        events.append(_event("possession_end", p["side"], p["end"], sit, period, outcome=p["outcome"]))
        stats["possessions"] += 1
        stats["possessions_" + p["side"]] += 1
        if sit == "power_play":
            ok = "goal" if p["outcome"] == "goal" else "no_goal"
            events.append(_event("power_play_end", p["side"], p["end"], "power_play", period, outcome=ok))
            events.append(_event("penalty_kill_end", OTHER[p["side"]], p["end"], "penalty_kill", period, outcome=ok))
        if sit == "counterattack":
            events.append(_event("counterattack_start", p["side"], p["start"], "counterattack", period))
            delay = _counter_delay(p)
            late = delay is not None and delay <= LATE_RECOVERY
            events.append(_event("late_recovery" if late else "fast_recovery", OTHER[p["side"]], p["start"], "defensive_recovery", period))
        if p["outcome"] == "shot_clock":
            events.append(_event("shot_clock_expired", p["side"], p["end"], sit, period))
    # Engagements : première attaque après chaque début de période (et du match).
    starts = [0.0] + list(bounds)
    for b in starts:
        first = next((p for p in poss if p["start"] >= b), None)
        if first and (first["start"] - b) <= 90:
            events.append(_event("swim_off_won", first["side"], first["start"], "restart", None))
            events.append(_event("swim_off_lost", OTHER[first["side"]], first["start"], "restart", None))
            stats["engagements"] += 1
    for a in counted:
        side = a.get("side")
        if side not in OTHER:
            continue
        phase = phase_of.get(id(a), a.get("phase") or "auto")
        if _is_penalty_shot(a):
            phase = "penalty"
        kind = a["event_type"]
        if kind in {"counterattack_start", "possession_end", "possession_start"}:
            continue          # recalculés ci-dessus
        if kind == "timeout":
            kind = "timeout_start"
        if kind == "turnover" and a.get("cause") in {"handling", "technical"}:
            events.append(_event("unforced_error", side, a["second"], phase, a.get("period"), a.get("game_clock_seconds")))
        events.append(dict(_event(kind, side, a["second"], phase, a.get("period"), a.get("game_clock_seconds")),
                           derived=bool(a.get("derived")), cap_number=a.get("cap_number")))
        if kind == "goal":
            events.append(_event("goal_against", OTHER[side], a["second"], phase, a.get("period")))
        if kind == "foul":
            events.append(_event("foul_earned", OTHER[side], a["second"], phase, a.get("period")))
    for a in counted:
        if id(a) in phase_of:
            a["phase"] = phase_of[id(a)]
            a["phase_derived"] = True
    stats["situations"] = dict(Counter(p["situation"] for p in poss))
    stats["issues"] = dict(Counter(p["outcome"] for p in poss))
    stats["debuts_periode"] = len(bounds)
    return sorted(events, key=lambda e: e["second"]), dict(stats), poss


def effective_time(readings, period_seconds=480):
    """Temps de jeu effectif mesuré au chrono du tableau (R25) : entre deux lectures de la même
    période, la baisse du chrono est du temps de jeu réel (arrêts de jeu exclus). Seules les
    baisses compatibles avec le temps vidéo écoulé sont retenues ; aucune extrapolation."""
    timed = sorted((r for r in readings if r.get("period") and isinstance(r.get("game_clock_seconds"), (int, float))),
                   key=lambda r: r["second"])
    per = Counter()
    for a, b in zip(timed, timed[1:]):
        if a["period"] != b["period"]:
            continue
        drop = float(a["game_clock_seconds"]) - float(b["game_clock_seconds"])
        if 0 < drop <= (b["second"] - a["second"]) + 2:
            per[int(a["period"])] += drop
    if not per:
        return None
    periods = sorted(per)
    total = sum(per.values())
    expected = period_seconds * max(4, periods[-1] if periods else 4)
    return {"par_periode": {str(p): round(per[p]) for p in periods}, "total_seconds": round(total),
            "couverture_pct": round(min(100.0, 100 * total / expected), 1),
            "note": "Mesuré au chrono du tableau entre deux lectures d'une même période ; "
                    "les plages sans chrono lisible ne sont pas comptées."}
