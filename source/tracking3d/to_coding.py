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


def _t(e):
    return _f(e.get("t_debut_s"), 0.0)


def enrich_quarter(periode, events, rows):
    """R82b : ce qui se déduit logiquement de la chronologie du quart-temps.
    - passe ratée : une perte sur une passe (ballon parti vers une adversaire) est aussi une passe ratée ;
    - passe décisive : la dernière passe de l'équipe dans les 5 s avant un but (joueur2 du tir) ;
    - position d'un but de la feuille : celle du tir vidéo de la même équipe le plus proche (± 8 s) ;
    - possessions : une possession commence quand le ballon change d'équipe (perte, interception, but encaissé,
      tir adverse terminé) et finit par but / tir raté / perte / exclusion obtenue / penalty obtenu / fin de période."""
    gt = clock_mapper(events)
    ev = sorted([e for e in events if e.get("equipe") in ("A", "B")], key=_t)
    out = list(rows)
    # passes ratées
    for e in ev:
        if e.get("type") == "perte/interception" and (e.get("vers") or str(e.get("issue") or "") == "interception") \
                and _f(e.get("distance_m")) is not None:
            out.append({"periode": periode, "chrono": _mmss(PERIOD_S - gt(_t(e))), "equipe": e["equipe"],
                        "joueur": _num(e.get("de")), "type": "passe", "issue": "ratee", "joueur2": "",
                        "video_s": f"{_t(e):.1f}", "note": "vidéo (passe interceptée)"})
    # R84b : relances de la gardienne = passes (réussies) et pertes sur passe (ratées) dont l'émettrice est la gardienne
    for e in ev:
        if not str(e.get("de") or "").startswith("G"):
            continue
        if e.get("type") == "passe":
            iss = "reussie"
        elif e.get("type") == "perte/interception" and (e.get("vers") or str(e.get("issue") or "") == "interception"):
            iss = "ratee"
        else:
            continue
        out.append({"periode": periode, "chrono": _mmss(PERIOD_S - gt(_t(e))), "equipe": e["equipe"],
                    "joueur": _num(e.get("de")), "type": "relance", "issue": iss, "joueur2": _num(e.get("vers")) if iss == "reussie" else "",
                    "video_s": f"{_t(e):.1f}", "note": "vidéo (passe de la gardienne)"})
    # passes décisives et position des buts
    shots_v = [e for e in ev if e.get("type") == "tir" and _f(e.get("x_depart_m")) is not None]
    for r in out:
        if r.get("type") != "tir" or r.get("issue") != "but":
            continue
        t = _f(r.get("video_s"), 0.0)
        passes = [e for e in ev if e.get("type") == "passe" and e["equipe"] == r["equipe"] and 0 < t - _t(e) <= 5.0]
        if passes and not r.get("joueur2"):
            p_ = passes[-1]
            if _num(p_.get("de")) and _num(p_.get("de")) != r.get("joueur"):
                r["joueur2"] = _num(p_.get("de"))
        if not r.get("x"):
            near = [e for e in shots_v if e["equipe"] == r["equipe"] and abs(_t(e) - t) <= 8.0]
            if near:
                e = min(near, key=lambda q: abs(_t(q) - t))
                r["x"] = f"{abs(_f(e['x_depart_m']) - _f(e.get('cage_x_m'), 0.0)):.2f}"
                r["y"] = f"{_f(e['y_depart_m']):.2f}"
    # possessions
    acts = [e for e in ev if e.get("type") in ("passe", "tir", "perte/interception", "exclusion", "penalty (faute)",
                                                "sprint", "coup franc")]
    cur, start, start_e = None, None, None
    acted = [False]
    poss = []

    def close(issue):
        # une possession ouverte implicitement (après un but, un tir, une perte) sans aucune action de l'équipe
        # n'est pas comptée : le ballon a changé de main sans qu'on la voie jouer
        if cur is not None and acted[0]:
            poss.append((cur, start, start_e, issue))

    for e in acts:
        typ, team = e.get("type"), e["equipe"]
        holder = team
        if typ in ("exclusion", "penalty (faute)"):
            holder = "B" if team == "A" else "A"          # l'équipe sanctionnée défend : l'autre a le ballon
        if typ == "coup franc":
            holder = team
        if holder != cur:
            close("perte" if cur is not None else None)
            cur, start, start_e = holder, _t(e), e
            acted[0] = False
        if typ in ("passe", "tir", "perte/interception", "sprint", "coup franc") and team == cur:
            acted[0] = True
        if typ == "tir":
            iss = str(e.get("issue") or "")
            close("but" if iss == "but" else "tir_rate")
            cur = ("B" if team == "A" else "A") if iss == "but" else None
            start, start_e = _t(e) + 1.0, e
        elif typ == "perte/interception":
            close("perte")
            cur, start, start_e = ("B" if team == "A" else "A"), _t(e), e
        elif typ == "exclusion" and cur == holder:
            close("exclusion_obtenue")
            cur, start, start_e = holder, _t(e) + 0.5, e
        elif typ == "penalty (faute)":
            close("penalty_obtenu")
            cur = None
    close("fin_periode")
    for team, t0, e0, issue in poss:
        if team is None or issue is None:
            continue
        sit = "contre_attaque" if "contre-attaque" in str((e0 or {}).get("enchainement") or "") else ""
        out.append({"periode": periode, "chrono": _mmss(PERIOD_S - gt(t0)), "equipe": team, "joueur": "",
                    "type": "possession", "issue": issue, "situation": sit, "video_s": f"{t0:.1f}",
                    "note": "vidéo (possession déduite)"})
    return out


def attack_phases(traj_rows, names, events, length=25.0, margin=2.0, min_s=3.0):
    """R82c : possessions par le placement (le ballon n'est suivi qu'à moitié, les joueuses presque toujours).
    Le centre du jeu (moyenne des joueuses de champ des deux équipes) dans une moitié dit qui attaque ; le sens
    d'attaque de chaque équipe vient de ses tirs (cage visée). Renvoie [(t0, t1, équipe A/B)]."""
    import numpy as np
    # sens d'attaque : cage visée par les tirs de chaque équipe
    side = {}
    for T in ("A", "B"):
        gx = [_f(e.get("cage_x_m")) for e in events if e.get("type") == "tir" and e.get("equipe") == T
              and _f(e.get("cage_x_m")) is not None]
        if gx:
            side[T] = "droite" if np.median(gx) > length / 2 else "gauche"
    if len(side) < 2:
        if len(side) == 1:
            T = next(iter(side))
            side["B" if T == "A" else "A"] = "gauche" if side[T] == "droite" else "droite"
        else:
            return []
    letter = {v: k for k, v in (names or {}).items()}
    frames = {}
    for r in traj_rows:
        if str(r.get("joueuse") or "").startswith("G"):
            continue
        T = letter.get(r.get("equipe"))
        t, x = _f(r.get("t_s")), _f(r.get("x_m"))
        if T is None or t is None or x is None:
            continue
        frames.setdefault(round(t, 1), []).append(x)
    if not frames:
        return []
    ts = sorted(frames)
    lab = []
    right_team = "A" if side["A"] == "droite" else "B"
    left_team = "B" if right_team == "A" else "A"
    for t in ts:
        xs = frames[t]
        if len(xs) < 6:
            lab.append(None)
            continue
        m = float(np.mean(xs))
        lab.append(right_team if m > length / 2 + margin else (left_team if m < length / 2 - margin else None))
    # segments (on comble les trous courts : transition ou joueuses manquantes < 2 s)
    phases, cur, t0, last = [], None, None, None
    for t, l in zip(ts, lab):
        if l is None:
            continue
        if l != cur:
            if cur is not None and last - t0 >= min_s:
                phases.append((t0, last, cur))
            cur, t0 = l, t
        last = t
    if cur is not None and last - t0 >= min_s:
        phases.append((t0, last, cur))
    merged = []
    for a, b, T in phases:
        if merged and merged[-1][2] == T and a - merged[-1][1] < 4.0:
            merged[-1] = (merged[-1][0], b, T)
        else:
            merged.append((a, b, T))
    return merged


def _fin_key(fins, b, tol=1.5):
    """R97 : fin d'attaque relue la plus proche (± 1,5 s) : les phases bougent un peu quand le suivi est rejoué."""
    best = None
    for k in fins:
        try:
            d = abs(float(k) - b)
        except (TypeError, ValueError):
            continue
        if d <= tol and (best is None or d < best[0]):
            best = (d, k)
    return best[1] if best else None


def possessions_from_phases(periode, phases, events, gt, holders=None, gk_team=None, fins=None):
    """Une phase d'attaque = une possession ; son issue vient des événements de la phase (+ 2 s) :
    but > penalty obtenu > exclusion obtenue > tir raté > perte (dernière phase : fin de période).
    R82g : tir non vu. Une attaque d'au moins 10 s qui se termine sans tir vu, et dont le ballon passe ensuite à la
    gardienne qui défendait (dans les 5 s), s'est terminée par un tir (arrêt ou renvoi de la gardienne) : un tir
    « déduit » est codé (issue arrêt, gardienne en poste), sans position."""
    out = []
    holders = holders or []
    for i, (a, b, T) in enumerate(phases):
        o = "B" if T == "A" else "A"
        inside = [e for e in events if a - 1.0 <= _t(e) <= b + 2.0]
        issue = "fin_periode" if i == len(phases) - 1 else "perte"
        hidden = None
        if (b - a) >= 10.0 and not any(e.get("type") in ("tir", "exclusion", "penalty (faute)") for e in inside):
            for t, lab in holders:
                if b - 2.0 <= t <= b + 5.0 and lab:
                    if str(lab).startswith("G") and (gk_team or {}).get(lab) == o:
                        hidden = (t, lab)
                    break
        if any(e.get("type") == "tir" and e.get("issue") == "but" and e.get("equipe") == T for e in inside):
            issue = "but"
        elif any(e.get("type") == "penalty (faute)" and e.get("equipe") == o for e in inside):
            issue = "penalty_obtenu"
        elif any(e.get("type") == "exclusion" and e.get("equipe") == o for e in inside):
            issue = "exclusion_obtenue"
        elif any(e.get("type") == "tir" and e.get("equipe") == T for e in inside):
            issue = "tir_rate"
        elif fins and (fk := _fin_key(fins, b)) is not None and fins[fk].get("tir") and fins[fk].get("equipe") == T:
            f_ = fins[fk]
            iss = {"arrêt": "arret", "contré": "contre", "hors cadre": "hors_cadre"}.get(f_.get("issue"), "arret")
            issue = "tir_rate"
            # R84d : tireuse = porteuse du ballon au moment du tir (si elle a le ballon depuis moins de 8 s)
            tt = f_.get("t_tir", b)
            shooter = ""
            cur = None          # porteuse au moment du tir (les changements de porteuse sont seuls listés)
            for th, lab in holders:
                if th > tt + 0.2:
                    break
                cur = (th, lab)
            if cur and tt - cur[0] <= 8.0 and (gk_team or {}).get(cur[1]) == T and not str(cur[1]).startswith("G"):
                shooter = _num(cur[1])
            out.append({"periode": periode, "chrono": _mmss(PERIOD_S - gt(f_.get("t_tir", b))), "equipe": T,
                        "joueur": shooter, "type": "tir", "issue": iss, "situation": "jeu_place",
                        "video_s": f"{f_.get('t_tir', b):.1f}", "x": f_.get("x", ""), "y": f_.get("y", ""),
                        "note": f"tir retrouvé (ballon relu à pleine cadence : {f_.get('preuve', '')})"})
        elif hidden is not None:
            issue = "tir_rate"
            out.append({"periode": periode, "chrono": _mmss(PERIOD_S - gt(b)), "equipe": T, "joueur": "",
                        "type": "tir", "issue": "arret", "situation": "jeu_place", "video_s": f"{b:.1f}",
                        "gardienne": _num(hidden[1]),
                        "note": "tir déduit (fin d'attaque, la gardienne récupère le ballon)"})
        sit = ""
        if i > 0 and a - phases[i - 1][1] < 7.0 and phases[i - 1][2] == o and (b - a) < 12.0 \
                and issue in ("but", "tir_rate", "exclusion_obtenue", "penalty_obtenu"):
            sit = "contre_attaque"
        out.append({"periode": periode, "chrono": _mmss(PERIOD_S - gt(a)), "equipe": T, "joueur": "",
                    "type": "possession", "issue": issue, "situation": sit, "video_s": f"{a:.1f}",
                    "note": "placement des joueuses (phase d'attaque)"})
    return out


def _counts_at(idx, names, t):
    """Joueuses de champ (par piste) de chaque équipe autour de l'instant t (± 0,6 s) : {(équipe, piste): x}."""
    letter = {v: k for k, v in (names or {}).items()}
    seen = {}
    for k in range(int((t - 0.6) * 2), int((t + 0.6) * 2) + 1):
        for r in idx.get(k, []):
            tt = _f(r.get("t_s"))
            if tt is None or abs(tt - t) > 0.6 or str(r.get("joueuse") or "").startswith("G"):
                continue
            T = letter.get(r.get("equipe"))
            x = _f(r.get("x_m"))
            if T is None or x is None:
                continue
            seen.setdefault((T, r.get("id") or r.get("joueuse")), x)
    return seen


def transitions_and_ends(rows, phases, traj, names, events, length=25.0):
    """R100 / R101 / R102 (comme water-polo-stats) :
    - contre-attaque : tir ou but qui arrive moins de 10 s après le changement de possession (fin de l'attaque
      adverse), ou avec au moins 2 attaquantes de plus que de défenseuses de champ dans la moitié attaquée ;
      le tir, le but et la possession passent en « contre_attaque » (sauf penalty et supériorité) ;
    - fin de possession détaillée (note « fin=… ») : tir arrêté / hors cadre / contré, passe interceptée,
      mauvaise passe, ballon perdu, 30 s écoulées, exclusion ou penalty obtenu, fin de période ;
    - passe ratée : dernière passe de l'équipe juste avant une perte (−4 s → +1 s)."""
    import numpy as np
    side = {}
    for T in ("A", "B"):
        gx = [_f(e.get("cage_x_m")) for e in events if e.get("type") == "tir" and e.get("equipe") == T
              and _f(e.get("cage_x_m")) is not None]
        if gx:
            side[T] = float(np.median(gx))
    ends = [(b, T) for a, b, T in phases]
    idx = {}
    for r in traj or []:
        tt = _f(r.get("t_s"))
        if tt is not None:
            idx.setdefault(int(tt * 2), []).append(r)

    def change_time(T, t):
        prev = [b for b, U in ends if U != T and b <= t + 0.5 and b >= t - 30.0]
        return max(prev) if prev else None

    def counter(T, t):
        tc = change_time(T, t)
        if tc is not None and t - tc <= 10.0:
            return True
        if traj and T in side:
            gxT = side[T]
            seen = _counts_at(idx, names, t)
            half = [(U, x) for (U, _), x in seen.items() if abs(x - gxT) < length / 2]
            att = sum(1 for U, _ in half if U == T)
            dfn = sum(1 for U, _ in half if U != T)
            if att + dfn >= 7 and att - dfn >= 2:
                return True
        return False

    shots = [r for r in rows if r.get("type") == "tir"]
    for r in shots:
        t = _f(r.get("video_s"))
        if t is None or r.get("situation") not in ("", "jeu_place", None):
            continue
        if counter(r["equipe"], t):
            r["situation"] = "contre_attaque"
            r["note"] = (r.get("note") or "") + " · contre-attaque (tir < 10 s après le changement de possession)"
    poss = [r for r in rows if r.get("type") == "possession"]
    for r in poss:
        T, a = r["equipe"], _f(r.get("video_s"), 0.0)
        ph = next(((pa, pb) for pa, pb, U in phases if U == T and abs(pa - a) < 0.6), None)
        b = ph[1] if ph else a + 8.0
        inside = [s_ for s_ in shots if s_["equipe"] == T and a - 1.0 <= _f(s_.get("video_s"), -99) <= b + 3.0]
        if r["issue"] == "but":
            inside = [s_ for s_ in inside if s_.get("issue") == "but"] or inside
        if any(s_.get("situation") == "contre_attaque" for s_ in inside) and r.get("situation") in ("", None, "jeu_place"):
            r["situation"] = "contre_attaque"
        fin = r["issue"]
        if r["issue"] == "tir_rate":
            last = max(inside, key=lambda s_: _f(s_.get("video_s"), 0)) if inside else None
            fin = {"arret": "tir_arrete", "hors_cadre": "tir_hors_cadre", "contre": "tir_contre",
                   "poteau": "tir_hors_cadre"}.get((last or {}).get("issue"), "tir_rate")
        elif r["issue"] == "perte":
            near = [x for x in rows if x.get("type") in ("perte", "interception", "passe") and b - 4.0 <= _f(x.get("video_s"), -99) <= b + 3.0]
            itc = [x for x in near if x["type"] == "interception" and x["equipe"] != T]
            lost = [x for x in near if x["type"] == "perte" and x["equipe"] == T]
            pas = [x for x in near if x["type"] == "passe" and x["equipe"] == T and _f(x.get("video_s"), 0) <= b + 1.0]
            if itc:
                fin = "passe_interceptee"
            elif pas and lost:
                fin = "mauvaise_passe"
            elif lost:
                fin = "ballon_perdu"
            elif ph and ph[1] - ph[0] >= 27.0:
                fin = "temps_30s"
            else:
                fin = "perte"
            if pas and fin in ("passe_interceptee", "mauvaise_passe"):
                lastp = max(pas, key=lambda x: _f(x.get("video_s"), 0))
                lastp["issue"] = "ratee"
                lastp["note"] = (lastp.get("note") or "") + " · ratée (suivie d'une perte)"
        r["note"] = f"fin={fin} · " + (r.get("note") or "")


def locate_goals(rows, traj, names, events, length=25.0):
    """R82e : position d'un but sans tir vidéo voisin : la buteuse (numéro de la feuille) suivie 0,5 à 2 s avant le
    but ; sinon la joueuse de l'équipe la plus proche de la cage attaquée à cet instant (à moins de 8 m)."""
    letter = {v: k for k, v in (names or {}).items()}
    side = {}
    for T in ("A", "B"):
        gx = [_f(e.get("cage_x_m")) for e in events if e.get("type") == "tir" and e.get("equipe") == T
              and _f(e.get("cage_x_m")) is not None]
        if gx:
            side[T] = sorted(gx)[len(gx) // 2]
    if "A" in side and "B" not in side:
        side["B"] = length - side["A"]
    if "B" in side and "A" not in side:
        side["A"] = length - side["B"]
    if not side:
        return 0
    idx = {}
    for r in traj:
        t = _f(r.get("t_s"))
        if t is not None:
            idx.setdefault(int(t * 2), []).append(r)
    n = 0
    for g in rows:
        if g.get("type") == "tir" and g.get("situation") == "penalty" and not g.get("x"):
            g["x"], g["y"] = "5.00", "10.00"        # penalty : tiré sur la ligne des 5 m, face au but
            continue
        if g.get("type") != "tir" or g.get("issue") != "but" or g.get("x") or g.get("situation") == "penalty":
            continue
        T, t = g["equipe"], _f(g.get("video_s"))
        if t is None or T not in side:
            continue
        approx = False
        # R99 : fenêtre stricte (2 s → 0,5 s avant le but), puis élargie (5 s avant → 1,5 s après : l'heure tirée
        # de la feuille peut décaler de quelques secondes) — la position est alors marquée « approchée »
        for lo, hi, dmax in ((2.0, 0.5, 8.0), (5.0, -1.5, 9.0)):
            cand = []
            for k in range(int((t - lo) * 2), int((t - hi) * 2) + 1):
                for r in idx.get(k, []):
                    if letter.get(r.get("equipe")) != T or str(r.get("joueuse") or "").startswith("G"):
                        continue
                    x, y = _f(r.get("x_m")), _f(r.get("y_m"))
                    if x is None or y is None:
                        continue
                    d = ((x - side[T]) ** 2 + (y - 10.0) ** 2) ** 0.5
                    own = _num(r.get("joueuse")) == g.get("joueur") and g.get("joueur")
                    cand.append((0 if own else 1, d, x, y))
            cand = [c for c in cand if c[0] == 0 or c[1] <= dmax]
            if cand:
                break
            approx = True
        if cand:
            c = min(cand)
            g["x"], g["y"] = f"{abs(c[2] - side[T]):.2f}", f"{c[3]:.2f}"
            g["note"] = (g.get("note") or "") + " · position : " + ("buteuse suivie" if c[0] == 0 else "joueuse la plus proche de la cage") + (" (approchée)" if approx else "")
            n += 1
    return n


def _gk_switch(traj, names, T, nums, gt):
    """R86 : ordre et instant du changement de gardienne d'après les étiquettes « G… » du suivi : coupure qui
    sépare au mieux les apparitions des deux gardiennes (avant : l'une, après : l'autre). None si indécidable."""
    letter = {v: k for k, v in (names or {}).items()}
    pts = []
    for r in traj or []:
        lab = str(r.get("joueuse") or "")
        if not lab.startswith("G") or letter.get(r.get("equipe")) != T:
            continue
        n = _num(lab)
        t = _f(r.get("t_s"))
        if n and t is not None and int(n) in nums:
            pts.append((t, int(n)))
    if len(pts) < 20:
        return None
    pts.sort()
    a, b = sorted(nums)
    best = None
    for first, second in ((a, b), (b, a)):
        before = 0
        after = sum(1 for _, n in pts if n == second)
        for i, (t, n) in enumerate(pts):
            score = before + after
            if best is None or score > best[0]:
                best = (score, first, second, t)
            before += n == first
            after -= n == second
        score = before + after
        if score > best[0]:
            best = (score, first, second, pts[-1][0] + 0.1)
    score, first, second, t_sw = best
    if score < 0.8 * len(pts):
        return None
    share_first = sum(1 for t, _ in pts if t < t_sw) / len(pts)
    if share_first < 0.12:          # quelques lectures isolées : une seule gardienne, la seconde
        return [(second, PERIOD_S, 0.0)]
    if share_first > 0.88:
        return [(first, PERIOD_S, 0.0)]
    rem = max(0.0, min(PERIOD_S, PERIOD_S - gt(t_sw)))
    return [(first, PERIOD_S, rem), (second, rem, 0.0)]


def goalkeeper_rows(periode, resume, events, names, traj=None):
    """Entrée / sortie des gardiennes (une seule par équipe dans l'eau) -> temps de jeu des gardiennes. Deux
    gardiennes vues dans le quart-temps : partage au prorata du temps vu ; la première est celle qui est créditée
    d'un arrêt le plus tôt (sinon la n°1)."""
    letter = {v: k for k, v in (names or {}).items()}
    by = {}
    for p in (resume or {}).get("joueuses") or []:
        if str(p.get("joueuse") or "").startswith("G") and p.get("numero") in (1, 13, "1", "13"):
            T = letter.get(p.get("equipe"))
            if T:
                by.setdefault(T, {}).setdefault(int(p["numero"]), 0.0)
                by[T][int(p["numero"])] += _f(p.get("temps_presence_s"), 0.0)
    out = []
    gt = clock_mapper(events) if traj else None
    for T, d in by.items():
        sw = _gk_switch(traj, names, T, set(d), gt) if traj and len(d) == 2 else None
        if sw:
            for n, a, b in sw:
                out.append({"periode": periode, "chrono": _mmss(a), "equipe": T, "joueur": str(n), "type": "entree",
                            "note": "gardienne"})
                out.append({"periode": periode, "chrono": _mmss(b), "equipe": T, "joueur": str(n), "type": "sortie",
                            "note": "gardienne"})
            continue
        first = {}
        for e in sorted(events, key=_t):
            n = _num(e.get("arret_par"))
            if n and int(n) in d and int(n) not in first:
                first[int(n)] = _t(e)
        order = sorted(d, key=lambda n: (first.get(n, 1e9), n))
        tot = sum(d.values()) or 1.0
        left = PERIOD_S
        for n in order:
            dur = PERIOD_S * d[n] / tot
            out.append({"periode": periode, "chrono": _mmss(left), "equipe": T, "joueur": str(n), "type": "entree",
                        "note": "gardienne"})
            left -= dur
            out.append({"periode": periode, "chrono": _mmss(max(0.0, left)), "equipe": T, "joueur": str(n),
                        "type": "sortie", "note": "gardienne"})
    return out


def _secs(chrono):
    try:
        m, sec = str(chrono).split(":")
        return int(m) * 60 + float(sec)
    except (ValueError, AttributeError):
        return None


def to_csv(rows):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLS, extrasaction="ignore", lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({c: r.get(c, "") for c in COLS})
    return buf.getvalue()


def match_coding(quarters, names=None, offsets=None):
    """quarters : [(numéro de période, [événements], résumé, trajectoires ou None)] -> texte CSV du codage complet.
    Avec les trajectoires, les possessions viennent du placement des joueuses (phases d'attaque) et les pertes
    « ballon » qui ne sont suivies d'aucune attaque adverse sont écartées (fausses pertes)."""
    rows = []
    for q in quarters:
        per, evs = q[0], q[1]
        resume = q[2] if len(q) > 2 else None
        traj = q[3] if len(q) > 3 else None
        base = enrich_quarter(per, evs, rows_from_quarter(per, evs))
        phases = attack_phases(traj, names, evs) if traj else []
        if phases:
            gt = clock_mapper(evs)
            base = [r for r in base if r.get("type") != "possession"]
            # perte confirmée seulement si l'adversaire attaque dans les 8 s
            def confirmed(r):
                t = _f(r.get("video_s"), 0.0)
                o = "B" if r["equipe"] == "A" else "A"
                return any(T == o and t - 2.0 <= a <= t + 8.0 or (T == o and a <= t <= b) for a, b, T in phases)
            base = [r for r in base if not (r.get("type") in ("perte", "interception") or
                                            (r.get("type") == "passe" and r.get("issue") == "ratee")) or
                    confirmed(r if r.get("type") != "interception" else dict(r, equipe="B" if r["equipe"] == "A" else "A"))]
            holders = q[4] if len(q) > 4 else None
            gk_team = {}
            letter = {v: k for k, v in (names or {}).items()}
            for pj in ((resume or {}).get("joueuses") or []):
                if pj.get("joueuse"):          # équipe de chaque étiquette (gardiennes et joueuses de champ)
                    gk_team[pj.get("joueuse")] = letter.get(pj.get("equipe"))
            fins = q[5] if len(q) > 5 else None
            prow = possessions_from_phases(per, phases, evs, gt, holders, gk_team, fins)
            # R84 : cohérence pertes / possessions. Une perte (ou une interception adverse) ne compte que si elle
            # termine une possession de l'équipe close par une perte : au plus une par possession, la plus proche
            # de la fin. Sinon (ballon perdu puis repris, possession finie par un tir ou un but) elle est écartée.
            # R91 : chaque but (feuille ou vidéo) clôt une possession de l'équipe qui marque : la phase d'attaque de cette
            # équipe dont la fin est la plus proche du but (± 12 s) prend l'issue « but » si elle ne l'a pas déjà.
            pos_rows = [r for r in prow if r.get("type") == "possession"]
            periode_ = per
            if len(pos_rows) == len(phases):
                taken = {k for k, r in enumerate(pos_rows) if r["issue"] == "but"}
                for g in base:
                    if g.get("type") != "tir" or g.get("issue") != "but":
                        continue
                    tg = _f(g.get("video_s"))
                    if tg is None:
                        continue
                    if any(phases[k][0] - 1.0 <= tg <= phases[k][1] + 2.0 and phases[k][2] == g["equipe"] for k in taken):
                        continue          # but déjà compté par la phase qui le contient
                    lag = 35.0 if g.get("situation") == "penalty" else 12.0   # penalty : sifflet, placement, tir
                    cand = [(abs(tg - b), k) for k, (a, b, T) in enumerate(phases)
                            if T == g["equipe"] and k not in taken and a - 12.0 <= tg <= b + lag]
                    if cand:
                        k = min(cand)[1]
                        pos_rows[k]["issue"] = "but"
                        taken.add(k)
                    else:
                        # attaque non vue par le placement (arrêt de jeu, début de période) : possession déduite du but
                        prow.append({"periode": periode_, "chrono": g.get("chrono"), "equipe": g["equipe"], "joueur": "",
                                     "type": "possession", "issue": "but", "situation": "",
                                     "video_s": f"{max(0.0, tg - 8.0):.1f}", "note": "possession déduite du but"})
            issues = [r["issue"] for r in prow if r.get("type") == "possession"][:len(phases)]
            keep = set()
            for (a, b, T), iss in zip(phases, issues):
                if iss != "perte":
                    continue
                cand = [k for k, r in enumerate(base)
                        if (r.get("type") == "perte" and r["equipe"] == T or r.get("type") == "interception" and r["equipe"] != T)
                        and a - 1.0 <= _f(r.get("video_s"), -99.0) <= b + 3.0]
                by_type = {}
                for k in cand:
                    d = abs(_f(base[k].get("video_s"), 0.0) - b)
                    if base[k]["type"] not in by_type or d < by_type[base[k]["type"]][0]:
                        by_type[base[k]["type"]] = (d, k)
                keep |= {k for _, k in by_type.values()}
                # R106 : perte attribuée à la porteuse du ballon (dernière porteuse de l'équipe, < 8 s avant la fin de
                # l'attaque, reconnue par son numéro) ; sinon perte d'équipe (sans joueuse). Interception adverse : la
                # porteuse adverse qui a le ballon juste après.
                if "perte" not in by_type:
                    cur = None
                    for th, lab in (holders or []):
                        if th > b + 1.0:
                            break
                        if th >= b - 8.0 and gk_team.get(lab) == T and not str(lab).startswith("G"):
                            cur = (th, lab)
                    base.append({"periode": per, "chrono": _mmss(PERIOD_S - gt(b)), "equipe": T,
                                 "joueur": _num(cur[1]) if cur else "", "type": "perte", "issue": "", "situation": "",
                                 "video_s": f"{b:.1f}", "note": "perte (fin d'attaque" + (", porteuse du ballon)" if cur else ", porteuse non reconnue)")})
                    keep.add(len(base) - 1)
                if "interception" not in by_type:
                    nxt = next(((th, lab) for th, lab in (holders or []) if b - 1.0 <= th <= b + 4.0
                                and gk_team.get(lab) not in (None, T)), None)
                    if nxt and not str(nxt[1]).startswith("G"):
                        base.append({"periode": per, "chrono": _mmss(PERIOD_S - gt(nxt[0])), "equipe": gk_team.get(nxt[1]),
                                     "joueur": _num(nxt[1]), "type": "interception", "issue": "", "situation": "",
                                     "video_s": f"{nxt[0]:.1f}", "note": "récupération (porteuse adverse juste après la perte)"})
                        keep.add(len(base) - 1)
            base = [r for k, r in enumerate(base) if r.get("type") not in ("perte", "interception") or k in keep]
            base += prow
            transitions_and_ends(base, phases, traj, names, evs)
        if traj:
            locate_goals(base, traj, names, evs)
        if offsets and per in offsets:
            for r in base:
                v = _f(r.get("video_s"))
                if v is not None:
                    r["video_s"] = f"{v + offsets[per]:.1f}"
        gkr = goalkeeper_rows(per, resume, evs, names, traj)
        # R84c : gardienne face à chaque tir cadré (but ou arrêt) = gardienne adverse en poste à cet instant
        spans = {}
        for r in gkr:
            spans.setdefault((r["equipe"], r["joueur"]), []).append(_secs(r["chrono"]))
        for r in base:
            if r.get("type") != "tir" or r.get("issue") not in ("but", "arret") or r.get("gardienne"):
                continue
            o = "B" if r["equipe"] == "A" else "A"
            c = _secs(r.get("chrono"))
            if c is None:
                continue
            for (T, n), v in spans.items():
                if T == o and len(v) >= 2 and min(v) - 0.5 <= c <= max(v) + 0.5:
                    r["gardienne"] = n
                    break
        rows += base
        rows += gkr
    return to_csv(rows), rows


def tracking_for_report(quarters, names, length=25.0, width=20.0):
    """R82d : suivi des 4 quart-temps -> format du moteur `analytics` (frames / tracks / attack / mi-temps), sur
    une chronologie unique (chaque quart-temps décalé après le précédent, comme les `video_s` du codage).
    Renvoie (tracking, décalages par période)."""
    import numpy as np
    letter = {v: k for k, v in (names or {}).items()}
    frames, tracks, offsets = [], {}, {}
    off = 0.0
    attack = None
    mid = None
    for q in sorted(quarters, key=lambda t: t[0]):
        per, evs = q[0], q[1]
        traj = q[3] if len(q) > 3 else None
        offsets[per] = off
        if per == 3:
            mid = off
        tmax = 0.0
        if traj:
            by_t = {}
            for r in traj:
                T = letter.get(r.get("equipe"))
                t, x, y = _f(r.get("t_s")), _f(r.get("x_m")), _f(r.get("y_m"))
                if T is None or t is None or x is None or y is None:
                    continue
                lab = str(r.get("joueuse") or "")
                gk = lab.startswith("G")
                tg = round(t + off, 2)
                by_t.setdefault(tg, []).append({"team": T, "x": x, "y": y, "gk": gk, "conf": 1.0})
                key = f"{T}-{lab}" if lab and "?" not in lab else f"{T}-{lab}-P{per}"
                tr = tracks.setdefault(key, {"team": T, "label": lab, "points": []})
                tr["points"].append((tg, x, y))
                tmax = max(tmax, t)
            frames += [{"t": t, "players": ps} for t, ps in sorted(by_t.items())]
        if attack is None and per in (1, 2):
            gx = [_f(e.get("cage_x_m")) for e in evs if e.get("type") == "tir" and e.get("equipe") == "A"
                  and _f(e.get("cage_x_m")) is not None]
            if gx:
                a_right = float(np.median(gx)) > length / 2
                attack = {"A": "droite" if a_right else "gauche", "B": "gauche" if a_right else "droite"}
        if not tmax:
            tmax = max((_f(e.get("t_debut_s"), 0.0) for e in evs), default=0.0)
        off += tmax + 30.0
    tracking = {"frames": frames, "tracks": tracks, "attack": attack or {"A": "droite", "B": "gauche"},
                "mi_temps_s": mid, "quality": {"source": "suivi 3D AquaMetric", "images": len(frames)}}
    return tracking, offsets


def unexplained_ends(phases, events, min_len=4.0):
    """Fins d'attaque (≥ min_len s) sans tir, but, exclusion ni penalty vus : instants (s vidéo) à relire."""
    out = []
    for i, (a, b, T) in enumerate(phases[:-1]):
        inside = [e for e in events if a - 1.0 <= _t(e) <= b + 2.0]
        if (b - a) >= min_len and not any(e.get("type") in ("tir", "exclusion", "penalty (faute)") for e in inside):
            out.append((round(b, 2), T))
    return out
