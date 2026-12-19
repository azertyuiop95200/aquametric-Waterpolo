"""R66 : chaque coup de sifflet est le centre d'une séquence : ce qui précède (qui a le ballon, où), la décision,
et la reprise (qui joue le ballon, d'où, après combien de temps). Demande de l'utilisatrice : « regarder
suffisamment avant et après les coups de sifflet pour comprendre la décision de l'arbitre ».

Décision déduite (candidat à vérifier) :
- même équipe avant et après :
    ballon au coin de la ligne de but adverse  -> corner (tir arrêté ou dévié par la gardienne / la défense)
    sinon                                      -> faute ordinaire (coup franc pour l'équipe qui avait le ballon)
- l'autre équipe reprend :
    ballon au coin de la ligne de but attaquée -> renvoi (tir hors cadre)
    ballon dans la zone d'attaque (≤ 8 m)      -> contre-faute (faute offensive) ou balle coulée
    ailleurs                                   -> faute de l'équipe qui avait le ballon (ballon rendu)
Un changement de possession déduit du suivi (« contre probable », « interception ») à ± 2 s d'un sifflet est
remplacé par la décision (avis : 109,3 s était une contre-faute, pas un contre).
Les sifflets déjà expliqués (but et reprise, exclusion ou penalty de la feuille, début de période) sont laissés.
"""
from __future__ import annotations

import numpy as np

BEFORE_S = 3.0
AFTER_S = (1.0, 7.0)
CORNER_LINE_M = 2.5
CORNER_SIDE_M = 4.0
ATTACK_ZONE_M = 8.0


def _team_at(hold, a, b):
    seg = hold[max(0, a):max(0, b)]
    na, nb = int((seg == 1).sum()), int((seg == 2).sum())
    if na + nb < 3:
        return None
    if na >= 2 * nb:
        return "A"
    if nb >= 2 * na:
        return "B"
    return None


def _ball_at(ball_xy, a, b):
    seg = ball_xy[max(0, a):max(0, b)]
    ok = np.isfinite(seg[:, 0])
    return np.median(seg[ok], 0) if ok.any() else None


def classify(events, whistles_s, hold, ball_xy, cfg, fps):
    """whistles_s : temps des sifflets dans le temps de l'analyse (s). hold : équipe porteuse image par image
    (0 / 1 = A / 2 = B, voir ball3d._holder_timeline). Renvoie la liste d'événements complétée."""
    L, W = cfg.pool.length, cfg.pool.width
    left_def = {"A": cfg.team_a.defends_left_goal, "B": cfg.team_b.defends_left_goal}
    n = len(ball_xy)
    explained_types = ("exclusion", "penalty (faute)", "temps mort", "sprint", "carton")
    out = list(events)
    deduced = ("changement de possession", "changement de possession devant la cage")
    for w in whistles_s:
        f = int(round(w * fps))
        if f <= 0 or f >= n:
            continue
        busy = False
        for e in out:
            if e.get("type") in explained_types and abs(e["frame_debut"] - f) <= 3 * fps:
                busy = True
            if e.get("type") == "tir" and e.get("issue") == "but":
                r = e.get("reprise_frame")
                if e["frame_debut"] - 2 * fps <= f <= (r if r is not None else e["frame_debut"] + 30 * fps) + fps:
                    busy = True
        if busy:
            continue
        before = _team_at(hold, f - int(BEFORE_S * fps), f)
        after = _team_at(hold, f + int(AFTER_S[0] * fps), f + int(AFTER_S[1] * fps))
        # R66 (contrôle à l'image, Q2 349 s et 457 s) : si l'équipe qui avait le ballon marque dans les 12 s,
        # elle ne l'a pas perdu : la décision était en sa faveur (faute ordinaire de la défense)
        if before and after and before != after and any(
                e.get("type") == "tir" and e.get("issue") == "but" and e.get("equipe") == before
                and 0 < e["frame_debut"] - f <= 12 * fps for e in events):
            after = before
        pos = _ball_at(ball_xy, f - int(1.0 * fps), f + int(1.5 * fps))
        if before is None or after is None or pos is None:
            decision, team = "coup de sifflet (décision non lue)", after or before
        else:
            gx = L if left_def[before] else 0.0          # cage attaquée par l'équipe qui avait le ballon
            corner = abs(pos[0] - gx) <= CORNER_LINE_M and abs(pos[1] - W / 2) > CORNER_SIDE_M
            if after == before:
                decision = "corner" if corner else "faute ordinaire (coup franc)"
                team = before
            elif corner:
                decision, team = "renvoi (tir hors cadre)", after
            elif abs(pos[0] - gx) <= ATTACK_ZONE_M:
                decision, team = "contre-faute (faute offensive) ou balle coulée", after
            else:
                decision, team = "faute de l'équipe en possession (ballon rendu)", after
        # les changements de possession déduits autour du sifflet sont des décisions d'arbitre
        out = [e for e in out if not (e.get("source") in deduced and e.get("issue") != "but"
                                      and abs(e["frame_debut"] - f) <= 2 * fps)]
        ev = {"type": "coup de sifflet", "frame_debut": f, "frame_fin": f + int(AFTER_S[1] * fps),
              "t_debut_s": round(f / fps, 2), "duree_s": AFTER_S[1], "de": None, "vers": None,
              "equipe": team, "equipe_par": "équipe qui reprend le ballon", "issue": decision,
              "avant": before, "apres": after, "statut": "candidat à vérifier", "source": "coup de sifflet (son)",
              "x_depart_m": round(float(pos[0]), 2) if pos is not None else None,
              "y_depart_m": round(float(pos[1]), 2) if pos is not None else None}
        if before and after and before != after:
            ev["perte_pour"] = before
        out.append(ev)
        if decision == "corner":
            out.append({**ev, "type": "tir", "equipe": before, "issue": "arrêt", "cadre": True,
                        "source": "corner (sifflet)", "cage_x_m": L if left_def[before] else 0.0})
        elif decision.startswith("renvoi"):
            out.append({**ev, "type": "tir", "equipe": before, "issue": "hors cadre", "cadre": False,
                        "source": "renvoi (sifflet)", "cage_x_m": L if left_def[before] else 0.0})
        elif decision.startswith("contre-faute"):
            out.append({**ev, "type": "perte/interception", "equipe": before, "issue": "contre-faute",
                        "source": "faute offensive"})
        elif decision.startswith("faute de l'équipe en possession"):
            # avis (130,2 s) : sifflet puis ballon rendu à l'adversaire = perte de balle
            out.append({**ev, "type": "perte/interception", "equipe": before, "issue": "faute (ballon rendu)",
                        "source": "faute (sifflet)"})
    # les arrêts de jeu déduits du seul ballon immobile (et leurs tirs / pertes), doublons d'un sifflet, sont
    # remplacés par la décision lue autour du sifflet. Sans sifflet, un ballon tenu devant la cage reste un
    # arrêt de la gardienne (avis : 294,6 s arrêt sans sifflet ; 109,3 s contre-faute avec sifflet à -0,9 s).
    sif = [e["frame_debut"] for e in out if e.get("type") == "coup de sifflet"]
    stop_sources = ("arrêt du ballon", "ballon tenu par la gardienne", "ballon sorti près de la cage",
                    "corner (ballon dévié derrière la ligne)", "faute offensive")
    out = [e for e in out if not (e.get("source") in stop_sources and e.get("issue") != "but"
                                  and not str(e.get("source", "")).endswith("(sifflet)")
                                  and e.get("type") != "coup de sifflet"
                                  and any(abs(e["frame_debut"] - g) <= 2 * fps for g in sif)
                                  and not (e.get("source") == "faute offensive" and e.get("t_debut_s") in
                                           [x.get("t_debut_s") for x in out if x.get("type") == "coup de sifflet"]))]
    out.sort(key=lambda e: e["frame_debut"])
    return out
