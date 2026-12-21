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

EVENT_TYPES = {"passe": "passes", "tir": "tirs", "perte/interception": "pertes", "contre-attaque": "contre_attaques_ballon",
               "coup de sifflet": "coups_francs",
               "coup franc": "coups_francs"}
# R52 : issue d'un tir (candidats à vérifier) : but, arrêt de la gardienne, hors cadre, contré par une défenseuse
ISSUE_KEYS = {"but": "buts", "arrêt": "tirs_arretes", "hors cadre": "tirs_hors_cadre", "contré": "tirs_contres"}
# vitesses de balle possibles en water-polo (km/h) : au-delà, la trajectoire est un artefact de suivi
MAX_KMH = {"passe": 90.0, "tir": 110.0, "perte/interception": 110.0}
MAX_SWIM_MS = 2.5          # vitesse de nage maximale plausible (grille de contrôle)
MIN_POSSESSION_S = 60.0    # en dessous, la possession n'est pas mesurée de façon exploitable
MIN_PRESENCE_S = 60.0      # joueuses suivies moins d'une minute : non présentées
MIN_TRACK_S = 10.0
MIN_BALL_PCT = 40.0        # ballon suivi moins souvent : possession non mesurée (biaisée vers les moments visibles)         # pistes plus courtes : fragments, hors totaux d'équipe


def event_ok(e: dict) -> bool:
    """Action plausible : pas de passe à soi-même, vitesse de balle possible en water-polo."""
    t = e.get("type")
    if t not in EVENT_TYPES:
        return False
    if t == "passe" and (e.get("de") or "") and e.get("de") == e.get("vers"):
        return False
    v = _f(e.get("vitesse_kmh"), 0.0)
    return v <= MAX_KMH.get(t, 110.0)


SHOT_COLORS = {"but": ("#1a8a4a", "but"), "arrêt": ("#1f4e79", "arrêté"), "hors cadre": ("#8a96a3", "hors cadre"),
               "contré": ("#d97706", "contré"), "": ("#d62828", "issue à vérifier")}


def shot_map_svg(shots: list, title: str) -> str:
    """R54 : carte des tirs lisible (demi-terrain d'attaque agrandi, cage en haut, comme une feuille de tirs).
    Positions en mètres issues du calage caméra ; profondeur = distance à la ligne de but, largeur vue de
    l'attaquante (les tirs vers la cage de gauche sont retournés). Un point par tir (couleur = issue), un trait
    vers le point d'arrivée du ballon. Texte en grand : la figure reste lisible même réduite de moitié."""
    L, W = (float(v) for v in (shots[0].get("terrain") or [25.0, 20.0])[:2])
    D = 12.0                                   # profondeur montrée (m)
    s_, ox, oy = 32.0, 20, 84
    Wp, Hp = int(W * s_ + 2 * ox), int(D * s_ + oy + 20)
    X = lambda lat: ox + lat * s_
    Y = lambda depth: oy + depth * s_
    el = [f'<svg viewBox="0 0 {Wp} {Hp}" width="100%" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="{title}" '
          f'style="font-family:system-ui,sans-serif">',
          f'<text x="{Wp / 2}" y="30" font-size="26" font-weight="600" text-anchor="middle" fill="#14212e">{title}</text>',
          f'<rect x="{ox}" y="{oy}" width="{W * s_}" height="{D * s_}" fill="#e6f4f7" stroke="#9fb3c2" stroke-width="2"/>']
    for d, col, lab in ((2, "#e63946", "2 m"), (5, "#c9a227", "5 m"), (6, "#7a8b99", "6 m")):
        el.append(f'<line x1="{ox}" y1="{Y(d):.0f}" x2="{ox + W * s_:.0f}" y2="{Y(d):.0f}" stroke="{col}" stroke-width="2" stroke-dasharray="8 6"/>'
                  f'<text x="{ox + W * s_ - 6:.0f}" y="{Y(d) - 6:.0f}" font-size="18" text-anchor="end" fill="{col}">{lab}</text>')
    gl, gr = X(W / 2 - 1.5), X(W / 2 + 1.5)
    el.append(f'<rect x="{gl:.0f}" y="{oy - 14}" width="{gr - gl:.0f}" height="14" fill="none" stroke="#14212e" stroke-width="4"/>'
              f'<text x="{Wp / 2}" y="{oy - 20}" font-size="18" text-anchor="middle" fill="#14212e">cage adverse</text>')
    for sh in shots:
        gx = sh.get("gx", L)
        right = gx >= L / 2
        dep0, lat0 = abs(gx - sh["x"]), (sh["y"] if right else W - sh["y"])
        dep1, lat1 = abs(gx - sh["xe"]), (sh["ye"] if right else W - sh["ye"])
        lat0, lat1 = W - lat0, W - lat1                   # vue de l'attaquante face à la cage
        dep0, dep1 = min(max(dep0, 0), D), min(max(dep1, 0), D)
        lat0, lat1 = min(max(lat0, 0), W), min(max(lat1, 0), W)
        col, lab = SHOT_COLORS.get(sh["issue"], SHOT_COLORS[""])
        el.append(f'<line x1="{X(lat0):.0f}" y1="{Y(dep0):.0f}" x2="{X(lat1):.0f}" y2="{Y(dep1):.0f}" stroke="{col}" stroke-width="3" stroke-opacity=".55"/>'
                  f'<circle cx="{X(lat0):.0f}" cy="{Y(dep0):.0f}" r="11" fill="{col}" stroke="#fff" stroke-width="2.5">'
                  f'<title>{sh.get("partie", "")} · {lab} · à {dep0:.1f} m de la cage</title></circle>')
    el.append("</svg>")
    return "".join(el)


def shot_legend(shots: list) -> list:
    """Décompte par issue, pour la légende HTML sous la carte."""
    out = []
    for key in ("but", "arrêt", "contré", "hors cadre", ""):
        n = sum((sh.get("issue") or "") == key for sh in shots)
        if n:
            col, lab = SHOT_COLORS[key]
            out.append({"couleur": col, "libelle": lab, "n": n})
    return out


def _new_player(tn, num):
    return {"equipe": tn, "numero": int(num), "nom": "", "quarts": [], "presence_s": 0.0, "distance_m": 0.0,
            "vitesse_max_ms": None, "sprints": 0, "possession_s": 0.0, "passes": 0, "tirs": 0, "pertes": 0,
            "buts": 0, "exclusions": 0, "fautes_penalty": 0, "coups_francs": 0, "contre_attaques_ballon": 0,
            "arrets": 0, "contres": 0, "jeu_vu_s": 0.0}


def who(label: str) -> str:
    """« D7 » -> « n°7 » ; « P?136 » (numéro non lu) -> « ? »."""
    label = (label or "").strip()
    if not label or "?" in label:
        return "?"
    digits = "".join(ch for ch in label if ch.isdigit())
    return f"n°{digits}" if digits else label


def plain_error(msg: str) -> str:
    """Message d'échec compréhensible (sans trace technique)."""
    m = (msg or "").lower()
    if "calibration" in m:
        return "calibration impossible sur cette vidéo (lignes du bassin trop peu visibles)"
    if "memory" in m or "mémoire" in m:
        return "erreur technique (mémoire), corrigée : à relancer"
    if "illisible" in m:
        return "vidéo illisible"
    return "erreur technique : à relancer"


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
                 "pistes": 0, "identifiees": 0, "contre_attaques_ballon": 0, "coups_francs": 0,
                 "fautes_offensives": 0, "hors_jeu_2m": 0,
                 "contres_realises": 0, "exclusions_subies": 0, "superiorites": 0, "superiorites_converties": 0, **{k: 0 for k in ISSUE_KEYS.values()}} for n in names}
    shots: dict[str, list] = {n: [] for n in names}
    letter = {"A": names[0], "B": names[1]}
    players: dict[tuple, dict] = {}
    rows, warnings = [], []
    done = 0
    analysed_s = 0.0
    timeline = []                       # actions du match sur une seule chronologie (temps de match filmé)
    rejected = 0                        # actions écartées car physiquement impossibles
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
               "contre_attaques_ballon": 0, "coups_francs": 0, "numeros": 0,
               "par_equipe": {n: {"passes": 0, "tirs": 0, "pertes": 0, "contre_attaques_ballon": 0, "coups_francs": 0,
                                  "buts": 0, "possession_s": 0.0} for n in names}}
        if not ok:
            if q.get("status") == "error":
                row["message"] = plain_error(q.get("message", ""))
            rows.append(row)
            offset += _f(q.get("duration_s"))          # garde la chronologie du match juste après un échec
            if q.get("status") == "error":
                warnings.append(f"{q['label']} : pas de résultat ({row['message']}) ; ce quart-temps n'entre dans aucun total.")
            continue
        done += 1
        analysed_s += _f(r.get("duree_s"))
        for tn, v in (r.get("possession_equipes") or {}).items():
            if tn in teams:
                teams[tn]["possession_s"] += _f(v.get("temps_s"))
                row["par_equipe"][tn]["possession_s"] += _f(v.get("temps_s"))
        t0 = _f(r.get("debut_s"))
        for e in q.get("events") or []:
            if e.get("type") in EVENT_TYPES and not event_ok(e):
                rejected += 1
                continue
            key = EVENT_TYPES.get(e.get("type"))
            tn = letter.get(e.get("equipe"), e.get("equipe"))
            if key:
                row[key] += 1
                if tn in teams:
                    teams[tn][key] += 1
                    row["par_equipe"][tn][key] += 1
                ik = ISSUE_KEYS.get(e.get("issue") or "")
                if ik and tn in teams:
                    teams[tn][ik] += 1
                    if ik == "buts":
                        row["par_equipe"][tn]["buts"] += 1
            if key or e.get("type") in ("exclusion", "supériorité", "penalty (faute)", "temps mort"):
                other = next((m for m in names if m != tn), None)
                if e.get("type") == "tir" and e.get("issue") == "contré" and other in teams:
                    teams[other]["contres_realises"] += 1          # le contre compte pour la défense
                if e.get("type") == "exclusion" and tn in teams:
                    teams[tn]["exclusions_subies"] += 1
                if e.get("type") == "supériorité" and tn in teams:
                    teams[tn]["superiorites"] += 1
                    if str(e.get("issue") or "").startswith("convertie"):
                        teams[tn]["superiorites_converties"] += 1
                if e.get("source") == "faute offensive" and tn in teams:
                    teams[tn]["hors_jeu_2m" if e.get("issue") == "hors-jeu 2 m" else "fautes_offensives"] += 1
                if e.get("type") == "tir" and tn in shots and e.get("x_depart_m") not in (None, ""):
                    shots[tn].append({"x": _f(e.get("x_depart_m")), "y": _f(e.get("y_depart_m")),
                                      "xe": _f(e.get("x_arrivee_m")), "ye": _f(e.get("y_arrivee_m")),
                                      "gx": _f(e.get("cage_x_m")), "issue": e.get("issue") or "",
                                      "partie": q["label"], "terrain": r.get("terrain_m") or [25.0, 20.0]})
                # R75 : action attribuée à une joueuse de la feuille (numéro) ; sinon elle reste dans la stat d'équipe
                pnum = e.get("numero_officiel") if e.get("type") in ("tir", "exclusion", "penalty (faute)") else None
                if pnum in (None, ""):
                    lab = str(e.get("de") or "")
                    dg = "".join(ch for ch in lab if ch.isdigit())
                    pnum = int(dg) if dg and "?" not in lab else None
                if tn in teams and pnum not in (None, ""):
                    pa = players.setdefault((tn, int(pnum)), _new_player(tn, int(pnum)))
                    if e.get("nom_officiel") and not pa.get("nom"):
                        pa["nom"] = e.get("nom_officiel")
                    if key:
                        pa[key] += 1
                    if e.get("type") == "tir" and e.get("issue") == "but":
                        pa["buts"] += 1
                    if e.get("type") == "exclusion":
                        pa["exclusions"] += 1
                    if e.get("type") == "penalty (faute)":
                        pa["fautes_penalty"] += 1
                # R80 : arrêt crédité à la gardienne en poste, contre à la défenseuse (équipe qui défend)
                if e.get("type") == "tir" and other in teams:
                    for fld, kk in (("arret_par", "arrets"), ("contre_par", "contres")):
                        lab2 = str(e.get(fld) or "")
                        dg2 = "".join(ch for ch in lab2 if ch.isdigit())
                        if dg2 and "?" not in lab2:
                            pb = players.setdefault((other, int(dg2)), _new_player(other, int(dg2)))
                            pb[kk] += 1
                tm = offset + max(0.0, _f(e.get("t_debut_s")) - t0)
                timeline.append({"t_match_s": round(tm, 1), "partie": q["label"],
                                 "type": e.get("type") + (f" ({e.get('issue')})" if e.get("issue") else ""),
                                 "equipe": tn,
                                 "de": (f"n°{e.get('numero_officiel')} {e.get('nom_officiel')}" if e.get("nom_officiel")
                                        else who(e.get("de"))), "vers": who(e.get("vers")),
                                 "vitesse_kmh": e.get("vitesse_kmh") or ""})
        # R76 : gardienne. Une seule gardienne par équipe dans l'eau ; si une seule (1 ou 13) est vue dans le
        # quart-temps, elle a joué tout le quart-temps (elle ne sort pas, même hors du champ de la caméra).
        # R77 : la gardienne peut être remplacée : le quart-temps (8 min) est partagé au prorata du temps où chaque
        # gardienne est vue ; le temps d'une gardienne non identifiée n'est attribué à personne
        gk_seen = {}
        for p in r.get("joueuses") or []:
            if str(p.get("joueuse") or "").startswith("G"):
                num_ = int(p["numero"]) if p.get("numero") in (1, 13) else None
                gk_seen.setdefault(p.get("equipe"), {}).setdefault(num_, 0.0)
                gk_seen[p.get("equipe")][num_] += _f(p.get("temps_presence_s"))
        for tn_, d_ in gk_seen.items():
            tot_ = sum(d_.values()) or 1.0
            for num_, pres_ in d_.items():
                if tn_ in teams and num_ is not None:
                    ga = players.setdefault((tn_, num_), _new_player(tn_, num_))
                    ga["gardienne"] = True
                    # temps de jeu = chronomètre officiel (8 min par quart-temps), pas la durée de la vidéo
                    ga["temps_jeu_s"] = ga.get("temps_jeu_s", 0.0) + 480.0 * pres_ / tot_
        for p in r.get("joueuses") or []:
            tn = p.get("equipe")
            if _f(p.get("temps_presence_s")) < MIN_TRACK_S:
                continue            # fragment de quelques secondes (reflet, piste interrompue) : ignoré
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
            agg = players.setdefault(key, _new_player(tn, int(num)))
            if p.get("nom"):
                agg["nom"] = p.get("nom")
            if q["label"] not in agg["quarts"]:      # P3-51 : deux pistes du même numéro -> partie citée une fois
                agg["quarts"].append(q["label"])
            agg["presence_s"] += _f(p.get("temps_presence_s"))
            agg["distance_m"] += _f(p.get("distance_m"))
            vmax = _f(p.get("vitesse_max_ms"), None)   # None = non mesurée (P1-99), jamais 0,0 m/s
            if vmax is not None:
                agg["vitesse_max_ms"] = max(agg["vitesse_max_ms"] or 0.0, vmax)
            agg["sprints"] += int(_f(p.get("nb_sprints_>2ms")))
            agg["possession_s"] += _f(p.get("temps_possession_s"))
            agg["jeu_vu_s"] += _f(p.get("temps_de_jeu_s"))
        if _f(r.get("ballon_detecte_pct"), 100) < 20:
            warnings.append(f"{q['label']} : ballon suivi sur {r.get('ballon_detecte_pct')} % du temps seulement : "
                            "passes, tirs et pertes sont des candidats à vérifier, pas des faits.")
        if row["pistes"] and not row["numeros"]:
            lect = str(r.get("lecture_numeros") or "")
            why = f" ({lect} : installer Tesseract-OCR sur ce PC)" if lect.startswith("indisponible") else ""
            warnings.append(f"{q['label']} : aucun numéro de bonnet lu{why} ; les joueuses ne sont pas nommées.")
        nm = r.get("images_non_mesurables_pct") or 0
        if nm >= 10:
            warnings.append(f"{q['label']} : {nm} % du temps écarté (position de la caméra incertaine) ; les "
                            "statistiques de ce quart-temps portent sur le reste.")
        rows.append(row)
        offset += _f(q.get("duration_s")) or _f(r.get("duree_s"))
    for tn, t in teams.items():           # R75 : part des actions pas encore attribuées à une joueuse
        mine = [p for p in players.values() if p["equipe"] == tn]
        t["non_attribue"] = {k: max(0, int(t.get(k, 0)) - sum(int(p.get(k, 0)) for p in mine))
                             for k in ("passes", "tirs", "pertes", "buts")}
    poss_tot = sum(t["possession_s"] for t in teams.values()) or 0.0
    # R37 : la possession « mesurée » demande un ballon suivi une bonne partie du temps ; à 15–25 % elle ne
    # reflète que les moments où le ballon est visible (match GWP–CNM : 63/37 contre 50/50 au placement)
    ball_ok = [_f(r.get("ballon_pct"), 0) for r in rows if r.get("ok")]
    if not ball_ok or sum(ball_ok) / len(ball_ok) < MIN_BALL_PCT:
        poss_tot = 0.0
    for t in teams.values():
        t["possession_pct"] = round(100 * t["possession_s"] / poss_tot, 1) if poss_tot >= MIN_POSSESSION_S else None
        t["possession_s"] = round(t["possession_s"], 1)
        t["distance_m"] = round(t["distance_m"])
    def _has_actions(p):
        return any(p.get(k) for k in ("passes", "tirs", "pertes", "buts", "exclusions", "fautes_penalty", "coups_francs",
                                      "arrets", "contres"))
    short = [p for p in players.values() if p["presence_s"] < MIN_PRESENCE_S and not _has_actions(p)]
    plist = sorted((p for p in players.values() if p["presence_s"] >= MIN_PRESENCE_S or _has_actions(p)),
                   key=lambda p: (names.index(p["equipe"]) if p["equipe"] in names else 9, p["numero"]))
    for p in plist:
        p["presence_min"] = round(p["presence_s"] / 60, 1)
        p["temps_jeu_min"] = round(p["temps_jeu_s"] / 60, 1) if p.get("temps_jeu_s") else None
        # R80 : joueuse de champ : temps dans l'eau entre sa première et sa dernière apparition identifiée de chaque
        # quart-temps (arrêts de jeu exclus) : un minimum, tant que les remplacements ne sont pas lus
        p["temps_jeu_min_au_moins"] = (round(min(p["jeu_vu_s"], 480.0 * len(set(p["quarts"]))) / 60, 1)
                                       if not p.get("temps_jeu_s") and p.get("jeu_vu_s") else None)
        p["distance_m"] = round(p["distance_m"])
        p["distance_par_min"] = round(p["distance_m"] / (p["presence_s"] / 60), 1) if p["presence_s"] > 30 else None
        p["suivi_incertain"] = p["vitesse_max_ms"] is not None and p["vitesse_max_ms"] > MAX_SWIM_MS
        p["vitesse_max_ms"] = round(p["vitesse_max_ms"], 2) if p["vitesse_max_ms"] is not None else None
        p["possession_s"] = round(p["possession_s"], 1)
    pending = [q["label"] for q in quarters if q.get("status") in ("queued", "running", "uploaded", "calibrated")]
    for row in rows:
        if row["ok"]:
            poss_q = sum(v["possession_s"] for v in row["par_equipe"].values())
            row["possession_mesuree"] = poss_q >= MIN_POSSESSION_S / 4 and _f(row.get("ballon_pct"), 0) >= MIN_BALL_PCT
    synth = synthesis(names, teams, rows, plist, done, len(quarters), analysed_s, poss_tot, rejected)
    for n in names:
        teams[n]["carte_tirs_svg"] = shot_map_svg(shots[n], f"{n} : carte des tirs") if shots[n] else ""
        teams[n]["nb_tirs_cartographies"] = len(shots[n])
        teams[n]["legende_tirs"] = shot_legend(shots[n])
    # R79 : score de la feuille officielle quand les buts en viennent (évite « score non mesuré » contradictoire)
    feuille = any(str(e.get("source") or "") == "feuille de match" for q in quarters for e in (q.get("events") or []))
    score_feuille = {n: int(teams[n].get("buts", 0)) for n in names} if feuille else None
    return {"score_feuille": score_feuille, "synthese": synth, "rejetees": rejected, "joueuses_courtes": len(short),"teams": [dict(nom=n, **teams[n]) for n in names], "quarters": rows, "players": plist,
            "done": done, "total": len(quarters), "pending": pending, "analysed_min": round(analysed_s / 60, 1),
            "warnings": warnings, "complete": done == len(quarters),
            "timeline": sorted(timeline, key=lambda e: e["t_match_s"])}


def synthesis(names, teams, rows, plist, done, total, analysed_s, poss_tot, rejected) -> list[str]:
    """3 à 5 constats en clair, en tête du rapport : ce qui est mesuré, ce qui ne l'est pas."""
    out = []
    ok_rows = [r for r in rows if r["ok"]]
    out.append(f"{done} quart-temps sur {total} analysés ({round(analysed_s / 60)} min de vidéo)."
               + ("" if done == total else " Les autres n'entrent dans aucun chiffre."))
    if poss_tot >= MIN_POSSESSION_S:
        a, b = (teams[n].get("possession_pct") for n in names)
        out.append(f"Possession : {names[0]} {a:.0f} % – {names[1]} {b:.0f} %.")
    else:
        out.append("Possession du ballon non mesurée (ballon suivi trop peu de temps) ; voir le temps en attaque, "
                   "déduit des placements, dans « Dynamique du jeu ».")
    nums = sum(1 for p in plist)
    out.append(f"{nums} joueuse(s) reconnue(s) par leur numéro sur au moins une minute." if nums
               else "Aucune joueuse reconnue par son numéro : statistiques individuelles non mesurées.")
    low_ball = [r["label"] for r in ok_rows if _f(r.get("ballon_pct"), 100) < 50]
    if low_ball:
        out.append("Passes, tirs et pertes : candidats à vérifier à la vidéo (ballon peu suivi en "
                   + ", ".join(low_ball) + ")." + (f" {rejected} action(s) impossibles écartées." if rejected else ""))
    errs = [r.get("erreur_m") for r in ok_rows if r.get("erreur_m") is not None]
    if errs:
        e = max(errs)
        out.append(f"Précision des positions : environ ± {e:.1f} m" + (" (objectif ± 0,5 m non atteint)." if e > 0.5 else "."))
    return out[:5]
