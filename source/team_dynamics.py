"""Dynamique d'équipe sans le ballon (R37).

Le ballon n'est suivi qu'une petite partie du temps ; les placements des joueuses, eux, le sont presque tout le
match. Tout ce qui suit se déduit des seules positions (trajectoires du match, équipe A attaquant vers x = L) :

- phases de jeu : le côté du bassin où se trouvent les joueuses des deux équipes dit qui attaque ;
  temps en attaque placée = « possession estimée par le placement » (ce n'est pas la possession du ballon) ;
- transitions et contre-attaques : changement de côté du jeu, rapide ou non ;
- forme de l'équipe : largeur, profondeur, compacité, en attaque et en défense ;
- occupation des zones : présence dans les 2 m et 5 m adverses (pointe, centre) ;
- supériorités numériques probables (exclusions) : une équipe a durablement une joueuse de plus dans la moitié
  où l'on joue ; ce sont des candidates à vérifier ;
- physique : distance, distance à haute intensité, sprints, par équipe et rapportés à la minute.
"""
from __future__ import annotations

import math
from collections import defaultdict

import numpy as np

MAX_STEP_MS = 3.2        # au-delà : saut de piste, pas une nage
HI_MS = 1.5              # haute intensité
SPRINT_MS = 2.0          # sprint, tenu au moins SPRINT_MIN_S
SPRINT_MIN_S = 1.0
SIDE_MARGIN_M = 2.0      # centre du jeu à plus de 2 m du milieu : une équipe attaque
MIN_PHASE_S = 3.0
COUNTER_MAX_S = 7.0      # passage d'un camp à l'autre en moins de 7 s ...
COUNTER_MIN_MS = 1.2     # ... à plus de 1,2 m/s de déplacement du centre du jeu
MAN_UP_MIN_S = 5.0


def _f(x, d=float("nan")):
    try:
        return float(x)
    except (TypeError, ValueError):
        return d


def _segments(times, labels, min_len):
    """Suites d'étiquettes identiques ; les morceaux plus courts que min_len prennent l'étiquette voisine."""
    segs = []
    for t, lab in zip(times, labels):
        if segs and segs[-1][2] == lab and t - segs[-1][1] <= 1.0:
            segs[-1][1] = t
        else:
            segs.append([t, t, lab])
    changed = True
    while changed and len(segs) > 1:
        changed = False
        for i, s in enumerate(segs):
            if s[1] - s[0] < min_len and s[2] is not None:
                nb = segs[i - 1] if i > 0 else segs[i + 1]
                s[2] = nb[2]
                changed = True
        merged = []
        for s in segs:
            if merged and merged[-1][2] == s[2] and s[0] - merged[-1][1] <= 1.0:
                merged[-1][1] = s[1]
            else:
                merged.append(list(s))
        segs = merged
    return [(a, b, lab) for a, b, lab in segs]


def _physical(rows):
    """Distance, haute intensité, sprints et temps de suivi, par équipe."""
    by_id = defaultdict(list)
    for r in rows:
        by_id[(r["equipe"], r["id"])].append((r["t"], r["x"], r["y"]))
    out = defaultdict(lambda: {"distance_m": 0.0, "haute_intensite_m": 0.0, "sprints": 0, "suivi_s": 0.0,
                               "vitesse_max_ms": 0.0})
    for (team, _), pts in by_id.items():
        pts.sort()
        t = np.array([p[0] for p in pts])
        xy = np.array([[p[1], p[2]] for p in pts])
        if len(t) < 3:
            continue
        # léger lissage (médiane glissante sur 3) : le bruit de position gonfle les distances
        xs = np.copy(xy)
        xs[1:-1] = np.median(np.stack([xy[:-2], xy[1:-1], xy[2:]]), axis=0)
        dt = np.diff(t)
        step = np.linalg.norm(np.diff(xs, axis=0), axis=1)
        ok = (dt > 0) & (dt <= 1.0)
        v = np.where(ok, step / np.maximum(dt, 1e-6), 0.0)
        ok &= v <= MAX_STEP_MS
        o = out[team]
        o["distance_m"] += float(step[ok].sum())
        o["haute_intensite_m"] += float(step[ok & (v >= HI_MS)].sum())
        o["suivi_s"] += float(dt[ok].sum())
        if ok.any():
            o["vitesse_max_ms"] = max(o["vitesse_max_ms"], float(np.percentile(v[ok], 99)))
        run = 0.0
        for k in range(len(v)):
            if ok[k] and v[k] >= SPRINT_MS:
                run += dt[k]
            else:
                if run >= SPRINT_MIN_S:
                    o["sprints"] += 1
                run = 0.0
        if run >= SPRINT_MIN_S:
            o["sprints"] += 1
    res = {}
    for team, o in out.items():
        mins = o["suivi_s"] / 60.0
        res[team] = {"distance_m": round(o["distance_m"]), "haute_intensite_m": round(o["haute_intensite_m"]),
                     "sprints": o["sprints"], "minutes_joueuse": round(mins, 1),
                     "distance_par_min_m": round(o["distance_m"] / mins, 1) if mins > 1 else None,
                     "sprints_par_10min": round(10 * o["sprints"] / mins, 1) if mins > 1 else None,
                     "vitesse_max_ms": round(o["vitesse_max_ms"], 2)}
    return res


RESTART_MIN_S = 3.0      # remise en jeu au centre : chaque équipe regroupée dans sa moitié au moins 3 s ...
RESTART_MAX_S = 40.0     # ... et moins de 40 s (au-delà : temps mort ou fin de période)
RESTART_FRAC = 0.7      # suivi imparfait : 70 % de chaque équipe dans sa moitié


def _restarts(times, frames, team_a, team_b, L, att_segs, part_starts, dt):
    """Buts probables sans le ballon : après un but, les deux équipes repartent chacune dans sa moitié et le jeu
    reprend au centre. Le but revient à l'équipe qui attaquait juste avant. Les débuts de période (sprint de
    mise en jeu) sont écartés."""
    flags = []
    for t in times:
        fa, fb = frames[t][team_a], frames[t][team_b]
        if len(fa) < 4 or len(fb) < 4:
            flags.append(None)
            continue
        a_home = np.mean([p[0] < L / 2 - 1.0 for p in fa])      # A défend le but de gauche
        b_home = np.mean([p[0] > L / 2 + 1.0 for p in fb])
        flags.append(bool(a_home >= RESTART_FRAC and b_home >= RESTART_FRAC))
    out = []
    i = 0
    n = len(times)
    while i < n:
        if not flags[i]:
            i += 1
            continue
        j = i
        while j + 1 < n and (flags[j + 1] or flags[j + 1] is None) and times[j + 1] - times[j] <= 1.5:
            j += 1
        dur = times[j] - times[i] + dt
        t0 = times[i]
        near_start = any(0 <= t0 - ps <= 25.0 for ps in part_starts)
        if RESTART_MIN_S <= dur <= RESTART_MAX_S and not near_start:
            prev = [seg for seg in att_segs if seg[1] <= t0 + 1.0 and t0 - seg[1] <= 25.0]
            if prev:
                scorer = prev[-1][2]
                out.append({"equipe": scorer, "t_s": round(t0, 1), "duree_s": round(dur, 1)})
        i = j + 1
    return out


def _swim_offs(times, frames, team_a, team_b, L, W, part_starts):
    """Sprint de mise en jeu à chaque début de période : première équipe à arriver au centre du bassin."""
    res = []
    for k, ps in enumerate(part_starts):
        win = [t for t in times if ps <= t <= ps + 15.0]
        winner = None
        for t in win:
            for tm in (team_a, team_b):
                if any(abs(p[0] - L / 2) <= 1.5 and abs(p[1] - W / 2) <= 3.0 for p in frames[t][tm]):
                    winner = tm
                    break
            if winner:
                res.append({"periode": k + 1, "equipe": winner, "t_s": round(t - ps, 1)})
                break
    return res


def _reentry(times, frames, team_a, team_b, L, W, lab_at, dt):
    """Exclusions probables : une défenseuse reste au moins 5 s dans le coin de réintégration (contre sa propre
    ligne de but, le long d'un bord) pendant que l'adversaire attaque."""
    out = []
    for tm, other in ((team_a, team_b), (team_b, team_a)):
        # coin de réintégration : SUR ou derrière sa propre ligne de but, contre un bord (une défenseuse qui
        # marque l'ailière reste devant la ligne : sur le match réel, le seuil à 2 m comptait la défense normale)
        own_x = (lambda x: x <= 0.5) if tm == team_a else (lambda x: x >= L - 0.5)
        run = None
        for t in times:
            pts = frames[t][tm]
            inside = lab_at.get(t) == other and any(own_x(p[0]) and (p[1] <= 2.0 or p[1] >= W - 2.0) for p in pts)
            if inside:
                if run and t - run[1] <= 1.5:
                    run[1] = t
                else:
                    if run and run[1] - run[0] >= 5.0:
                        out.append({"equipe_exclue": tm, "t_s": round(run[0], 1), "duree_s": round(run[1] - run[0], 1)})
                    run = [t, t]
        if run and run[1] - run[0] >= 5.0:
            out.append({"equipe_exclue": tm, "t_s": round(run[0], 1), "duree_s": round(run[1] - run[0], 1)})
    return sorted(out, key=lambda e: e["t_s"])


def analyze(traj, team_a: str, team_b: str, length=25.0, width=20.0, parts=None) -> dict:
    """traj : lignes {t_s, id, equipe, x_m, y_m} (équipe A attaque vers x = length).
    parts : [(étiquette, début_s, fin_s)] pour le détail par quart-temps."""
    L, W = float(length), float(width)
    rows = []
    for r in traj:
        x, y, t = _f(r.get("x_m")), _f(r.get("y_m")), _f(r.get("t_s"))
        if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(t)):
            continue
        if not (-1.0 <= x <= L + 1.0 and -1.0 <= y <= W + 1.0):
            continue
        team = r.get("equipe")
        if team not in (team_a, team_b):
            continue
        rows.append({"t": round(t, 2), "id": r.get("id"), "equipe": team, "x": x, "y": y})
    if not rows:
        return {"mesure": False, "raison": "aucune trajectoire"}
    frames = defaultdict(lambda: {team_a: [], team_b: []})
    for r in rows:
        frames[r["t"]][r["equipe"]].append((r["x"], r["y"]))
    times = sorted(frames)
    dt_med = float(np.median(np.diff(times))) if len(times) > 1 else 0.2
    dt_med = min(max(dt_med, 0.04), 1.0)

    # --- phases : centre du jeu (toutes les joueuses) par rapport au milieu
    centre, labels = [], []
    for t in times:
        fa, fb = frames[t][team_a], frames[t][team_b]
        allx = [p[0] for p in fa + fb]
        if len(fa) < 3 or len(fb) < 3:
            centre.append(float("nan"))
            labels.append(None)
            continue
        mx = float(np.mean(allx))
        centre.append(mx)
        if mx > L / 2 + SIDE_MARGIN_M:
            labels.append(team_a)            # jeu dans la moitié de B : A attaque
        elif mx < L / 2 - SIDE_MARGIN_M:
            labels.append(team_b)
        else:
            labels.append("transition")
    segs = _segments(times, labels, MIN_PHASE_S)
    attack_s = {team_a: 0.0, team_b: 0.0}
    phases = []
    for a, b, lab in segs:
        dur = b - a + dt_med
        if lab in attack_s:
            attack_s[lab] += dur
        phases.append({"debut_s": round(a, 1), "fin_s": round(b + dt_med, 1),
                       "phase": "attaque " + lab if lab in attack_s else ("transition" if lab else "non mesuré")})
    tot_att = sum(attack_s.values())

    # --- transitions et contre-attaques : passage d'une attaque de X à une attaque de Y
    att_segs = [(a, b, lab) for a, b, lab in segs if lab in attack_s]
    transitions = {team_a: 0, team_b: 0}
    counters = {team_a: [], team_b: []}
    tarr = np.array(times)
    carr = np.array(centre)
    for (a1, b1, l1), (a2, b2, l2) in zip(att_segs[:-1], att_segs[1:]):
        if l1 == l2 or a2 - b1 > 20:
            continue
        transitions[l2] += 1
        gap = a2 - b1
        sel = (tarr >= b1) & (tarr <= a2) & np.isfinite(carr)
        if sel.sum() >= 2:
            span = abs(carr[sel][-1] - carr[sel][0])
            speed = span / max(gap, dt_med)
        else:
            speed = (2 * SIDE_MARGIN_M) / max(gap, dt_med)
        if gap <= COUNTER_MAX_S and speed >= COUNTER_MIN_MS:
            counters[l2].append({"t_s": round(b1, 1), "duree_s": round(gap, 1), "vitesse_ms": round(speed, 2)})

    # --- forme et zones, par équipe et par phase
    shape = {tm: {"attaque": defaultdict(list), "defense": defaultdict(list)} for tm in (team_a, team_b)}
    zone2 = {team_a: 0.0, team_b: 0.0}
    zone5 = {team_a: 0.0, team_b: 0.0}
    att_frames = {team_a: 0, team_b: 0}
    man_up_raw = []
    lab_at = dict(zip(times, labels))
    for t in times:
        lab = lab_at[t]
        for tm in (team_a, team_b):
            pts = frames[t][tm]
            if len(pts) < 4:
                continue
            arr = np.array(pts)
            c = arr.mean(0)
            role = "attaque" if lab == tm else ("defense" if lab in attack_s else None)
            if role is None:
                continue
            d = shape[tm][role]
            d["largeur"].append(float(np.ptp(arr[:, 1])))
            d["profondeur"].append(float(np.ptp(arr[:, 0])))
            d["compacite"].append(float(np.mean(np.linalg.norm(arr - c, axis=1))))
            d["x_moyen"].append(float(c[0] if tm == team_a else L - c[0]))   # distance au but défendu
            if role == "attaque":
                att_frames[tm] += 1
                gx = (L - arr[:, 0]) if tm == team_a else arr[:, 0]          # distance au but adverse
                if (gx <= 2.0).any():
                    zone2[tm] += 1
                if (gx <= 5.0).any():
                    zone5[tm] += 1
        if lab in attack_s:
            other = team_b if lab == team_a else team_a
            half = (lambda x: x > L / 2) if lab == team_a else (lambda x: x < L / 2)
            na = sum(1 for p in frames[t][lab] if half(p[0]))
            # la joueuse exclue attend dans son coin de réintégration : elle ne défend pas
            corner = (lambda p: p[0] <= 0.5) if other == team_a else (lambda p: p[0] >= L - 0.5)
            nd = sum(1 for p in frames[t][other] if half(p[0]) and not (corner(p) and (p[1] <= 2.0 or p[1] >= W - 2.0)))
            man_up_raw.append((t, lab, na - nd, na, nd))
    # supériorités : écart ≥ 1 tenu au moins MAN_UP_MIN_S (médiane glissante pour ignorer les pertes de suivi)
    man_up = []
    if man_up_raw:
        cur = None
        for t, lab, diff, na, nd in man_up_raw:
            plus = diff >= 1 and na >= 5
            if plus and cur and cur["equipe"] == lab and t - cur["fin_s"] <= 1.5:
                cur["fin_s"] = t
                cur["ecarts"].append(diff)
            else:
                if cur and cur["fin_s"] - cur["debut_s"] >= MAN_UP_MIN_S:
                    man_up.append(cur)
                cur = {"equipe": lab, "debut_s": t, "fin_s": t, "ecarts": [diff]} if plus else None
        if cur and cur["fin_s"] - cur["debut_s"] >= MAN_UP_MIN_S:
            man_up.append(cur)
    man_up = [{"equipe": m["equipe"], "debut_s": round(m["debut_s"], 1), "duree_s": round(m["fin_s"] - m["debut_s"], 1)}
              for m in man_up if np.median(m["ecarts"]) >= 1 and m["fin_s"] - m["debut_s"] <= 25]

    def med(v):
        return round(float(np.median(v)), 1) if v else None

    phys = _physical(rows)
    teams = {}
    for tm in (team_a, team_b):
        teams[tm] = {
            "attaque_s": round(attack_s[tm], 1),
            "attaque_pct": round(100 * attack_s[tm] / tot_att, 1) if tot_att > 60 else None,
            "transitions_gagnees": transitions[tm],
            "contre_attaques": len(counters[tm]),
            "contre_attaques_detail": counters[tm][:40],
            "superiorites_candidates": sum(1 for m in man_up if m["equipe"] == tm),
            "zone_2m_pct_attaque": round(100 * zone2[tm] / att_frames[tm], 1) if att_frames[tm] * dt_med > 30 else None,
            "zone_5m_pct_attaque": round(100 * zone5[tm] / att_frames[tm], 1) if att_frames[tm] * dt_med > 30 else None,
            "forme": {role: {k: med(v) for k, v in d.items()} for role, d in shape[tm].items()},
            "physique": phys.get(tm, {}),
        }
    per_part = []
    for lab, a, b in parts or []:
        sub = [r for r in traj if a <= _f(r.get("t_s")) < b]
        if not sub:
            continue
        sa = analyze(sub, team_a, team_b, L, W) if len(parts) > 1 else None
        if sa and sa.get("mesure"):
            per_part.append({"partie": lab, **{tm: {k: sa["equipes"][tm][k] for k in (
                "attaque_pct", "contre_attaques", "superiorites_candidates")} | {
                "distance_par_min_m": sa["equipes"][tm]["physique"].get("distance_par_min_m"),
                "sprints": sa["equipes"][tm]["physique"].get("sprints")} for tm in (team_a, team_b)}})
    part_starts = [a for _, a, _ in (parts or [])] or [times[0]]
    goals = _restarts(times, frames, team_a, team_b, L, att_segs, part_starts, dt_med)
    swims = _swim_offs(times, frames, team_a, team_b, L, W, part_starts)
    excl = _reentry(times, frames, team_a, team_b, L, W, lab_at, dt_med)
    # exclusion « probable » quand la sortie vers le coin coïncide avec une supériorité de l'adversaire
    for e in excl:
        e["confirmee_par_superiorite"] = any(m["equipe"] != e["equipe_exclue"] and abs(m["debut_s"] - e["t_s"]) <= 12
                                             for m in man_up)
    for tm in (team_a, team_b):
        teams[tm]["buts_probables"] = sum(1 for g in goals if g["equipe"] == tm)
        teams[tm]["sprints_mise_en_jeu_gagnes"] = sum(1 for w in swims if w["equipe"] == tm)
        teams[tm]["exclusions_probables_subies"] = sum(1 for e in excl if e["equipe_exclue"] == tm
                                                       and e["confirmee_par_superiorite"])
    by_part = []
    for lab, a, b in parts or []:
        by_part.append({"partie": lab, **{tm: sum(1 for g in goals if g["equipe"] == tm and a <= g["t_s"] < b)
                                          for tm in (team_a, team_b)}})
    return {"mesure": True, "equipes": teams, "phases": phases, "superiorites": man_up,
            "buts_probables": goals, "buts_par_partie": by_part, "sprints_mise_en_jeu": swims,
            "exclusions_probables": excl,
            "duree_mesuree_s": round(sum(1 for lab in labels if lab is not None) * dt_med, 1),
            "par_partie": per_part}
