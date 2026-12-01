"""Mise en cohérence des détections automatiques (R20).

Une seule passe, appliquée avant tout calcul, pour que le rapport, la page statistiques et le
tableau en direct comptent la même chose :

1. temps morts : actions détectées pendant l'avant-match, une pause ou l'après-match écartées ;
2. couleurs : la couleur de bonnet la plus associée à chaque équipe attribue les actions
   « équipe indéterminée » et corrige celles justifiées par le seul tableau de score ;
3. doublons : « tir arrêté » suivi d'un « but » de la même équipe en moins de 3 s = un seul tir ;
   un arrêt suivi d'un but adverse dans les 2 s n'est pas un arrêt ;
4. score affiché : chaque hausse lue au tableau doit correspondre à un but ; les buts sans équipe
   sont attribués, les buts manquants ajoutés (marqués « déduit du score »), les buts en trop
   écartés ;
5. sanctions : un tir de penalty implique un penalty provoqué/concédé ; un début de supériorité
   implique une exclusion provoquée/commise, si elles n'ont pas été vues ;
6. périodes et chrono : repris de la lecture du tableau la plus proche.

Chaque correction est marquée sur l'action (champ ``adjusted``) et comptée dans ``stats``.
"""
from __future__ import annotations

import re
from collections import Counter

SHOTS = {"goal", "shot_on_target", "shot_off_target", "shot_blocked", "shot_unknown"}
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


def _clean_series(readings, side):
    """Plus longue sous-suite croissante (au sens large) des scores lus pour une équipe."""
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
        out.append(pts[i]); i = prev[i]
    out.reverse()
    # Une lecture qui fait sauter le score de plus de 3 buts n'est gardée que si elle est confirmée
    # par une autre lecture identique dans les 2 minutes.
    def confirmed(t, v):
        return any(t2 != t and v2 == v and abs(t2 - t) <= 120 for t2, v2 in pts)
    kept = []
    for t, v in out:
        last = kept[-1][1] if kept else 0
        if v - last <= 3 or confirmed(t, v):
            kept.append((t, v))
    return kept


def reconcile(actions, segments, readings):
    stats = Counter()
    segments = sorted(segments, key=lambda s: s["start"])
    actions = [dict(a) for a in actions]

    # 1. Temps morts
    dead = [(s["start"], s["end"]) for s in segments if s.get("state") in DEAD_STATES]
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
            other = votes[OTHER[side]].get(colour, 0)
            if n >= 3 and n >= 2 * other:
                colour_side[colour] = side
    if len(set(colour_side.values())) < len(colour_side):   # même couleur pour deux équipes : inutilisable
        colour_side = {}
    stats["couleurs"] = {c: s for c, s in colour_side.items()}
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
        if a["event_type"] != "goal" or a["side"] not in OTHER:
            continue
        for b in ordered[max(0, i - 8):i]:
            if not b.get("counted") or a["second"] - b["second"] > 3:
                continue
            if b["side"] == a["side"] and b["event_type"] in {"shot_on_target", "shot_unknown", "goal"} and b is not a:
                _drop(b, "Même tir que le but enregistré juste après.", stats, "doublons_tir")
            elif b["side"] == OTHER[a["side"]] and b["event_type"] == "save" and a["second"] - b["second"] <= 2:
                _drop(b, "Arrêt contredit par le but qui suit immédiatement.", stats, "arrets_contredits")

    # 4. Recalage sur le score affiché
    readings = sorted((r for r in readings if r.get("second") is not None), key=lambda r: r["second"])
    final_score = {}
    for side in ("for", "against"):
        series = _clean_series(readings, side)
        if not series:
            continue
        final_score[side] = series[-1][1]
        points = [(0.0, 0)] + series
        used = set()
        for (t0, s0), (t1, s1) in zip(points, points[1:]):
            # Le tableau peut être mis à jour quelques secondes après le but : fenêtre élargie,
            # mais un même but ne sert qu'une fois.
            lo, hi = t0 - 15, t1 + 3
            need = s1 - s0
            window = [a for a in actions if a.get("counted") and a["event_type"] == "goal"
                      and lo < a["second"] <= hi and id(a) not in used]
            mine = sorted((a for a in window if a["side"] == side), key=lambda a: a["second"])
            if len(mine) < need:
                for a in sorted((a for a in window if a["side"] == "unknown"), key=lambda a: -a["second"]):
                    if len(mine) >= need:
                        break
                    a["side"], a["adjusted"] = side, "score"
                    mine.append(a); stats["buts_attribues_score"] += 1
            if len(mine) < need:
                pending = sorted((a for a in actions if a.get("counted") and a["side"] == side
                                  and a["event_type"] in {"shot_unknown", "shot_on_target"} and t0 < a["second"] <= hi),
                                 key=lambda a: (a["event_type"] != "shot_unknown", -a["second"]))
                for a in pending:
                    if len(mine) >= need:
                        break
                    a["event_type"], a["adjusted"] = "goal", "score"
                    mine.append(a); stats["tirs_requalifies_buts"] += 1
            while len(mine) < need:
                seg = _segment_of(segments, t1)
                g = _synthetic("goal", side, max(t0, t1 - 1), seg.get("index", 0),
                               f"But déduit du tableau de score : {s0} → {s1} entre {int(t0 // 60)}:{int(t0 % 60):02d} et {int(t1 // 60)}:{int(t1 % 60):02d} (vidéo).")
                actions.append(g); mine.append(g); stats["buts_ajoutes_score"] += 1
            mine.sort(key=lambda a: a["second"])
            keep = mine[:max(need, 0)] if need >= 0 else []
            used.update(id(a) for a in keep)
            for a in mine[len(keep):]:
                # En trop : seulement si le but est nettement avant la lecture suivante et que
                # l'intervalle est court (sinon il appartient peut-être à la hausse suivante).
                if t0 + 3 < a["second"] <= t1 - 15 and t1 - t0 <= 600:
                    _drop(a, f"But non confirmé par le tableau de score ({s0} → {s1}).", stats, "buts_ecartes_score")
        # Buts après la dernière lecture : rien à vérifier.
    stats["score_final_lu"] = final_score

    # 5. Sanctions impliquées
    counted = [a for a in actions if a.get("counted")]
    for a in counted:
        if a["side"] not in OTHER:
            continue
        if a["event_type"] in SHOTS and (a.get("shot_type") == "penalty" or a.get("zone") == "penalty"):
            if not any(b.get("counted") and b["event_type"] in {"penalty_earned", "penalty_committed"}
                       and 0 <= a["second"] - b["second"] <= 40 for b in actions):
                seg = _segment_of(segments, a["second"])
                actions.append(_synthetic("penalty_earned", a["side"], max(0, a["second"] - 1), seg.get("index", 0),
                               "Penalty déduit du tir de penalty observé juste après."))
                stats["penalties_deduits"] += 1
        if a["event_type"] == "power_play_start":
            if not any(b.get("counted") and b["event_type"] in {"exclusion_earned", "exclusion_committed"}
                       and 0 <= a["second"] - b["second"] <= 15 for b in actions):
                seg = _segment_of(segments, a["second"])
                actions.append(_synthetic("exclusion_earned", a["side"], max(0, a["second"] - .5), seg.get("index", 0),
                               "Exclusion déduite du début de supériorité observé."))
                stats["exclusions_deduites"] += 1
        if a["event_type"] == "penalty_kill_start" and OTHER.get(a["side"]):
            if not any(b.get("counted") and b["event_type"] in {"exclusion_earned", "exclusion_committed"}
                       and 0 <= a["second"] - b["second"] <= 15 for b in actions):
                seg = _segment_of(segments, a["second"])
                actions.append(_synthetic("exclusion_committed", a["side"], max(0, a["second"] - .5), seg.get("index", 0),
                               "Exclusion déduite du début d'infériorité observé."))
                stats["exclusions_deduites"] += 1
    # Une exclusion/penalty vu d'un seul côté est reporté sur l'autre équipe dans les calculs
    # (provoqué par X = commis par Y) : rien à dupliquer ici.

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
                    a["game_clock_seconds"] = round(gc, 1); a["clock_estimated"] = True
            stats["periodes_du_tableau"] += 1
    stats["lectures_score"] = len(readings)
    actions.sort(key=lambda a: a["second"])
    return actions, dict(stats)
