"""R58 : identités tirées de la feuille de match officielle, par hypothèses EN SUSPENS puis CONFIRMÉES.

Règle donnée par l'utilisatrice : ce qui se passe hors champ ne compte pas ; une hypothèse reste « en suspens »
et n'est « confirmée » que par une preuve vue dans le champ.

- Exclusion (feuille : équipe + numéro) : la joueuse exclue doit aller dans sa zone de réentrée, au coin de sa
  propre ligne de but ; ses coéquipières se replient mais restent à 2–5 m. Candidate = joueuse de l'équipe qui
  se dirige vers sa ligne de but. CONFIRMÉE si on la voit atteindre la ligne (≤ 1,5 m) au bord du bassin
  (≤ 3 m) ; EN SUSPENS si elle sort de l'image en s'en approchant. À la réentrée, ce peut être une autre
  joueuse (changement) : le nom ne se transmet pas à la joueuse qui revient.
- But (feuille : équipe + numéro de la buteuse) : candidates = joueuses de l'équipe qui attaque, près du
  ballon dans les 3 s avant le but. CONFIRMÉE si son bonnet a été lu avec ce numéro ; sinon EN SUSPENS.
- Une hypothèse en suspens est confirmée plus tard si le bonnet de la même piste est lu avec le bon numéro.
"""
from __future__ import annotations

import numpy as np

EXCL_LINE_M = 1.5
EXCL_EDGE_M = 3.0
EXCL_WINDOW_S = 20.0
GOAL_NEAR_BALL_M = 3.0


def _own_goal_x(team, cfg):
    left = cfg.team_a.defends_left_goal if team == "A" else cfg.team_b.defends_left_goal
    return 0.0 if left else cfg.pool.length


def _exclusion(ev, t_s, players, cfg, fps):
    W = cfg.pool.width
    own = _own_goal_x(ev["equipe"], cfg)
    f = int(t_s * fps)
    w = int(EXCL_WINDOW_S * fps)
    best = None
    for pid, p in players.items():
        if p.get("team") != ev["equipe"] or p.get("cls") == "GK" or p.get("traj") is None:
            continue
        tr = np.asarray(p["traj"], float)
        pre = tr[max(0, f - 15):f + 8]
        post = tr[f:f + w]
        okp = np.isfinite(post[:, 0])
        if not np.isfinite(pre[:, 0]).any() or okp.sum() < 5:
            continue
        x0 = float(np.nanmedian(pre[:, 0]))
        dx = np.abs(post[okp, 0] - own)
        edge = np.minimum(post[okp, 1], W - post[okp, 1])
        reached = bool(((dx <= EXCL_LINE_M) & (edge <= EXCL_EDGE_M)).any())
        gain = abs(x0 - own) - float(dx[-1])
        lost_early = int(np.flatnonzero(okp)[-1]) < len(post) - int(2 * fps)     # sort du suivi avant la fin
        if reached:
            cand = (2, gain, pid, "confirmée", "vue sur sa ligne de but, au bord du bassin")
        elif lost_early and gain > 3.0 and float(dx[-1]) < 6.0:
            cand = (1, gain, pid, "en suspens", "sortie de l'image en allant vers sa ligne de but")
        else:
            continue
        if best is None or cand[:2] > best[:2]:
            best = cand
    return best


def _goal(ev, t_s, players, ball_xy, cfg, fps):
    f = int(t_s * fps)
    a = max(0, f - int(3 * fps))
    best = None
    for pid, p in players.items():
        if p.get("team") != ev["equipe"] or p.get("cls") == "GK" or p.get("traj") is None:
            continue
        tr = np.asarray(p["traj"], float)[a:f + 1]
        b = ball_xy[a:f + 1]
        m = min(len(tr), len(b))
        if m == 0:
            continue
        d = np.hypot(tr[:m, 0] - b[:m, 0], tr[:m, 1] - b[:m, 1])
        d = d[np.isfinite(d)]
        if not len(d) or float(d.min()) > GOAL_NEAR_BALL_M:
            continue
        num_ok = p.get("number") == ev.get("numero")
        cand = (1 if num_ok else 0, -float(d.min()), pid,
                "confirmée" if num_ok else "en suspens",
                "près du ballon avant le but" + (", numéro lu sur le bonnet" if num_ok else ""))
        if best is None or cand[:2] > best[:2]:
            best = cand
    return best


def hypotheses(events, times_s, players, ball_xy, cfg, fps, start_s=0.0):
    """events : événements officiels d'une période ; times_s : leur temps vidéo (s). Renvoie la liste des
    hypothèses {chrono, type, equipe, numero, nom, piste, statut, preuve}."""
    out = []
    for ev, t in zip(events, times_s):
        if t is None or ev.get("numero") is None or ev.get("equipe") not in ("A", "B"):
            continue
        ta = float(t) - start_s
        typ = ev["type"]
        if typ.startswith("exclusion"):
            c = _exclusion(ev, ta, players, cfg, fps)
        elif typ.startswith("but"):
            c = _goal(ev, ta, players, ball_xy, cfg, fps)
        else:
            continue
        h = {"chrono": ev["chrono_restant"], "type": typ, "equipe": ev["equipe"], "numero": ev["numero"],
             "nom": ev.get("nom"), "t_video_s": round(float(t), 1), "piste": None, "statut": "hors champ",
             "preuve": "aucune joueuse candidate visible"}
        if c is not None:
            pid = c[2]
            h.update(piste=players[pid].get("label"), piste_id=pid, statut=c[3], preuve=c[4],
                     numero_lu=players[pid].get("number"))
        out.append(h)
    return out


def apply_confirmed(hyps, players):
    """Seules les hypothèses CONFIRMÉES donnent un numéro (et un nom) à une piste qui n'en avait pas, ou qui
    avait déjà ce numéro. Une contradiction avec le numéro lu laisse la piste inchangée (et passe en suspens)."""
    n = 0
    for h in hyps:
        if h["statut"] != "confirmée" or h.get("piste_id") is None:
            continue
        p = players[h["piste_id"]]
        if p.get("number") in (None, h["numero"]):
            p["number"] = h["numero"]
            p["nom_officiel"] = h.get("nom")
            n += 1
        else:
            h["statut"], h["preuve"] = "en suspens", f"numéro lu {p.get('number')} ≠ feuille {h['numero']}"
    return n


def find_reference(cfg, video_name):
    """Feuille officielle correspondant à ce fichier : équipes reconnues dans les noms officiels (mot ou
    sigle) et période lue dans le nom du fichier (« Q2 », « période 2 »…). Renvoie (feuille, période) ou None."""
    import json
    import re
    from pathlib import Path
    m = re.search(r"(?:\bQ|p[ée]riode\s*|quart\s*)(\d)", str(video_name), re.I)
    if not m:
        return None
    per = int(m.group(1))

    def fits(short, official):
        short, official = (short or "").upper().strip(), (official or "").upper()
        if not short:
            return False
        if short in official:
            return True
        initials = "".join(w[0] for w in re.findall(r"[A-ZÀ-Ü]+", official) if w not in ("DE", "DES", "DU", "LA", "LE", "LES"))
        return short.replace(".", "") == initials
    for f in sorted((Path(__file__).resolve().parent / "data").glob("ffn_*.json")):
        ref = json.loads(f.read_text(encoding="utf-8"))
        eff = ref.get("effectifs") or {}
        if fits(cfg.team_a.name, eff.get("A", {}).get("nom")) and fits(cfg.team_b.name, eff.get("B", {}).get("nom")):
            return ref, per
    return None


def official_events(events, ref, per, whistles_s, horn_s, ball_xy, players, cfg, fps, start_s=0.0, anchors=None):
    """R58 : la feuille officielle, calée sur la vidéo, devient source d'événements de l'analyse.
    - Exclusion / penalty / temps mort : le coup franc détecté à ± 4 s devient cet événement (avec équipe,
      numéro, nom) ; sinon l'événement est ajouté.
    - But : le tir « but » le plus proche (± 8 s) reçoit l'équipe, le numéro et le nom de la buteuse ; sinon
      un but est ajouté.
    - Identités : hypothèses « en suspens » / « confirmées » (voir hypotheses) ; seules les confirmées
      nomment une joueuse.
    anchors : {temps_jeu_s: temps vidéo s} donnés par l'utilisatrice (prioritaires)."""
    from .reference import align_period
    evs = [e for e in ref["evenements"] if e["periode"] == per]
    if not evs:
        return events, []
    # align_period travaille en temps de l'analyse (ballon indexé depuis start_s)
    Wa = [w - start_s for w in whistles_s if w >= start_s]
    placed, _info = align_period(evs, Wa, (horn_s - start_s) if horn_s else None, ball_xy, players, cfg, fps)
    times = []
    for e, p in zip(evs, placed):
        t = p["t_video_s"]
        if anchors and e["temps_jeu_s"] in anchors:
            t = anchors[e["temps_jeu_s"]] - start_s
        times.append(t)
    noms = {"A": cfg.team_a.name, "B": cfg.team_b.name}
    for e, t in zip(evs, times):
        f = int(round(t * fps))
        typ = e["type"]
        info = {"numero_officiel": e.get("numero"), "nom_officiel": e.get("nom"), "chrono_officiel": e["chrono_restant"],
                "source_officielle": "feuille de match"}
        if typ.startswith("but"):
            best = None
            for ev in events:
                if ev.get("type") == "tir" and ev.get("issue") == "but" and abs(ev["frame_debut"] - f) <= 8 * fps:
                    if best is None or abs(ev["frame_debut"] - f) < abs(best["frame_debut"] - f):
                        best = ev
            if best is None:
                best = {"type": "tir", "frame_debut": f, "frame_fin": f + int(fps), "t_debut_s": round(f / fps, 2),
                        "duree_s": 1.0, "de": None, "vers": None, "issue": "but", "cadre": True,
                        "statut": "officiel", "source": "feuille de match"}
                events.append(best)
            best.update(info, equipe=e["equipe"], penalty=("penalty" in typ))
        elif typ.startswith(("exclusion", "faute penalty", "temps mort", "carton")):
            kind = {"exclusion": "exclusion", "faute": "penalty (faute)", "temps": "temps mort", "carton": "carton"}[typ.split()[0]]
            best = None
            for ev in events:
                if ev.get("type") == "coup franc" and abs(ev["frame_debut"] - f) <= 4 * fps:
                    if best is None or abs(ev["frame_debut"] - f) < abs(best["frame_debut"] - f):
                        best = ev
            if best is None:
                best = {"frame_debut": f, "frame_fin": f + int(fps), "t_debut_s": round(f / fps, 2), "duree_s": 1.0,
                        "de": None, "vers": None, "issue": None, "statut": "officiel", "source": "feuille de match"}
                events.append(best)
            other = "B" if e["equipe"] == "A" else "A"
            best.update(info, type=kind, equipe=e["equipe"], equipe_par="feuille de match (équipe sanctionnée)",
                        equipe_nom=noms.get(e["equipe"]), ballon_a=other if kind in ("exclusion", "penalty (faute)") else None)
    # R60 : la feuille fait foi pour le nombre de buts : un « but » lu au son qui ne correspond à aucun but
    # officiel redevient un tir cadré à vérifier
    for ev in events:
        if ev.get("type") == "tir" and ev.get("issue") == "but" and not ev.get("chrono_officiel"):
            ev["issue"], ev["but_par"] = "cadré (issue à vérifier)", "but au son sans correspondance officielle"
    # R58/R63 : supériorité numérique (6 contre 5) après chaque exclusion : 18 s de jeu pour l'autre équipe
    # (≈ 22 s de vidéo avec les arrêts courts), terminée plus tôt par un but. Convertie = but de l'équipe en
    # supériorité pendant ce temps.
    goals_t = sorted((t, e["equipe"]) for e, t in zip(evs, times) if e["type"].startswith("but"))
    for e, t in zip(evs, times):
        if not e["type"].startswith("exclusion"):
            continue
        adv = "B" if e["equipe"] == "A" else "A"
        from .rules import EXCLUSION_S, VIDEO_PER_PLAY_S
        end = t + EXCLUSION_S * VIDEO_PER_PLAY_S        # R63 : exclusion de 18 s (règles 2025)
        res = "non convertie"
        for gt, gteam in goals_t:
            if t < gt <= end:
                res = "convertie (but)" if gteam == adv else "but encaissé en supériorité"
                end = gt
                break
        f0, f1 = int(round(t * fps)), int(round(end * fps))
        events.append({"type": "supériorité", "frame_debut": f0, "frame_fin": f1, "t_debut_s": round(f0 / fps, 2),
                       "duree_s": round(end - t, 1), "de": None, "vers": None, "equipe": adv, "issue": res,
                       "equipe_par": "exclusion de l'adversaire (feuille de match)", "statut": "officiel",
                       "source": "feuille de match", "numero_officiel": e.get("numero"), "nom_officiel": e.get("nom")})
    events.sort(key=lambda ev: ev["frame_debut"])
    hyps = hypotheses(evs, times, players, ball_xy, cfg, fps)
    return events, hyps
