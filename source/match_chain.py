"""Match entier « à la chaîne » : les fichiers d'un match (les 4 quart-temps) mis bout à bout en UN jeu de
résultats, sur lequel tournent l'analyse tactique et les cartographies du match.

Pourquoi : analysés séparément, chaque quart-temps a ses propres identifiants, son propre sens de jeu (les
équipes changent de côté à la mi-temps) et sa propre analyse tactique. Ici :

- **temps** : chronologie unique en temps de jeu filmé (offset = durée cumulée des fichiers précédents) ;
- **identité** : une joueuse dont le numéro de bonnet est lu garde le même identifiant sur tout le match
  (équipe + numéro) ; une piste sans numéro reste propre à son fichier (« Q2·P?3 ») ;
- **sens de jeu** : chaque fichier est remis dans le même sens (l'équipe A défend toujours le but de
  gauche) d'après la position médiane des gardiennes, sinon de chaque équipe ; positions, ballon et
  événements sont retournés en conséquence ;
- **sorties** : resume.json, joueuses.csv, trajectoires.csv, ballon.csv, evenements.csv au même format que
  le Tracking 3D, puis tactique.json / tactique.html (tracking3d/tactics.py) et cartographies (PNG).
"""
from __future__ import annotations

import csv
import json
import math
from pathlib import Path

import numpy as np


def _read(path: Path, delim=","):
    try:
        with open(path, encoding="utf-8-sig", newline="") as fh:
            return list(csv.DictReader(fh, delimiter=delim))
    except OSError:
        return []


def _f(x, d=math.nan):
    try:
        return float(x)
    except (TypeError, ValueError):
        return d


def _defends_left(traj_rows, players, team, length):
    """True si `team` défend le but de gauche dans ce fichier : médiane x de ses gardiennes, sinon de toute
    l'équipe (une équipe passe plus de temps dans sa moitié défensive qu'adverse en moyenne : indice faible)."""
    gk = [_f(r["x_m"]) for r in traj_rows if r["equipe"] == team and r["joueuse"].startswith("G")]
    allx = [_f(r["x_m"]) for r in traj_rows if r["equipe"] == team]
    xs = [x for x in (gk if len(gk) > 50 else allx) if math.isfinite(x)]
    if not xs:
        return None
    return float(np.median(xs)) < length / 2


def build(quarters: list[dict], out_dir: Path, team_a: str, team_b: str, length=25.0, width=20.0,
          log=lambda *a: None) -> dict:
    """quarters : [{"label", "dir" (dossier resultats), "duration_s"}] dans l'ordre du match, seulement les
    fichiers terminés. Écrit les résultats fusionnés dans out_dir et retourne le résumé du match."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    ids: dict[tuple, int] = {}
    meta: dict[int, dict] = {}
    traj_out, ball_out, ev_out = [], [], []
    offset = 0.0
    filmed = 0.0
    flips = {}
    parts = []                                    # (étiquette, début, fin) en temps de match
    # R35 : chaque fichier est analysé dans le repère du terrain (lignes de but retrouvées par les plots) ;
    # longueur commune = médiane des fichiers, chaque fichier y est ramené.
    lq = {}
    for q in quarters:
        try:
            sm = json.loads((Path(q["dir"]) / "resume.json").read_text(encoding="utf-8"))
            if sm.get("terrain_m"):
                lq[q["label"]] = float(sm["terrain_m"][0])
        except (OSError, ValueError, TypeError, IndexError):
            pass
    if lq:
        length = float(np.median(list(lq.values())))
    for q in quarters:
        d = Path(q["dir"])
        summ = json.loads((d / "resume.json").read_text(encoding="utf-8")) if (d / "resume.json").exists() else {}
        if q.get("start_s") is not None:  # P1-601 : début dans le match (parties manquantes avant comptées)
            offset = max(0.0, _f(q.get("start_s"), offset))
        kx = length / lq.get(q["label"], length)
        t0 = _f(summ.get("debut_s"), 0.0)
        players = {int(r["id"]): r for r in _read(d / "joueuses.csv", ";") if r.get("id")}
        traj = _read(d / "trajectoires.csv")
        left = _defends_left(traj, players, team_a, length)
        flip = left is False                       # l'équipe A défend à droite dans ce fichier : on retourne
        flips[q["label"]] = flip

        def tr(x, y, kx=kx, flip=flip):
            x = x * kx
            return (length - x, width - y) if flip else (x, y)

        def gid(pid):
            r = players.get(pid)
            team = r["equipe"] if r else ""
            num = (r.get("numero") or "").strip() if r else ""
            label = r["joueuse"] if r else str(pid)
            key = (team, int(float(num))) if num else (q["label"], pid)
            if key not in ids:
                ids[key] = len(ids) + 1
                meta[ids[key]] = {"id": ids[key], "joueuse": label if num else f"{q['label']}·{label}",
                                  "equipe": team, "numero": int(float(num)) if num else None,
                                  "temps_presence_s": 0.0, "distance_m": 0.0, "vitesse_max_ms": 0.0,
                                  "nb_sprints_>2ms": 0, "temps_possession_s": 0.0, "quarts": []}
            return ids[key]

        for pid, r in players.items():
            g = gid(pid)
            m = meta[g]
            m["temps_presence_s"] += _f(r.get("temps_presence_s"), 0.0)
            m["distance_m"] += _f(r.get("distance_m"), 0.0)
            m["vitesse_max_ms"] = max(m["vitesse_max_ms"], _f(r.get("vitesse_max_ms"), 0.0))
            m["nb_sprints_>2ms"] += int(_f(r.get("nb_sprints_>2ms"), 0.0))
            m["temps_possession_s"] += _f(r.get("temps_possession_s"), 0.0)
            if q["label"] not in m["quarts"]:
                m["quarts"].append(q["label"])
        label_to_gid = {players[p]["joueuse"]: gid(p) for p in players}
        for r in traj:
            x, y = tr(_f(r["x_m"]), _f(r["y_m"]))
            g = gid(int(r["id"]))
            traj_out.append({"frame": "", "t_s": round(offset + _f(r["t_s"]) - t0, 3), "id": g,
                             "joueuse": meta[g]["joueuse"], "equipe": meta[g]["equipe"],
                             "x_m": round(x, 3), "y_m": round(y, 3), "z_m": r.get("z_m", "")})
        for r in _read(d / "ballon.csv"):
            x, y = _f(r.get("x_m")), _f(r.get("y_m"))
            if math.isfinite(x) and math.isfinite(y):
                x, y = tr(x, y)
            h = r.get("porteuse") or ""
            ball_out.append({"frame": "", "t_s": round(offset + _f(r["t_s"]) - t0, 3), "u_px": "", "v_px": "",
                             "x_m": "" if not math.isfinite(x) else round(x, 3),
                             "y_m": "" if not math.isfinite(y) else round(y, 3), "z_m": r.get("z_m", ""),
                             "etat": r.get("etat", ""), "porteuse": meta[label_to_gid[h]]["joueuse"] if h in label_to_gid else h})
        for e in _read(d / "evenements.csv", ";"):
            e = dict(e)
            e["t_debut_s"] = round(offset + _f(e.get("t_debut_s"), 0.0) - t0, 2)
            e["partie"] = q["label"]
            for k in ("de", "vers"):
                if e.get(k) in label_to_gid:
                    e[k] = meta[label_to_gid[e[k]]]["joueuse"]
            ev_out.append(e)
        part_s = _f(q.get("duration_s"), 0.0) or _f(summ.get("duree_s"), 0.0)
        parts.append((q["label"], offset, offset + part_s))
        offset += part_s
        filmed += part_s
    rows = sorted(meta.values(), key=lambda m: (m["equipe"], m["numero"] if m["numero"] is not None else 999, m["id"]))
    for m in rows:
        m["temps_presence_s"] = round(m["temps_presence_s"], 1)
        m["distance_m"] = round(m["distance_m"], 1)
        m["quarts"] = " ".join(m["quarts"])
    _write(out / "joueuses.csv", rows, ";")
    _write(out / "trajectoires.csv", traj_out, ",")
    _write(out / "ballon.csv", ball_out, ",")
    _write(out / "evenements.csv", ev_out, ";")
    goals = estimate_goals(ev_out, ball_out, length, width)
    score = {}
    for g in goals:
        score.setdefault(g["partie"], {}).setdefault(g["equipe"], 0)
        score[g["partie"]][g["equipe"]] += 1
    summary_goals = {"buts_estimes": goals, "score_estime_par_partie": score,
                     "score_estime": {t: sum(1 for g in goals if g["equipe"] == t) for t in (team_a, team_b)}}
    summary = {"duree_s": round(filmed, 1), "fin_s": round(offset, 1), "debut_s": 0.0, "parties": [q["label"] for q in quarters],
               **summary_goals,
               "sens_retourne": flips, "joueuses": rows,
               "nb_passes": sum(e.get("type") == "passe" for e in ev_out),
               "nb_tirs": sum(e.get("type") == "tir" for e in ev_out),
               "nb_pertes": sum(e.get("type") == "perte/interception" for e in ev_out)}
    try:
        # R37 : dynamique d'équipe sans le ballon (phases, contre-attaques, supériorités, forme, physique)
        from team_dynamics import analyze
        dyn = analyze(traj_out, team_a, team_b, length, width, parts=parts)
        (out / "dynamique.json").write_text(json.dumps(dyn, ensure_ascii=False), encoding="utf-8")
        summary["dynamique"] = bool(dyn.get("mesure"))
    except Exception as e:  # noqa: BLE001
        log(f"dynamique d'équipe impossible : {e}")
    summary["terrain_m"] = [round(length, 2), width]
    (out / "resume.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    _maps(out, traj_out, rows, team_a, team_b, length, width)
    try:
        from tracking3d.tactics import run_on_results
        res = run_on_results(out, length, width, log=log)
        summary["tactique"] = "erreur" not in res
    except Exception as e:  # noqa: BLE001 - la tactique ne doit pas bloquer le rapport
        log(f"analyse tactique du match impossible : {e}")
        summary["tactique"] = False
    return summary


def estimate_goals(events, ball, length=25.0, width=20.0, min_gap_s=8.0, max_gap_s=75.0):
    """Buts probables, déduits de la vidéo (pas de lecture du tableau d'affichage) : un tir cadré, puis un
    arrêt de jeu (aucune passe ni tir pendant au moins `min_gap_s`), puis une remise en jeu au centre du
    bassin par l'équipe adverse — c'est ainsi que le jeu reprend après un but. Un arrêt de la gardienne
    est suivi d'une relance de son camp, pas d'une reprise au centre : il n'est pas compté."""
    bt = np.array([_f(r["t_s"]) for r in ball]) if ball else np.zeros(0)
    bx = np.array([_f(r["x_m"]) for r in ball]) if ball else np.zeros(0)
    by = np.array([_f(r["y_m"]) for r in ball]) if ball else np.zeros(0)
    evs = sorted((e for e in events if e.get("type") in ("passe", "tir", "perte/interception")),
                 key=lambda e: _f(e.get("t_debut_s"), 0.0))
    goals = []
    for i, e in enumerate(evs):
        if e.get("type") != "tir" or str(e.get("cadre")).lower() not in ("true", "1", "oui"):
            continue
        t_end = _f(e.get("t_debut_s"), 0.0) + _f(e.get("duree_s"), 0.0)
        nxt = next((n for n in evs[i + 1:] if _f(n.get("t_debut_s"), 0.0) > t_end), None)
        if nxt is None or nxt.get("partie") != e.get("partie"):
            continue
        t_n = _f(nxt.get("t_debut_s"), 0.0)
        if not (min_gap_s <= t_n - t_end <= max_gap_s):
            continue
        if not nxt.get("equipe") or nxt.get("equipe") == e.get("equipe"):
            continue
        sel = (bt >= t_n - 1.5) & (bt <= t_n + 0.5) & np.isfinite(bx) & np.isfinite(by)
        if not sel.any():
            continue
        x, y = float(np.median(bx[sel])), float(np.median(by[sel]))
        if abs(x - length / 2) <= 3.0 and abs(y - width / 2) <= 5.0:
            goals.append({"partie": e.get("partie"), "equipe": e.get("equipe"), "t_s": round(t_end, 1),
                          "de": e.get("de", ""), "vitesse_kmh": e.get("vitesse_kmh", "")})
    return goals


def _write(path: Path, rows: list[dict], delim: str):
    keys = []
    for r in rows:
        for k in r:
            if k not in keys:
                keys.append(k)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=keys or ["vide"], delimiter=delim)
        w.writeheader()
        w.writerows(rows)


def _maps(out: Path, traj, rows, team_a, team_b, length, width):
    """Cartographies du match (équipe A défend à gauche) : une carte par équipe, puis une par joueuse
    identifiée par son numéro."""
    from types import SimpleNamespace
    from tracking3d.render import save_heatmaps
    cfg = SimpleNamespace(pool=SimpleNamespace(length=length, width=width))
    H = {}

    def add(key, x, y):
        g = H.setdefault(key, np.zeros((int(math.ceil(width)), int(math.ceil(length)))))
        g[int(np.clip(y, 0, g.shape[0] - 1)), int(np.clip(x, 0, g.shape[1] - 1))] += 1

    num = {m["id"]: m for m in rows if m["numero"] is not None}
    for r in traj:
        x, y = _f(r["x_m"]), _f(r["y_m"])
        if not (math.isfinite(x) and math.isfinite(y)):
            continue
        add(f"Équipe · {r['equipe']}", x, y)
        m = num.get(r["id"])
        if m:
            add(f"{m['equipe'][:14]} n°{m['numero']}", x, y)
    if H:
        teams = [k for k in H if k.startswith("Équipe")]
        save_heatmaps({k: H[k] for k in teams}, cfg, out / "cartes_equipes.png", cols=2)
        others = {k: H[k] for k in H if k not in teams}
        if others:
            save_heatmaps(others, cfg, out / "cartes_joueuses.png", cols=4)
