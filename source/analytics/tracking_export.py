"""Résumé du suivi vidéo calibré pour l'export (.zip) — pur Python + numpy, sans base de données.

Les pistes sont anonymes (aucune identité de joueuse) et toutes les mesures sont automatiques :
chaque fichier le dit. Une valeur absente est écrite vide (non mesurée), jamais zéro.
"""
import csv
import io
import json

from analytics import spatial

WARNING = ("Mesures automatiques issues du suivi vidéo calibré, À VÉRIFIER : pistes anonymes (aucune identité de "
           "joueuse), une même joueuse peut être découpée en plusieurs pistes, reflets/éclaboussures possibles.")


def _fmt(v, nd=2):
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:.{nd}f}"
    return str(v)


def tracks_csv(tracking: dict) -> str:
    """Une ligne par piste : équipe, durée suivie, distance, vitesses, sprints, points rejetés."""
    physics = spatial.track_physics(tracking.get("tracks") or {})
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["piste", "equipe", "duree_suivie_s", "distance_m", "vitesse_moy_m_s", "vitesse_max_m_s",
                "sprints_1s", "points_rejetes"])
    def key(item):
        tid = item[0]
        return (item[1]["team"], int(tid) if str(tid).isdecimal() else 10**9, str(tid))
    for tid, p in sorted(physics.items(), key=key):
        w.writerow([tid, p["team"], _fmt(p["duree_s"], 1), _fmt(p["distance_m"], 1), _fmt(p["vitesse_moy"]),
                    _fmt(p["vitesse_max"]), p["sprints"], p["rejets"]])
    return buf.getvalue()


def team_totals(tracking: dict) -> dict:
    """Totaux par équipe (somme des pistes) ; None pour une équipe sans piste exploitable."""
    physics = spatial.track_physics(tracking.get("tracks") or {})
    out = {}
    for team in ("A", "B"):
        rows = [p for p in physics.values() if p["team"] == team]
        out[team] = None if not rows else {
            "pistes": len(rows),
            "duree_suivie_s": sum(p["duree_s"] for p in rows),
            "distance_m": sum(p["distance_m"] for p in rows),
        }
    return out


def summary_text(tracking: dict, team_names=("Équipe A", "Équipe B")) -> str:
    q = tracking.get("quality") or {}
    totals = team_totals(tracking)
    lines = ["Suivi vidéo calibré — résumé", "", WARNING, ""]
    # Attribution A/B non fiable (P1-96) : recalculée depuis la qualité brute, donc dite aussi pour les suivis
    # calculés avant l'ajout de l'avertissement (champ « attribution_equipes » absent).
    from services.tracking_setup import team_split_note
    split = team_split_note(q)
    if split:
        lines += [split, ""]
    for team, name in zip(("A", "B"), team_names):
        t = totals[team]
        if t is None:
            lines.append(f"{name} : aucune piste exploitable (non mesuré, pas zéro).")
        else:
            lines.append(f"{name} : {t['pistes']} piste(s), {t['duree_suivie_s']:.0f} s suivies au total, "
                         f"{t['distance_m']:.0f} m cumulés (somme des pistes, pas une distance par joueuse).")
    mi = tracking.get("mi_temps_s")
    lines += ["", "Changement de côté à la mi-temps : " + (f"pris en compte à {mi:.0f} s de vidéo" if mi is not None
                                                          else "inconnu (instant de mi-temps non renseigné)"), "",
              "Qualité du suivi :"]
    if q:
        lines += [f"- {k} : {_fmt(v) if not isinstance(v, (dict, list)) else json.dumps(v, ensure_ascii=False)}"
                  for k, v in sorted(q.items())]
    else:
        lines.append("- non renseignée")
    lines += ["", "Fichiers :", "- pistes.csv : une ligne par piste anonyme (cellule vide = non mesuré).",
              "- suivi_positions.json : positions brutes en mètres (images, pistes, qualité), réutilisables."]
    return "\n".join(lines) + "\n"


def export_files(tracking: dict, team_names=("Équipe A", "Équipe B")) -> dict:
    """{nom de fichier: contenu texte} à placer dans le dossier d'export."""
    return {
        "LISEZMOI_suivi.txt": summary_text(tracking, team_names),
        "pistes.csv": "﻿" + tracks_csv(tracking),
        "suivi_positions.json": json.dumps({k: tracking.get(k) for k in ("frames", "tracks", "quality", "attack",
                                                                         "mi_temps_s")},
                                           ensure_ascii=False, separators=(",", ":")),
    }
