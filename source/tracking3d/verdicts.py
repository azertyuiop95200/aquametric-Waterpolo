"""R115 : les corrections faites sur la page « Vérifier les actions » (actions_avis.jsonl) sont appliquées aux
événements vidéo d'un quart-temps avant le codage du rapport complet.

Une correction vise l'événement dont elle a enregistré le type proposé et la première image (± 3 images, la
relecture du ballon peut la décaler un peu). La dernière réponse donnée pour un événement l'emporte."""
from __future__ import annotations

import json
from pathlib import Path

ISSUES = {"but": "but", "arrêt": "arrêt", "hors cadre": "hors cadre", "contré": "contré"}
# action réelle -> (type d'événement, issue) ; None : l'action vidéo n'existait pas (ou la feuille la donne déjà)
TYPES = {"passe": ("passe", ""), "tir": ("tir", None), "perte/interception": ("perte/interception", None),
         "faute": ("coup franc", ""), "contre-faute": ("perte/interception", "faute offensive"),
         "balle coulée": ("perte/interception", "balle coulée"), "hors-jeu 2 m": ("perte/interception", "hors-jeu 2 m"),
         "rien": None, "corner": None, "renvoi": None, "exclusion": None, "penalty": None}


def read(job_dir) -> list[dict]:
    f = Path(job_dir) / "actions_avis.jsonl"
    out = []
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            try:
                a = json.loads(line)
            except ValueError:
                continue
            if a.get("frame_debut") not in (None, "") and a.get("type_reel"):
                out.append(a)
    return out


def _frame(e):
    try:
        return int(float(e.get("frame_debut")))
    except (TypeError, ValueError):
        return None


def _gk_prefix(events, team):
    """Préfixe des gardiennes de l'équipe qui défend (« GB », « GN »…) lu sur les arrêts déjà nommés."""
    for e in events:
        lab = str(e.get("arret_par") or "")
        if e.get("type") == "tir" and e.get("equipe") == team and lab.startswith("G"):
            return lab.rstrip("0123456789")
    return None


def apply(events: list[dict], verdicts: list[dict]) -> tuple[list[dict], int]:
    """Renvoie (événements corrigés, nombre d'événements touchés par une correction)."""
    if not verdicts:
        return events, 0
    last = {}
    for a in verdicts:                                         # la dernière réponse l'emporte
        last[(int(a["frame_debut"]), a.get("type_propose"))] = a
    goals = [(e.get("equipe"), float(e.get("t_debut_s") or 0)) for e in events
             if e.get("type") == "tir" and e.get("issue") == "but" and str(e.get("source") or "") == "feuille de match"]
    out, n = [], 0
    for e in events:
        f = _frame(e)
        if f is None or str(e.get("source") or "") == "feuille de match":
            out.append(e)
            continue
        a = next((last[k] for k in last if k[1] == e.get("type") and abs(k[0] - f) <= 3), None)
        if a is None:
            out.append(e)
            continue
        n += 1
        e = dict(e, verifie="1")
        real = a.get("type_reel")
        if real == "contre-attaque":                           # bonne action, jouée en contre-attaque
            e["enchainement"] = "contre-attaque"
            real = e.get("type")
        if real not in TYPES and real != e.get("type"):
            out.append(e)
            continue
        m = TYPES.get(real, (real, None))
        if m is None:
            continue                                           # fausse action : retirée du rapport
        typ, iss = m
        team = a.get("equipe_reelle")
        if team in ("A", "B") and team != e.get("equipe"):
            e["equipe"] = team
            e["de"] = e["vers"] = ""                           # les joueuses proposées étaient de l'autre équipe
        if typ != e.get("type"):
            e["type"], e["issue"] = typ, (iss or "")
            if typ != "tir":
                e["arret_par"] = e["contre_par"] = ""
        elif iss:
            e["issue"] = iss
        if typ == "tir":
            ir = ISSUES.get(a.get("issue_reelle") or "")
            if ir:
                e["issue"] = ir
            if e.get("issue") == "but":
                t = float(e.get("t_debut_s") or 0)
                if any(T == e.get("equipe") and abs(tg - t) <= 15 for T, tg in goals):
                    continue                                   # ce but est déjà celui de la feuille de match
            gk = a.get("joueuse_reelle")
            if e.get("issue") == "arrêt" and gk:
                if gk == "?":
                    e["arret_par"] = ""
                elif str(gk).isdigit():
                    pre = str(e.get("arret_par") or "").rstrip("0123456789") or _gk_prefix(events, e.get("equipe"))
                    e["arret_par"] = f"{pre}{gk}" if pre else ""
                else:
                    e["arret_par"] = gk
            elif e.get("issue") != "arrêt":
                e["arret_par"] = ""
        out.append(e)
    return out, n
