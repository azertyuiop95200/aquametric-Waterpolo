"""Fusion des deux sources d'analyse sans double comptage.

Source « tracking » : vols de ballon mesurés (passe, perte/interception, tir) avec temps,
vitesse, hauteur et distance, dans la chronologie du FICHIER vidéo.
Source « Gemini » : actions qualifiées (but, tir cadré, faute, exclusion, numéro de bonnet…)
dans la chronologie de la VIDÉO YOUTUBE.

1. Alignement : t_youtube = t_fichier + décalage. Le décalage est fourni par l'utilisatrice
   ou estimé en cherchant le décalage qui superpose le plus d'actions de même famille.
2. Appariement : une action tracking et une action Gemini de même famille, d'équipes
   compatibles, à moins de `tol` secondes après alignement, sont UNE seule action
   (source « les deux ») : mesures du tracking + qualification de Gemini.
3. Les actions sans équivalent restent, avec leur source. Les totaux ne comptent chaque
   action qu'une fois. Une contradiction d'équipe n'est jamais fusionnée en silence.
"""
from __future__ import annotations

from collections import Counter, defaultdict

GEMINI_FAMILY = {
    "pass_complete": "pass", "assist": "pass", "key_pass": "pass",
    "bad_pass": "loss", "turnover": "loss", "interception": "loss",
    "goal": "shot", "shot_on_target": "shot", "shot_off_target": "shot", "shot_blocked": "shot",
}
TRACK_FAMILY = {"passe": "pass", "perte/interception": "loss", "tir": "shot"}
FAMILY_LABEL = {"pass": "Passe", "loss": "Perte / interception", "shot": "Tir"}
GEMINI_LABELS = {
    "goal": "But", "shot_on_target": "Tir cadré arrêté", "shot_off_target": "Tir non cadré",
    "shot_blocked": "Tir contré", "pass_complete": "Passe réussie", "bad_pass": "Passe manquée",
    "assist": "Passe décisive", "key_pass": "Passe clé", "turnover": "Perte de balle",
    "interception": "Interception",
}
try:  # libellés français de toutes les actions Gemini (fautes, exclusions, arrêts…)
    from services.video_action_schema import EVENT_LABELS as _ALL_LABELS
    GEMINI_LABELS = {**_ALL_LABELS, **GEMINI_LABELS, "shot_blocked": _ALL_LABELS.get("shot_blocked", "Tir bloqué")}
except Exception:  # pragma: no cover
    pass
SOURCE_LABEL = {"tracking": "Tracking", "gemini": "Gemini", "both": "Les deux"}


def _team_gemini(action):
    """Équipe 'A'/'B' qui porte l'action, au sens de la famille (perdante pour une perte)."""
    side = {"for": "A", "against": "B"}.get(action.get("side"))
    if side and action.get("event_type") == "interception":
        side = "B" if side == "A" else "A"      # l'interceptrice fait perdre l'autre équipe
    return side


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _track_rows(track_events):
    rows = []
    for e in track_events or []:
        fam = TRACK_FAMILY.get(e.get("type"))
        t = _num(e.get("t_debut_s"))
        if fam is None or t is None:
            continue
        team = e.get("equipe") if e.get("equipe") in ("A", "B") else None
        rows.append({"fam": fam, "t": t, "team": team, "src": e})
    return rows


def _gem_rows(gem_actions):
    rows = []
    for a in gem_actions or []:
        t = _num(a.get("second"))
        if t is None:
            continue
        rows.append({"fam": GEMINI_FAMILY.get(a.get("event_type")), "t": t, "team": _team_gemini(a),
                     "counted": bool(a.get("counted", True)), "src": a})
    return rows


def _compatible(tr, gr):
    return tr["team"] is None or gr["team"] is None or tr["team"] == gr["team"]


def estimate_offset(track_events, gem_actions, tol=1.0, max_abs=4 * 3600):
    """Décalage t_youtube - t_fichier qui superpose le plus d'actions de même famille.
    Renvoie dict(offset, matches, ambiguous, reason) ; offset=None si non fiable."""
    T = _track_rows(track_events)
    G = [g for g in _gem_rows(gem_actions) if g["fam"] and g["counted"]]
    if len(T) < 3 or len(G) < 3:
        return {"offset": None, "matches": 0, "reason": "Pas assez d'actions communes pour aligner les deux sources."}
    diffs = sorted(g["t"] - t["t"] for t in T for g in G
                   if t["fam"] == g["fam"] and _compatible(t, g) and abs(g["t"] - t["t"]) <= max_abs)
    if not diffs:
        return {"offset": None, "matches": 0, "reason": "Aucune action de même type dans les deux sources."}

    def best_window(values, exclude=None):
        best, j = (0, None), 0
        for i in range(len(values)):
            while values[i] - values[j] > 2 * tol:
                j += 1
            window = values[j:i + 1]
            centre = (values[i] + values[j]) / 2
            if exclude is not None and abs(centre - exclude) < 5:
                continue
            if len(window) > best[0]:
                best = (len(window), sorted(window)[len(window) // 2])
        return best

    n1, off = best_window(diffs)
    n2, _ = best_window(diffs, exclude=off)
    # chaque action tracking ne compte qu'une fois dans le score
    matched = len(match_events(T, G, off, tol)[0])
    need = max(3, int(0.3 * min(len(T), len(G))))
    if matched < need:
        return {"offset": None, "matches": matched,
                "reason": f"Alignement non fiable ({matched} actions superposées, {need} nécessaires)."}
    if n2 >= n1 - 1 and n2 >= 3:
        return {"offset": None, "matches": matched, "ambiguous": True,
                "reason": "Deux décalages possibles : indiquer le décalage à la main."}
    # affinage : médiane des écarts des paires retenues
    pairs = match_events(T, G, off, tol)[0]
    if pairs:
        d = sorted(G[j]["t"] - T[i]["t"] for i, j in pairs)
        off = d[len(d) // 2]
    return {"offset": round(off, 2), "matches": matched, "ambiguous": False, "reason": ""}


def match_events(T, G, offset, tol):
    """Appariement glouton au plus proche, une action au plus par côté. Renvoie (paires, conflits)."""
    cands, conflicts = [], []
    for i, t in enumerate(T):
        for j, g in enumerate(G):
            if not g["fam"] or g["fam"] != t["fam"]:
                continue
            dt = abs(t["t"] + offset - g["t"])
            if dt > tol:
                continue
            if not _compatible(t, g):
                conflicts.append((dt, i, j))
                continue
            cands.append((dt + (0.25 if (t["team"] is None or g["team"] is None) else 0), i, j))
    cands.sort()
    used_t, used_g, pairs = set(), set(), []
    for _, i, j in cands:
        if i in used_t or j in used_g:
            continue
        used_t.add(i); used_g.add(j); pairs.append((i, j))
    real_conflicts = [(i, j) for _, i, j in sorted(conflicts) if i not in used_t and j not in used_g]
    return pairs, real_conflicts


def fuse(track_events=None, gem_actions=None, offset=None, tol=1.5, team_names=("Équipe A", "Équipe B"),
         auto_align=True):
    """Liste unique d'actions + totaux sans doublon + suggestions d'identité."""
    T, G = _track_rows(track_events), _gem_rows(gem_actions)
    names = {"A": team_names[0], "B": team_names[1], None: "Indéterminée"}
    align = {"offset": offset, "source": "manuel" if offset is not None else None, "reason": ""}
    if offset is None and T and G and auto_align:
        est = estimate_offset(track_events, gem_actions)
        align.update(offset=est["offset"], source="estimé" if est["offset"] is not None else None,
                     reason=est.get("reason", ""), matches=est.get("matches", 0))
    off = align["offset"]
    # P1-218 : seules les actions Gemini COMPTÉES confirment une action du tracking. Avant, une action non comptée
    # (confiance < 0,65, doublon, contradiction) fusionnée avec un tir du tracking en faisait un BUT compté, une
    # « action confirmée par les deux » et un vote d'identité. Les non comptées restent listées à part, non comptées.
    gc = [j for j, g in enumerate(G) if g["counted"]]
    pairs, conflicts = (match_events(T, [G[j] for j in gc], off, tol) if (T and gc and off is not None) else ([], []))
    pairs = [(i, gc[j]) for i, j in pairs]
    conflicts = [(i, gc[j]) for i, j in conflicts]
    paired_t = {i: j for i, j in pairs}
    paired_g = {j for _, j in pairs}
    conflict_g = {j for _, j in conflicts}
    out = []
    for i, t in enumerate(T):
        e = t["src"]
        row = {"t_fichier": round(t["t"], 2), "t_youtube": round(t["t"] + off, 2) if off is not None else None,
               "famille": t["fam"], "type": FAMILY_LABEL[t["fam"]], "equipe": names[t["team"]], "team": t["team"],
               "acteur": e.get("de") or "", "receveur": e.get("vers") or "", "bonnet_gemini": None,
               "vitesse_kmh": _num(e.get("vitesse_kmh")), "hauteur_max_m": _num(e.get("hauteur_max_m")),
               "distance_m": _num(e.get("distance_m")),
               "cadre": e.get("cadre") in (True, "True", "true", "1"), "source": "tracking", "compte": True,
               "confiance": None, "preuve": "", "zone": "", "geste": "", "note": ""}
        if t["fam"] != "shot":
            row["cadre"] = None
        elif e.get("contre") in (True, "True", "true", "1"):
            # P2-317 : tir arrêté par une défenseuse de champ (« receveur » = elle)
            row.update(type=GEMINI_LABELS["shot_blocked"], cadre=False)
        if e.get("rebond") in (True, "True", "true", "1"):
            # P2-320 : rebond sur l'eau ajusté par le suivi (tir « à la rebondie », passe rebondie) — candidat à vérifier
            row["geste"] = "à la rebondie" if t["fam"] == "shot" else "rebondie"
        if i in paired_t:
            g = G[paired_t[i]]
            a = g["src"]
            row.update(source="both", bonnet_gemini=a.get("cap_number"),
                       type=GEMINI_LABELS.get(a.get("event_type"), row["type"]),
                       confiance=a.get("confidence"), preuve=a.get("evidence", ""),
                       zone=a.get("zone") if a.get("zone") not in (None, "unknown") else "",
                       geste=next((a.get(k) for k in ("shot_type", "pass_type") if a.get(k) not in (None, "unknown")), ""),
                       t_youtube=round(g["t"], 2))
            if a.get("event_type") == "goal":
                row["but"] = True
            if t["team"] is None and g["team"]:
                row.update(team=g["team"], equipe=names[g["team"]])
        out.append(row)
    for j, g in enumerate(G):
        if j in paired_g:
            continue
        a = g["src"]
        note = ""
        counted = g["counted"]
        if j in conflict_g:
            note = "Équipe contradictoire avec le tracking pour la même action : non comptée."
            counted = False
        elif not counted:
            note = a.get("conflict") or "Confiance insuffisante : non comptée."
        out.append({"t_fichier": round(g["t"] - off, 2) if off is not None else None, "t_youtube": round(g["t"], 2),
                    "famille": g["fam"] or "autre", "type": GEMINI_LABELS.get(a.get("event_type"), a.get("event_type", "")),
                    "gemini_type": a.get("event_type"), "equipe": names[g["team"]], "team": g["team"],
                    "acteur": "", "receveur": "", "bonnet_gemini": a.get("cap_number"),
                    "vitesse_kmh": None, "hauteur_max_m": None, "distance_m": None, "cadre": None,
                    "source": "gemini", "compte": counted, "confiance": a.get("confidence"),
                    "preuve": a.get("evidence", ""), "zone": a.get("zone") if a.get("zone") not in (None, "unknown") else "",
                    "geste": next((a.get(k) for k in ("shot_type", "pass_type") if a.get(k) not in (None, "unknown")), ""),
                    "but": a.get("event_type") == "goal", "note": note})
    key = (lambda r: r["t_fichier"] if r["t_fichier"] is not None else r["t_youtube"])
    out.sort(key=lambda r: (key(r) is None, key(r) or 0))
    suggestions = identity_suggestions(out)
    for r in out:
        lab = r["acteur"]
        if lab in suggestions:
            r["acteur_suggere"] = suggestions[lab]
    return {"events": out, "alignment": align, "totals": totals(out, names),
            "identity_suggestions": suggestions,
            "counts": {"tracking": len(T), "gemini": len(G), "fusionnees": len(pairs),
                       "conflits": len(conflict_g)}}


def identity_suggestions(events, min_votes=2, min_share=0.7):
    """Joueuse tracking sans numéro lu (« P?3 ») <-> numéro de bonnet lu par Gemini sur les mêmes actions."""
    votes = defaultdict(Counter)
    known = defaultdict(set)
    for r in events:
        lab = r.get("acteur") or ""
        if not lab:
            continue
        if "?" not in lab:
            digits = "".join(ch for ch in lab if ch.isdigit())
            if digits and r.get("team"):
                known[r["team"]].add(int(digits))
            continue
        if r["source"] == "both" and r.get("bonnet_gemini"):
            votes[(lab, r.get("team"))][int(r["bonnet_gemini"])] += 1
    out, taken = {}, defaultdict(set)
    for (lab, team), c in sorted(votes.items(), key=lambda kv: -sum(kv[1].values())):
        num, n = c.most_common(1)[0]
        if n >= min_votes and n / sum(c.values()) >= min_share and num not in known[team] and num not in taken[team]:
            out[lab] = num
            taken[team].add(num)
    return out


def totals(events, names):
    """Chaque action réelle comptée une fois, par équipe et par type."""
    res = {}
    for code in ("A", "B", None):
        rows = [r for r in events if r["compte"] and r.get("team") == code]
        if not rows and code is None:
            continue
        res[names[code]] = {
            "passes": sum(r["famille"] == "pass" for r in rows),
            "pertes": sum(r["famille"] == "loss" for r in rows),
            "tirs": sum(r["famille"] == "shot" for r in rows),
            "buts": sum(bool(r.get("but")) for r in rows),
            "autres": sum(r["famille"] == "autre" for r in rows),
            "confirmees_par_les_deux": sum(r["source"] == "both" for r in rows),
        }
    return res
