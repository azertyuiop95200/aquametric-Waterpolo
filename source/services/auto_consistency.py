"""Mise en cohérence des détections automatiques (R20).

Une seule passe, appliquée avant tout calcul, pour que le rapport, la page statistiques et le
tableau en direct comptent la même chose :

1. temps morts : actions détectées pendant l'avant-match, une pause ou l'après-match écartées ;
2. couleurs : la couleur de bonnet la plus associée à chaque équipe attribue les actions
   « équipe indéterminée » et corrige celles justifiées par le seul tableau de score ;
3. doublons : « tir arrêté » suivi d'un « but » de la même équipe en moins de 3 s = un seul tir ;
   un arrêt suivi d'un but adverse dans les 2 s n'est pas un arrêt ; la passe « discipline »
   ne recompte ni un tir de penalty déjà vu, ni une même décision arbitrale ;
4. score affiché : lectures inversées corrigées, sauts invraisemblables rejetés ; chaque hausse
   doit correspondre à un but : buts sans équipe attribués, buts manquants ajoutés (marqués
   « déduit »), buts en trop écartés là où le tableau est lu de façon dense ;
5. sanctions : penalty / exclusion déduits du tir de penalty ou de la supériorité ; une sanction
   vue d'un seul côté est reportée sur l'autre équipe (commise par X = provoquée par Y) ;
6. périodes et chrono : repris de la lecture du tableau la plus proche.

Chaque correction est marquée sur l'action (``adjusted`` / ``derived``) et comptée dans ``stats``.
"""
from __future__ import annotations

import re
from collections import Counter

SHOTS = {"goal", "shot_on_target", "shot_off_target", "shot_blocked", "shot_unknown"}
SANCTIONS = {"foul", "exclusion_earned", "exclusion_committed", "penalty_earned", "penalty_committed",
             "power_play_start", "penalty_kill_start"}
MIRROR = {"exclusion_committed": "exclusion_earned", "exclusion_earned": "exclusion_committed",
          "penalty_committed": "penalty_earned", "penalty_earned": "penalty_committed"}
DEAD_STATES = {"break", "pre_match", "post_match"}
SCOREBOARD_ONLY = re.compile(r"score|tableau|affichage|bandeau|panneau|scoreboard", re.I)
REAL_CLUE = re.compile(r"bonnet|maillot|couleur|cap|cage|but attaqu|attaque vers|direction|gardien|banc|clair|sombre|fonc", re.I)
OTHER = {"for": "against", "against": "for"}


def _side_score(reading, side):
    return reading.get("team_score") if side == "for" else reading.get("opponent_score")


def _synthetic(kind, side, second, segment_index, evidence, confidence=.7):
    return {"second": round(float(second), 3), "event_type": kind, "side": side, "cap_number": None,
            "cap_colour": "unknown", "confidence": confidence, "evidence": evidence,
            "team_evidence": evidence, "identity_evidence": "", "cap_colour_evidence": "",
            "phase": "unknown", "period": None, "zone": "unknown", "cage_zone": "unknown", "hand": "unknown",
            "shot_type": "unknown", "pass_type": "unknown", "cause": "unknown", "pressure": "unknown",
            "decision": "unknown", "possession_outcome": "unknown", "game_clock_seconds": None,
            "receiver_cap_number": None, "is_replay": False, "segment_index": segment_index,
            "counted": True, "adjusted": "deduced", "derived": True}


def _drop(action, reason, stats, key):
    if action.get("counted"):
        action["counted"] = False
        action["conflict"] = reason
        stats[key] += 1


def _segment_of(segments, second):
    for seg in segments:
        if seg["start"] <= second < seg["end"]:
            return seg
    return segments[-1] if segments else {"index": 0}


def orient_readings(readings):
    """Le tableau (ou l'écran de fin) affiche parfois l'adversaire à gauche : le modèle inverse
    alors les deux scores. Programmation dynamique sur deux états (lu tel quel / inversé) qui
    minimise les baisses de score et les sauts invraisemblables."""
    full = [r for r in readings if isinstance(r.get("team_score"), int) and isinstance(r.get("opponent_score"), int)]
    if len(full) < 2:
        return readings, 0

    def pair(r, swap):
        return (r["opponent_score"], r["team_score"]) if swap else (r["team_score"], r["opponent_score"])

    def step(prev, cur, gap):
        allowed = 1 + max(0.0, gap) / 30.0
        cost = 0.0
        for a, b in zip(prev, cur):
            if b < a:
                cost += 10 + (a - b)
            elif b - a > allowed:
                cost += 5 * (b - a - allowed)
            else:
                cost += 0.01 * (b - a)
        return cost

    inf = float("inf")
    cost = [[0.0, 0.3]]          # inverser coûte un peu : en cas de doute, lecture telle quelle
    back = [[None, None]]
    for k in range(1, len(full)):
        gap = full[k]["second"] - full[k - 1]["second"]
        row, brow = [inf, inf], [None, None]
        for cur in (0, 1):
            for prev in (0, 1):
                c = cost[-1][prev] + step(pair(full[k - 1], prev), pair(full[k], cur), gap) + (0.3 if cur else 0)
                if c < row[cur]:
                    row[cur], brow[cur] = c, prev
        cost.append(row)
        back.append(brow)
    state = 0 if cost[-1][0] <= cost[-1][1] else 1
    states = [state]
    for k in range(len(full) - 1, 0, -1):
        state = back[k][state]
        states.append(state)
    states.reverse()
    flags = {id(r): st for r, st in zip(full, states)}
    out, swapped = [], 0
    for r in readings:
        if flags.get(id(r)):
            r = dict(r, team_score=r["opponent_score"], opponent_score=r["team_score"], swapped=True)
            swapped += 1
        out.append(r)
    return out, swapped


def _clean_series(readings, side):
    """Plus longue sous-suite croissante des scores lus, puis rejet des sauts invraisemblables
    (plus d'un but par tranche de 30 s de vidéo, +1 de tolérance)."""
    pts = [(r["second"], _side_score(r, side)) for r in readings if isinstance(_side_score(r, side), int)]
    if not pts:
        return []
    n = len(pts)
    best, prev = [1] * n, [-1] * n
    for i in range(n):
        for j in range(i):
            if pts[j][1] <= pts[i][1] and best[j] + 1 > best[i]:
                best[i], prev[i] = best[j] + 1, j
    i = max(range(n), key=lambda k: (best[k], -k))
    out = []
    while i >= 0:
        out.append(pts[i])
        i = prev[i]
    out.reverse()
    kept = []
    for t, v in out:
        lt, lv = kept[-1] if kept else (0.0, 0)
        if v - lv <= 1 + max(0.0, t - lt) / 30.0:
            kept.append((t, v))
    return kept


def _match_slots(slots, goals):
    """Appariement optimal points/intervalles : créneaux triés par fin, but le plus tôt possible."""
    used, pairs = set(), []
    goals = sorted(goals, key=lambda a: a["second"])
    for slot in sorted(slots, key=lambda x: x[1]):
        cand = next((g for g in goals if id(g) not in used and slot[0] < g["second"] <= slot[1]), None)
        if cand is not None:
            used.add(id(cand))
        pairs.append((slot, cand))
    return pairs, used


def reconcile(actions, segments, readings):
    stats = Counter()
    segments = sorted(segments, key=lambda s: s["start"])
    actions = [dict(a) for a in actions]

    # 1. Temps morts (plages de la passe principale ; la passe discipline couvre les mêmes)
    dead = sorted({(s["start"], s["end"]) for s in segments if s.get("state") in DEAD_STATES})
    for a in actions:
        if any(st <= a["second"] < en for st, en in dead):
            _drop(a, "Action détectée hors temps de jeu (pause, avant ou après match).", stats, "hors_jeu")
    stats["secondes_hors_jeu"] = round(sum(en - st for st, en in dead))

    # 2. Couleurs -> équipe
    votes = {"for": Counter(), "against": Counter()}
    for s in segments:
        for side, key in (("for", "team_cap_colour"), ("against", "opponent_cap_colour")):
            if s.get(key) not in (None, "unknown", "red", "other"):
                votes[side][s[key]] += 2
    for a in actions:
        if a.get("counted") and a.get("side") in votes and a.get("cap_colour") not in (None, "unknown", "red", "other") \
                and REAL_CLUE.search(a.get("team_evidence") or ""):
            votes[a["side"]][a["cap_colour"]] += 1
    colour_side = {}
    for side, c in votes.items():
        if c:
            colour, n = c.most_common(1)[0]
            if n >= 3 and n >= 2 * votes[OTHER[side]].get(colour, 0):
                colour_side[colour] = side
    if len(set(colour_side.values())) < len(colour_side):   # même couleur pour deux équipes : inutilisable
        colour_side = {}
    stats["couleurs"] = dict(colour_side)
    for a in actions:
        side = colour_side.get(a.get("cap_colour"))
        if not side or not a.get("counted"):
            continue
        if a.get("side") == "unknown":
            a["side"], a["adjusted"] = side, "colour"
            stats["equipe_par_couleur"] += 1
        elif a["side"] != side and SCOREBOARD_ONLY.search(a.get("team_evidence") or "") \
                and not REAL_CLUE.search(a.get("team_evidence") or ""):
            a["side"], a["adjusted"] = side, "colour"
            stats["equipe_corrigee_couleur"] += 1

    # 3. Doublons de tir
    ordered = sorted((a for a in actions if a.get("counted")), key=lambda a: a["second"])
    for i, a in enumerate(ordered):
        if a["event_type"] != "goal" or a["side"] not in OTHER or not a.get("counted"):
            continue
        for b in ordered[max(0, i - 8):i]:
            if not b.get("counted") or a["second"] - b["second"] > 3:
                continue
            if b["side"] == a["side"] and b["event_type"] in {"shot_on_target", "shot_unknown", "goal"}:
                if b.get("shot_type") == "penalty" or b.get("zone") == "penalty":
                    a["shot_type"], a["zone"] = "penalty", "penalty"
                _drop(b, "Même tir que le but enregistré juste après.", stats, "doublons_tir")
            elif b["side"] == OTHER[a["side"]] and b["event_type"] == "save" and a["second"] - b["second"] <= 2:
                _drop(b, "Arrêt contredit par le but qui suit immédiatement.", stats, "arrets_contredits")

    # 3b. Passe « discipline »
    ordered = sorted((a for a in actions if a.get("counted")), key=lambda a: a["second"])
    for a in ordered:
        if not a.get("counted"):
            continue
        if a["event_type"] in SHOTS and (a.get("shot_type") == "penalty" or a.get("zone") == "penalty"):
            twin = next((b for b in ordered if b is not a and b.get("counted") and b["side"] == a["side"]
                         and b["event_type"] in SHOTS and abs(b["second"] - a["second"]) <= 4
                         and b.get("shot_type") != "penalty"), None)
            if twin is not None:
                twin["shot_type"], twin["zone"] = "penalty", "penalty"
                if a["event_type"] == "goal":
                    twin["event_type"] = "goal"
                _drop(a, "Tir de penalty déjà compté par la passe principale.", stats, "doublons_penalty")
        elif a["event_type"] in SANCTIONS:
            for b in ordered:
                if b is not a and b.get("counted") and b["event_type"] == a["event_type"] and b["side"] == a["side"] \
                        and 0 < b["second"] - a["second"] <= 8:
                    _drop(b, "Même décision arbitrale vue deux fois.", stats, "doublons_sanction")

    # 4. Recalage sur le score affiché
    readings = sorted((r for r in readings if r.get("second") is not None), key=lambda r: r["second"])
    readings, stats["lectures_inversees"] = orient_readings(readings)
    final_score = {}
    for side in ("for", "against"):
        series = _clean_series(readings, side)
        if not series:
            continue
        final_score[side] = series[-1][1]
        points = [(0.0, 0)] + series
        slots = []
        for (t0, s0), (t1, s1) in zip(points, points[1:]):
            # Le tableau se met à jour quelques secondes après le but : marge de 15 s avant.
            slots += [(t0 - 15, t1 + 3, t0, t1, s0, s1)] * max(0, s1 - s0)
        goals = [a for a in actions if a.get("counted") and a["event_type"] == "goal" and a["side"] == side]
        pairs, used = _match_slots(slots, goals)
        # Buts en trop : seulement là où le tableau est lu de façon dense (deux lectures à moins
        # de 3 min encadrant le but) ; ailleurs on ne sait pas.
        for g in goals:
            if id(g) in used:
                continue
            around = [(a, b) for (a, _), (b, _) in zip(points, points[1:]) if a <= g["second"] <= b]
            if around and around[0][1] - around[0][0] <= 180:
                _drop(g, "But non confirmé par le tableau de score.", stats, "buts_ecartes_score")
        for slot, goal in pairs:
            if goal is not None:
                continue
            lo, hi, t0, t1, s0, s1 = slot
            cand = next((a for a in sorted(actions, key=lambda a: -a["second"]) if a.get("counted")
                         and a["event_type"] == "goal" and a["side"] == "unknown" and lo < a["second"] <= hi), None)
            if cand is not None:
                cand["side"], cand["adjusted"] = side, "score"
                stats["buts_attribues_score"] += 1
                continue
            cand = next((a for a in sorted(actions, key=lambda a: (a["event_type"] != "shot_unknown", -a["second"]))
                         if a.get("counted") and a["side"] == side and a["event_type"] in {"shot_unknown", "shot_on_target"}
                         and t0 < a["second"] <= hi), None)
            if cand is not None:
                cand["event_type"], cand["adjusted"] = "goal", "score"
                stats["tirs_requalifies_buts"] += 1
                continue
            seg = _segment_of(segments, t1)
            actions.append(_synthetic("goal", side, max(t0, t1 - 1), seg.get("index", 0),
                           f"But déduit du tableau de score : {s0} → {s1} entre {int(t0 // 60)}:{int(t0 % 60):02d} "
                           f"et {int(t1 // 60)}:{int(t1 % 60):02d} (vidéo)."))
            stats["buts_ajoutes_score"] += 1
    stats["score_final_lu"] = final_score

    # 5. Sanctions impliquées
    for a in [a for a in actions if a.get("counted") and a["side"] in OTHER]:
        seg = _segment_of(segments, a["second"])
        if a["event_type"] in SHOTS and (a.get("shot_type") == "penalty" or a.get("zone") == "penalty"):
            if not any(b.get("counted") and b["event_type"] in {"penalty_earned", "penalty_committed"}
                       and 0 <= a["second"] - b["second"] <= 40 for b in actions):
                actions.append(_synthetic("penalty_earned", a["side"], max(0, a["second"] - 1), seg.get("index", 0),
                               "Penalty déduit du tir de penalty observé juste après."))
                stats["penalties_deduits"] += 1
        elif a["event_type"] in {"power_play_start", "penalty_kill_start"}:
            kind = "exclusion_earned" if a["event_type"] == "power_play_start" else "exclusion_committed"
            if not any(b.get("counted") and b["event_type"] in {"exclusion_earned", "exclusion_committed"}
                       and 0 <= a["second"] - b["second"] <= 15 for b in actions):
                actions.append(_synthetic(kind, a["side"], max(0, a["second"] - .5), seg.get("index", 0),
                               "Exclusion déduite du changement de supériorité observé."))
                stats["exclusions_deduites"] += 1
    # Commise par X = provoquée par Y : une sanction vue d'un seul côté est reportée.
    for a in [a for a in actions if a.get("counted") and a["event_type"] in MIRROR and a["side"] in OTHER]:
        mirror, other = MIRROR[a["event_type"]], OTHER[a["side"]]
        if not any(b.get("counted") and b["event_type"] == mirror and b["side"] == other
                   and abs(b["second"] - a["second"]) <= 8 for b in actions):
            seg = _segment_of(segments, a["second"])
            actions.append(_synthetic(mirror, other, a["second"], seg.get("index", 0),
                           "Reporté depuis la même décision arbitrale vue côté adverse."))
            stats["sanctions_miroir"] += 1

    # 6. Périodes et chrono depuis le tableau
    timed = [r for r in readings if r.get("period")]
    for a in actions:
        if a.get("period"):
            continue
        before = [r for r in timed if r["second"] <= a["second"] + 1]
        ref = before[-1] if before else (timed[0] if timed else None)
        if ref and abs(ref["second"] - a["second"]) <= 240:
            a["period"] = ref["period"]
            if a.get("game_clock_seconds") is None and ref.get("game_clock_seconds") is not None and ref["second"] <= a["second"]:
                gc = ref["game_clock_seconds"] - (a["second"] - ref["second"])
                if gc >= 0:
                    a["game_clock_seconds"] = round(gc, 1)
                    a["clock_estimated"] = True
            stats["periodes_du_tableau"] += 1
    stats["lectures_score"] = len(readings)
    actions.sort(key=lambda a: a["second"])
    return actions, dict(stats)
