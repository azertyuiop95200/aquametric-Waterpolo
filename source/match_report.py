"""Rapport d'un match complet : regroupe les analyses Tracking 3D de chaque fichier (les 4 quart-temps).

Fonction pure (`consolidate`) : elle prend, pour chaque quart-temps, l'état de l'analyse, son résumé
(`resume.json`) et ses événements (`evenements.csv`), et renvoie un dictionnaire prêt pour la page.

Règles :
- un quart-temps en échec ou pas encore terminé n'entre dans aucun total, et le rapport le dit ;
- une joueuse n'est cumulée d'un quart-temps à l'autre que si son numéro de bonnet a été lu (même équipe et
  même numéro) ; les pistes sans numéro (« P?3 ») ne désignent pas la même personne d'un quart à l'autre, elles
  sont donc seulement comptées ;
- les passes, tirs et pertes viennent des événements, rattachés à l'équipe qui avait le ballon.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

EVENT_TYPES = {"passe": "passes", "tir": "tirs", "perte/interception": "pertes"}


def read_quarter(out_dir: Path) -> tuple[dict | None, list[dict]]:
    """Résumé et événements d'une analyse terminée (dossier « resultats »)."""
    resume, events = None, []
    try:
        resume = json.loads((out_dir / "resume.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, []
    try:
        with open(out_dir / "evenements.csv", encoding="utf-8-sig", newline="") as fh:
            events = list(csv.DictReader(fh, delimiter=";"))
    except OSError:
        events = []
    return resume, events


def _f(x, default=0.0):
    try:
        return float(x)
    except (TypeError, ValueError):
        return default


def consolidate(quarters: list[dict], team_names: dict) -> dict:
    """quarters : [{"label", "status", "progress", "message", "resume", "events"}] dans l'ordre du match.
    team_names : {"A": nom, "B": nom}."""
    names = [team_names.get("A", "Équipe A"), team_names.get("B", "Équipe B")]
    teams = {n: {"possession_s": 0.0, "passes": 0, "tirs": 0, "pertes": 0, "distance_m": 0.0,
                 "pistes": 0, "identifiees": 0} for n in names}
    letter = {"A": names[0], "B": names[1]}
    players: dict[tuple, dict] = {}
    rows, warnings = [], []
    done = 0
    analysed_s = 0.0
    timeline = []                       # actions du match sur une seule chronologie (temps de match filmé)
    offset = 0.0
    for q in quarters:
        r = q.get("resume")
        ok = q.get("status") == "done" and r is not None
        cal = (r or {}).get("calibration") or {}
        row = {"label": q["label"], "status": q.get("status"), "progress": q.get("progress", 0),
               "message": q.get("message", ""), "ok": ok, "duree_s": (r or {}).get("duree_s"),
               "ballon_pct": (r or {}).get("ballon_detecte_pct"), "calibration": cal.get("methode"),
               "erreur_m": cal.get("erreur_m_approx"),
               "fiable_pct": (cal.get("controle_eau") or {}).get("fiable_pct"),
               "non_mesurable_pct": (r or {}).get("images_non_mesurables_pct"), "passes": 0, "tirs": 0, "pertes": 0, "pistes": 0,
               "numeros": 0, "par_equipe": {n: {"passes": 0, "tirs": 0, "pertes": 0, "possession_s": 0.0} for n in names}}
        if not ok:
            rows.append(row)
            offset += _f(q.get("duration_s"))          # garde la chronologie du match juste après un échec
            if q.get("status") == "error":
                warnings.append(f"{q['label']} : analyse en échec, exclue des totaux ({q.get('message', '')}).")
            continue
        done += 1
        analysed_s += _f(r.get("duree_s"))
        for tn, v in (r.get("possession_equipes") or {}).items():
            if tn in teams:
                teams[tn]["possession_s"] += _f(v.get("temps_s"))
                row["par_equipe"][tn]["possession_s"] += _f(v.get("temps_s"))
        t0 = _f(r.get("debut_s"))
        for e in q.get("events") or []:
            key = EVENT_TYPES.get(e.get("type"))
            tn = letter.get(e.get("equipe"), e.get("equipe"))
            if key:
                row[key] += 1
                if tn in teams:
                    teams[tn][key] += 1
                    row["par_equipe"][tn][key] += 1
                tm = offset + max(0.0, _f(e.get("t_debut_s")) - t0)
                timeline.append({"t_match_s": round(tm, 1), "partie": q["label"], "type": e.get("type"),
                                 "equipe": tn, "de": e.get("de") or "", "vers": e.get("vers") or "",
                                 "vitesse_kmh": e.get("vitesse_kmh") or ""})
        for p in r.get("joueuses") or []:
            tn = p.get("equipe")
            row["pistes"] += 1
            if tn in teams:
                teams[tn]["pistes"] += 1
                teams[tn]["distance_m"] += _f(p.get("distance_m"))
            num = p.get("numero")
            if num in (None, ""):
                continue
            row["numeros"] += 1
            if tn in teams:
                teams[tn]["identifiees"] += 1
            key = (tn, int(num))
            agg = players.setdefault(key, {"equipe": tn, "numero": int(num), "quarts": [], "presence_s": 0.0,
                                           "distance_m": 0.0, "vitesse_max_ms": None, "sprints": 0,
                                           "possession_s": 0.0})
            if q["label"] not in agg["quarts"]:      # P3-51 : deux pistes du même numéro -> partie citée une fois
                agg["quarts"].append(q["label"])
            agg["presence_s"] += _f(p.get("temps_presence_s"))
            agg["distance_m"] += _f(p.get("distance_m"))
            vmax = _f(p.get("vitesse_max_ms"), None)   # None = non mesurée (P1-99), jamais 0,0 m/s
            if vmax is not None:
                agg["vitesse_max_ms"] = max(agg["vitesse_max_ms"] or 0.0, vmax)
            agg["sprints"] += int(_f(p.get("nb_sprints_>2ms")))
            agg["possession_s"] += _f(p.get("temps_possession_s"))
        if _f(r.get("ballon_detecte_pct"), 100) < 20:
            warnings.append(f"{q['label']} : ballon vu sur {r.get('ballon_detecte_pct')} % des images seulement ; "
                            "passes, tirs et possession sont incomplets.")
        if row["pistes"] and not row["numeros"]:
            lect = str(r.get("lecture_numeros") or "")
            why = f" ({lect} : installer Tesseract-OCR sur ce PC)" if lect.startswith("indisponible") else ""
            warnings.append(f"{q['label']} : aucun numéro de bonnet lu{why} ; les joueuses ne sont pas nommées.")
        nm = r.get("images_non_mesurables_pct") or 0
        if nm >= 10:
            warnings.append(f"{q['label']} : calibration jugée fausse sur {nm} % des images (contrôle par le plan "
                            "d'eau) ; ces instants sont exclus plutôt que de placer les joueuses hors du bassin.")
        rows.append(row)
        offset += _f(q.get("duration_s")) or _f(r.get("duree_s"))
    poss_tot = sum(t["possession_s"] for t in teams.values()) or 0.0
    for t in teams.values():
        t["possession_pct"] = round(100 * t["possession_s"] / poss_tot, 1) if poss_tot else None
        t["possession_s"] = round(t["possession_s"], 1)
        t["distance_m"] = round(t["distance_m"])
    plist = sorted(players.values(), key=lambda p: (names.index(p["equipe"]) if p["equipe"] in names else 9,
                                                   p["numero"]))
    for p in plist:
        p["presence_min"] = round(p["presence_s"] / 60, 1)
        p["distance_m"] = round(p["distance_m"])
        p["distance_par_min"] = round(p["distance_m"] / (p["presence_s"] / 60), 1) if p["presence_s"] > 30 else None
        p["vitesse_max_ms"] = round(p["vitesse_max_ms"], 2) if p["vitesse_max_ms"] is not None else None
        p["possession_s"] = round(p["possession_s"], 1)
    pending = [q["label"] for q in quarters if q.get("status") in ("queued", "running", "uploaded", "calibrated")]
    return {"teams": [dict(nom=n, **teams[n]) for n in names], "quarters": rows, "players": plist,
            "done": done, "total": len(quarters), "pending": pending, "analysed_min": round(analysed_s / 60, 1),
            "warnings": warnings, "complete": done == len(quarters),
            "timeline": sorted(timeline, key=lambda e: e["t_match_s"])}
