"""R82 : l'analyse vidéo (4 quart-temps) + la feuille de match -> codage du rapport complet (moteur `analytics`).

Le rapport complet (12 familles statistiques, comparatif, évolution du score, cartes de tirs, supériorité,
possessions, réseau de passes, défense et gardiennes, joueuses) ne lisait que le codage manuel : il restait vide.
Ici, chaque événement de l'analyse devient une ligne de codage :

    periode, chrono (restant, chrono officiel), equipe (A/B), joueur (n° de bonnet), type, issue, situation,
    x / y (tir : distance à la ligne du but attaqué, position en largeur), joueur2 (receveuse / interceptrice),
    video_s, note, gardienne (n° de la gardienne qui arrête)

Chrono officiel : la feuille donne le chrono des buts, exclusions et penalties, calés sur la vidéo ; entre deux,
le chrono est interpolé (le chrono s'arrête aux coups de sifflet : interpolation par morceaux entre points connus).
Ce qui n'est ni sûr ni utile au rapport (coups de sifflet non lus, candidats sans issue) n'est pas codé.
"""
from __future__ import annotations

import csv
import io

COLS = ["periode", "chrono", "equipe", "joueur", "type", "issue", "situation", "x", "y", "joueur2", "video_s",
        "note", "gardienne"]
PERIOD_S = 480.0
SHOT_ISSUE = {"but": "but", "arrêt": "arret", "hors cadre": "hors_cadre", "contré": "contre", "poteau": "poteau"}


def _f(v, d=None):
    try:
        x = float(v)
        return x if x == x else d
    except (TypeError, ValueError):
        return d


def _num(label):
    s = str(label or "")
    if not s or "?" in s:
        return ""
    d = "".join(ch for ch in s if ch.isdigit())
    return str(int(d)) if d else ""


def _clock_to_s(c):
    s = str(c or "").strip().replace("′", ":").replace("″", "").replace(" ", "")
    if not s:
        return None
    try:
        if ":" in s:
            m, sec = s.split(":", 1)
            return int(m) * 60 + float(sec)
        return float(s)
    except ValueError:
        return None


def _mmss(remaining):
    r = max(0.0, min(PERIOD_S, remaining))
    return f"{int(r // 60)}:{int(r % 60):02d}"


def clock_mapper(events):
    """Temps vidéo -> temps de jeu écoulé (s), par morceaux entre les points de la feuille."""
    pts = []
    for e in events:
        rem = _clock_to_s(e.get("chrono_officiel"))
        t = _f(e.get("t_debut_s"))
        if rem is not None and t is not None:
            pts.append((t, PERIOD_S - rem))
    ts = [_f(e.get("t_debut_s")) for e in events if _f(e.get("t_debut_s")) is not None]
    if not ts:
        return lambda t: 0.0
    t0, t1 = min(ts), max(ts)
    pts = sorted(set(pts))
    # extrémités : début et fin de période au premier / dernier événement, si la feuille ne les donne pas
    # extrapolation : ~1,4 s de vidéo par seconde de jeu (arrêts de jeu compris), mesuré sur GWP–CNM
    rate = 1.4
    if len(pts) >= 2 and pts[-1][1] > pts[0][1]:
        rate = max(1.0, min(2.5, (pts[-1][0] - pts[0][0]) / (pts[-1][1] - pts[0][1])))
    if not pts:
        pts = [(t0, 0.0), (max(t1, t0 + 1), PERIOD_S)]
    if pts[0][1] > 0.5:
        pts.insert(0, (pts[0][0] - pts[0][1] * rate, 0.0))
    if pts[-1][1] < PERIOD_S - 0.5:
        pts.append((pts[-1][0] + (PERIOD_S - pts[-1][1]) * rate, PERIOD_S))
    # monotonie
    clean = [pts[0]]
    for t, g in pts[1:]:
        if t > clean[-1][0] and g >= clean[-1][1]:
            clean.append((t, g))

    def f(t):
        if t <= clean[0][0]:
            return clean[0][1]
        for (ta, ga), (tb, gb) in zip(clean[:-1], clean[1:]):
            if ta <= t <= tb:
                return ga + (gb - ga) * (t - ta) / max(1e-6, tb - ta)
        return clean[-1][1]
    return f


def rows_from_quarter(periode, events):
    """Lignes de codage d'un quart-temps (événements de l'analyse, déjà nommés : de / vers en étiquettes)."""
    gt = clock_mapper(events)
    rows = []
    sup = []                                   # fenêtres de supériorité : (équipe en supériorité, t0, t1)
    for e in events:
        if e.get("type") == "supériorité":
            t = _f(e.get("t_debut_s"), 0.0)
            sup.append((e.get("equipe"), t, t + max(18.0, _f(e.get("duree_s"), 20.0)) * 1.3))

    def situation(e, team):
        t = _f(e.get("t_debut_s"), 0.0)
        if str(e.get("penalty") or "").lower() in ("true", "1", "oui") or "penalty" in str(e.get("issue") or ""):
            return "penalty"
        for st, a, b in sup:
            if a <= t <= b:
                return "superiorite" if st == team else "inferiorite"
        if "contre-attaque" in str(e.get("enchainement") or ""):
            return "contre_attaque"
        return "jeu_place"

    for e in events:
        typ, team = e.get("type"), e.get("equipe")
        if team not in ("A", "B"):
            continue
        other = "B" if team == "A" else "A"
        t = _f(e.get("t_debut_s"))
        base = {"periode": periode, "chrono": _mmss(PERIOD_S - gt(t if t is not None else 0.0)),
                "video_s": f"{t:.1f}" if t is not None else "", "note": "", "x": "", "y": "", "joueur2": "",
                "gardienne": "", "situation": ""}
        src = "feuille" if str(e.get("source") or "") == "feuille de match" else "vidéo"
        if typ == "tir":
            issue = SHOT_ISSUE.get(str(e.get("issue") or ""))
            if issue is None:
                continue                       # candidat sans issue : pas codé (le rapport le compterait mal)
            joueur = str(e.get("numero_officiel") or "") or _num(e.get("de"))
            r = dict(base, equipe=team, joueur=joueur, type="tir", issue=issue, situation=situation(e, team),
                     note=f"{src}")
            x, y, gx = _f(e.get("x_depart_m")), _f(e.get("y_depart_m")), _f(e.get("cage_x_m"))
            if x is not None and y is not None and gx is not None:
                r["x"], r["y"] = f"{abs(x - gx):.2f}", f"{y:.2f}"
            if issue == "arret":
                r["gardienne"] = _num(e.get("arret_par"))
            rows.append(r)
            if issue == "contre":
                rows.append(dict(base, equipe=other, joueur=_num(e.get("contre_par")), type="contre", issue="",
                                 note="vidéo"))
        elif typ == "passe":
            rows.append(dict(base, equipe=team, joueur=_num(e.get("de")), type="passe", issue="reussie",
                             joueur2=_num(e.get("vers")), note="vidéo"))
        elif typ == "perte/interception":
            rows.append(dict(base, equipe=team, joueur=_num(e.get("de")), type="perte", issue="",
                             note=f"vidéo ({e.get('issue') or 'perte'})"))
            if str(e.get("issue") or "") == "interception":
                rows.append(dict(base, equipe=other, joueur=_num(e.get("vers")), type="interception", issue="",
                                 note="vidéo"))
        elif typ == "exclusion":
            rows.append(dict(base, equipe=team, joueur=str(e.get("numero_officiel") or "") or _num(e.get("de")),
                             type="exclusion", issue="", note=src))
        elif typ == "penalty (faute)":
            rows.append(dict(base, equipe=team, joueur=str(e.get("numero_officiel") or ""), type="penalty_concede",
                             issue="", note=src))
        elif typ == "temps mort":
            rows.append(dict(base, equipe=team, joueur="", type="temps_mort", issue="", note=src))
        elif typ == "sprint":
            rows.append(dict(base, equipe=team, joueur=_num(e.get("de")), type="sprint", issue="", note="vidéo"))
    return rows


def to_csv(rows):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLS, extrasaction="ignore", lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({c: r.get(c, "") for c in COLS})
    return buf.getvalue()


def match_coding(quarters):
    """quarters : [(numéro de période, [événements])] -> texte CSV du codage complet."""
    rows = []
    for per, evs in quarters:
        rows += rows_from_quarter(per, evs)
    return to_csv(rows), rows
