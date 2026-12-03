"""Carnet de statistiques par joueuse : extraction d'une analyse, agrégation sur plusieurs matchs.

Fonctions pures (sans base de données) :
- `load_outputs(out_dir)` lit les fichiers produits par le pipeline Tracking 3D ;
- `player_record(...)` construit la fiche d'UNE joueuse pour UNE analyse (mesures, actions,
  carte de chaleur, trajectoire, tirs), orientée pour que l'équipe attaque toujours vers +X ;
- `aggregate(records)` regroupe les analyses par match (plusieurs quarts-temps = un match,
  segments qui se recouvrent = un seul comptage), puis calcule moyennes et totaux par match.
"""
from __future__ import annotations

import csv
import math
from collections import Counter, defaultdict
from pathlib import Path

ADDITIVE = ("presence_s", "distance_m", "possession_s", "sprints", "passes", "passes_recues", "pertes",
            "tirs", "tirs_cadres", "buts")
GEMINI_PER_PLAYER = ("goal", "shot_on_target", "shot_off_target", "shot_blocked", "assist", "key_pass",
                     "pass_complete", "bad_pass", "turnover", "interception", "recovery", "block", "duel_won",
                     "duel_lost", "foul", "exclusion_earned", "exclusion_committed", "penalty_earned",
                     "penalty_committed", "save")


def _f(x):
    try:
        v = float(x)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def _read_csv(path: Path, delim):
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh, delimiter=delim))


def load_outputs(out_dir) -> dict:
    out = Path(out_dir)
    players = {int(r["id"]): r for r in _read_csv(out / "joueuses.csv", ";") if r.get("id")}
    traj = defaultdict(list)
    for r in _read_csv(out / "trajectoires.csv", ","):
        x, y, t = _f(r.get("x_m")), _f(r.get("y_m")), _f(r.get("t_s"))
        if x is not None and y is not None and t is not None:
            traj[int(r["id"])].append((t, x, y))
    events = _read_csv(out / "evenements.csv", ";")
    return {"players": players, "traj": dict(traj), "events": events}


def _orient(x, y, attack_right, L, W):
    """Repère « attaque vers la droite » : rotation de 180° si l'équipe attaque vers X = 0."""
    if attack_right:
        return x, y
    return L - x, W - y


def player_record(pid: int, outputs: dict, *, label: str, team_code: str, cap: int | None, attack_right: bool,
                  pool=(25.0, 20.0), fusion_events=None, fps_path: float = 1.0) -> dict:
    """Fiche d'une joueuse pour une analyse. `fusion_events` : actions fusionnées (aucun doublon)."""
    L, W = pool
    row = outputs["players"].get(pid, {})
    pts = sorted(outputs["traj"].get(pid, []))
    # carte de chaleur 1 m × 1 m, en secondes de présence (orientée attaque vers +X)
    nx, ny = int(math.ceil(L)), int(math.ceil(W))
    heat = [[0.0] * nx for _ in range(ny)]
    dt = 0.0
    if len(pts) > 1:
        gaps = [b[0] - a[0] for a, b in zip(pts, pts[1:]) if 0 < b[0] - a[0] < 1]
        dt = sorted(gaps)[len(gaps) // 2] if gaps else 0.04
    path, last_t = [], -1e9
    for t, x, y in pts:
        ox, oy = _orient(x, y, attack_right, L, W)
        i = min(ny - 1, max(0, int(oy)))
        j = min(nx - 1, max(0, int(ox)))
        heat[i][j] += dt
        if t - last_t >= 1.0 / fps_path:
            path.append([round(t, 1), round(ox, 2), round(oy, 2)])
            last_t = t
    heat = [[round(v, 2) for v in r] for r in heat]

    # actions : vols mesurés (tracking) + actions fusionnées / Gemini attribuées au bonnet
    passes = received = losses = shots = on_target = goals = 0
    shots_list = []
    gem = Counter()
    for e in fusion_events or []:
        if not e.get("compte", True):
            continue
        # une action n'est attribuée qu'une fois : à la joueuse suivie qui l'a faite (tracking),
        # sinon, pour une action vue par Gemini seul, au bonnet lu par Gemini
        mine = e.get("acteur") == label or (
            not e.get("acteur") and cap is not None and e.get("team") == team_code and e.get("bonnet_gemini") == cap)
        if e.get("receveur") == label and e.get("famille") == "pass":
            received += 1
        if not mine:
            continue
        fam = e.get("famille")
        if fam == "pass":
            passes += 1
        elif fam == "loss":
            losses += 1
        elif fam == "shot":
            shots += 1
            on_target += bool(e.get("cadre") or e.get("but"))
            goals += bool(e.get("but"))
        if e.get("source") in ("gemini", "both") and e.get("gemini_type"):
            gem[e["gemini_type"]] += 1
    # positions des tirs mesurés par le tracking (repère orienté)
    for e in outputs.get("events", []):
        if e.get("type") != "tir" or e.get("de") != label:
            continue
        x, y = _f(e.get("x_m")), _f(e.get("y_m"))
        if x is None or y is None:
            continue
        ox, oy = _orient(x, y, attack_right, L, W)
        gy, gz = _f(e.get("but_y_m")), _f(e.get("but_z_m"))
        if gy is not None and not attack_right:
            gy = W - gy
        t = _f(e.get("t_debut_s"))
        fused = next((f for f in fusion_events or [] if f.get("famille") == "shot" and f.get("acteur") == label
                      and t is not None and f.get("t_fichier") is not None and abs(f["t_fichier"] - t) < 0.6), None)
        outcome = "but" if fused and fused.get("but") else ("cadré" if str(e.get("cadre")) in ("True", "true", "1") else "non cadré")
        shots_list.append({"t": t, "x": round(ox, 2), "y": round(oy, 2),
                           "but_y": round(gy - W / 2, 2) if gy is not None else None,   # 0 = centre du but
                           "but_z": round(gz, 2) if gz is not None else None,
                           "issue": outcome, "vitesse_kmh": _f(e.get("vitesse_kmh")),
                           "distance_but_m": round(math.hypot(L - ox, W / 2 - oy), 1)})
    presence = _f(row.get("temps_presence_s")) or 0.0
    return {
        "label": label, "cap": cap, "team_code": team_code,
        "presence_s": presence, "distance_m": _f(row.get("distance_m")) or 0.0,
        "vitesse_max_ms": _f(row.get("vitesse_max_ms")), "vitesse_moy_ms": _f(row.get("vitesse_moy_ms")),
        "sprints": int(_f(row.get("nb_sprints_>2ms")) or 0), "possession_s": _f(row.get("temps_possession_s")) or 0.0,
        "pct_moitie_offensive": _f(row.get("pct_moitie_offensive")),
        "passes": passes, "passes_recues": received, "pertes": losses, "tirs": shots, "tirs_cadres": on_target,
        "buts": goals, "gemini": dict(gem), "heatmap": heat, "path": path, "shots": shots_list,
        "zones": {k[4:]: _f(v) for k, v in row.items() if k.startswith("pct_") and k != "pct_moitie_offensive"},
    }


def _overlap(a, b):
    lo, hi = max(a[0], b[0]), min(a[1], b[1])
    return max(0.0, hi - lo) / max(1e-6, min(a[1] - a[0], b[1] - b[0]))


def aggregate(records: list[dict]) -> dict:
    """records : dicts avec match_key, match_label, match_date, video_fp, seg_start, seg_end, created (tri),
    et les champs de `player_record`. Renvoie moyennes, totaux, détail par match et cartographies."""
    by_match = defaultdict(list)
    for r in sorted(records, key=lambda r: r.get("created") or 0, reverse=True):
        kept = by_match[r["match_key"]]
        dup = any(k.get("video_fp") and k.get("video_fp") == r.get("video_fp")
                  and _overlap((k["seg_start"], k["seg_end"]), (r["seg_start"], r["seg_end"])) > 0.5 for k in kept)
        if not dup:
            kept.append(r)
    matches = []
    heat_total, shots_all, last_path = None, [], []
    for key, recs in by_match.items():
        m = {k: sum(r.get(k) or 0 for r in recs) for k in ADDITIVE}
        m["vitesse_max_ms"] = max((r["vitesse_max_ms"] for r in recs if r.get("vitesse_max_ms") is not None), default=None)
        pres = sum(r.get("presence_s") or 0 for r in recs) or 1
        vm = [(r["vitesse_moy_ms"], r.get("presence_s") or 0) for r in recs if r.get("vitesse_moy_ms") is not None]
        m["vitesse_moy_ms"] = round(sum(v * w for v, w in vm) / max(1e-6, sum(w for _, w in vm)), 2) if vm else None
        po = [(r["pct_moitie_offensive"], r.get("presence_s") or 0) for r in recs if r.get("pct_moitie_offensive") is not None]
        m["pct_moitie_offensive"] = round(sum(v * w for v, w in po) / max(1e-6, sum(w for _, w in po)), 1) if po else None
        m["distance_par_min"] = round(m["distance_m"] / pres * 60, 1) if m["presence_s"] else None
        gem = Counter()
        for r in recs:
            gem.update(r.get("gemini") or {})
        m["gemini"] = dict(gem)
        m["match_key"] = key
        m["match_label"] = recs[0].get("match_label", key)
        m["match_date"] = recs[0].get("match_date", "")
        m["competition"] = recs[0].get("competition", "")
        m["season"] = recs[0].get("season", "")
        m["team_name"] = recs[0].get("team_name", "")
        m["opponent"] = recs[0].get("opponent", "")
        m["official_goals"] = next((r.get("official_goals") for r in recs if r.get("official_goals") is not None), None)
        m["official_exclusions"] = next((r.get("official_exclusions") for r in recs if r.get("official_exclusions") is not None), None)
        m["analyses"] = len(recs)
        m["segments"] = [[r["seg_start"], r["seg_end"]] for r in recs]
        m["presence_s"] = round(m["presence_s"], 1)
        m["distance_m"] = round(m["distance_m"], 1)
        m["possession_s"] = round(m["possession_s"], 1)
        matches.append(m)
        for r in recs:
            h = r.get("heatmap")
            if h:
                if heat_total is None:
                    heat_total = [[0.0] * len(h[0]) for _ in h]
                for i, row in enumerate(h):
                    for j, v in enumerate(row):
                        heat_total[i][j] += v
            for s in r.get("shots") or []:
                shots_all.append({**s, "match_key": key})
        longest = max(recs, key=lambda r: len(r.get("path") or []))
        if not last_path and longest.get("path"):
            last_path = longest["path"]
    matches.sort(key=lambda m: m.get("match_date") or "", reverse=True)
    n = len(matches)
    avg = {}
    if n:
        for k in ADDITIVE + ("official_goals", "official_exclusions"):
            vals = [m[k] for m in matches if m.get(k) is not None]
            avg[k] = round(sum(vals) / len(vals), 2) if vals else None
        vmax = [m["vitesse_max_ms"] for m in matches if m.get("vitesse_max_ms") is not None]
        avg["vitesse_max_ms"] = round(sum(vmax) / len(vmax), 2) if vmax else None
        avg["vitesse_max_record_ms"] = max(vmax) if vmax else None
        tot_pres = sum(m["presence_s"] for m in matches)
        avg["distance_par_min"] = round(sum(m["distance_m"] for m in matches) / tot_pres * 60, 1) if tot_pres else None
        tirs = sum(m["tirs"] for m in matches)
        avg["reussite_tir_pct"] = round(100 * sum(m["buts"] for m in matches) / tirs, 1) if tirs else None
    totals = {k: round(sum(m.get(k) or 0 for m in matches), 1) for k in ADDITIVE}
    gem_tot = Counter()
    for m in matches:
        gem_tot.update(m["gemini"])
    return {"matches": matches, "n_matches": n, "average": avg, "totals": totals, "gemini_totals": dict(gem_tot),
            "heatmap": heat_total, "shots": shots_all, "path": last_path}


def cap_record(cap: int, team_code: str, fusion_events=None) -> dict:
    """Fiche d'un bonnet vu seulement par Gemini (lien YouTube, ou numéro jamais porté par une piste
    suivie) : actions comptées, sans mesures physiques."""
    passes = losses = shots = on_target = goals = 0
    gem = Counter()
    for e in fusion_events or []:
        if not e.get("compte", True) or e.get("source") != "gemini" or e.get("acteur"):
            continue
        if e.get("team") != team_code or e.get("bonnet_gemini") != cap:
            continue
        fam = e.get("famille")
        passes += fam == "pass"
        losses += fam == "loss"
        if fam == "shot":
            shots += 1
            on_target += bool(e.get("cadre") or e.get("but") or e.get("gemini_type") == "shot_on_target")
            goals += bool(e.get("but"))
        if e.get("gemini_type"):
            gem[e["gemini_type"]] += 1
    return {"label": "", "cap": cap, "team_code": team_code, "presence_s": 0.0, "distance_m": 0.0,
            "vitesse_max_ms": None, "vitesse_moy_ms": None, "sprints": 0, "possession_s": 0.0,
            "pct_moitie_offensive": None, "passes": passes, "passes_recues": 0, "pertes": losses, "tirs": shots,
            "tirs_cadres": on_target, "buts": goals, "gemini": dict(gem), "heatmap": None, "path": [],
            "shots": [], "zones": {}, "mesures_physiques": False}
