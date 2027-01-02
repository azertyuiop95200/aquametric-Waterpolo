"""Vue unique de la chronologie du match : codage, événements vérifiés et candidats vidéo.

Pur Python (aucune dépendance base de données) pour rester testable seul.
Chaque ligne garde l'étiquette de sa source : « codé » (codage statistique ou fichier
importé), « vérifié » (événement confirmé par une personne) ou « candidat à vérifier »
(détection automatique vidéo/IA non validée). Rien n'est fusionné ni dédoublonné entre
sources : deux lignes proches dans le temps restent deux lignes, c'est à la personne de
trancher. Les lignes sans instant vidéo sont placées après les autres, dans leur ordre.
"""
from __future__ import annotations

import math

MAX_ROWS = 800

SOURCE_CODED = "codé"
SOURCE_VERIFIED = "vérifié"
SOURCE_CANDIDATE = "candidat à vérifier"


def video_clock(seconds, pad=False) -> str:
    """P3-377 : instant vidéo « m:ss » (``pad`` → « mm:ss »), « h:mm:ss » dès une heure (jamais « 65:10 »)."""
    t = max(0, int(seconds or 0))
    if t >= 3600:
        return f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}"
    return f"{t // 60:02d}:{t % 60:02d}" if pad else f"{t // 60}:{t % 60:02d}"


def _second(value):
    try:
        second = float(value)
    except (TypeError, ValueError):
        return None
    # P1-588 : « inf » (instant non borné d'une source externe) faisait planter video_clock (OverflowError) et toute la
    # chronologie ; un instant non fini n'est pas un instant : ligne gardée, rangée « sans instant ».
    return second if math.isfinite(second) and second >= 0 else None


def _action_label(action, source) -> str:
    """Libellé lisible d'une action : types internes (« goal », « unclassified_action_candidate ») traduits."""
    text = str(action or "").strip()
    if not text:
        return "—"
    if source == SOURCE_CODED or " " in text or not text.isascii():
        return text[:1].upper() + text[1:]  # codage / libellé déjà rédigé : seulement la majuscule
    from services.event_labels import event_label
    return event_label(text)


# P2-244 : rôle de la 2ᵉ joueuse codée selon le type (même sens que le rapport statistique).
_SECOND_ROLE = {"tir": "passe déc.", "passe": "vers", "exclusion": "provoquée par", "penalty": "provoqué par"}


def _who(cap, name) -> str:
    cap, name = str(cap or "").strip(), str(name or "").strip()
    if not cap and not name:
        return ""
    return " ".join(x for x in (f"#{cap}" if cap else "", name) if x)


def _second_player(e: dict) -> str:
    """Passeuse décisive / receveuse / joueuse ayant provoqué la faute, et gardienne d'un tir codé (P2-244).

    Avant, la chronologie unifiée n'affichait que la tireuse : la gardienne d'un arrêt codé seul (« Arrêt » de
    #1 Marie) apparaissait « Tir Rouen — Arrêt » sans personne, et la passe décisive était perdue. Rien n'est déduit :
    seules les colonnes codées sont reprises.
    """
    parts = []
    role = _SECOND_ROLE.get(str(e.get("type") or ""))
    second = _who(e.get("joueur2"), e.get("nom_joueur2"))
    if e.get("type") == "tir" and e.get("situation") == "penalty":
        second = ""  # pas de passe décisive sur un penalty
    if role and second:
        parts.append(f"{role} {second}" + (" (déduite des passes codées)" if e.get("passeuse_deduite") else ""))
    keeper = _who(e.get("gardienne"), e.get("nom_gardienne"))
    if keeper and e.get("type") == "tir":
        parts.append(f"gardienne {keeper}")
    return " · ".join(parts)


def _coded_match_time(e: dict) -> str:
    """P2-1180 : « P5 02:00 » / « PTAB 00:00 » affichés pour une prolongation et un tir au but (le rapport statistique
    dit « Prol. 1 » et la séance n'a pas de chrono) : même libellé que le rapport, séance sans chrono."""
    from analytics.events import period_label
    if str(e.get("periode")) == "TAB":
        return "Tirs au but"
    return f"{period_label(e.get('periode'))} {e.get('chrono')}"


def _fr_s(value) -> str:
    return f"{float(value):.1f}".replace(".", ",")


def _board_placed(e: dict, readings):
    """P2-1479 : {'second','low','high'} d'une ligne codée (période + chrono « MM:SS ») d'après le tableau, sinon None."""
    from analytics.scoreboard_clock import video_second_at
    period, chrono = e.get("periode"), str(e.get("chrono") or "")
    if str(period) == "TAB" or ":" not in chrono:
        return None
    try:
        minutes, seconds = chrono.split(":", 1)
        clock = int(minutes) * 60 + float(seconds)
    except ValueError:
        return None
    return video_second_at(period, clock, readings)


def unified_timeline(coded=None, verified=None, candidates=None, video_actions=None, names=None,
                     max_rows: int = MAX_ROWS, auto_actions=None, board_readings=None) -> dict:
    """Assemble les quatre sources en une chronologie triée par instant vidéo.

    - coded : lignes de `coding_summary()['timeline']` (periode, chrono, equipe, joueur, type, issue, situation, video_s)
    - verified : `snapshot['verified_events']` (second, event_type, player, perspective, source)
    - candidates : `snapshot['automatic']['candidates']` (second, event_type, confidence_label, summary)
    - video_actions : `snapshot['video_actions']['events']` (second, label, side, identity, confidence, counted, clip_url)
    - auto_actions : actions de l'analyse Tracking 3D / Gemini rattachée, déjà alignées
      (`services.tactics_link.timeline_rows` : second|None, action, team, who, detail) — candidates
    - board_readings : lectures fiables du tableau (`scoreboard_clock.usable_readings`) de la vidéo du match, NON périmée.
      P2-1479 : une ligne codée sans instant vidéo (capture d'un lien, fichier de stats sans video_s) est placée au
      premier instant où le tableau affiche sa période et son chrono (`video_second_at`), avec la fenêtre écrite ; la
      ligne garde ses données (rien n'est écrit dans le codage) et le rapprochement reste « à vérifier ».
    """
    names = names or {}
    side_names = {"for": "Équipe", "against": "Adversaire", "unknown": "Équipe non déterminée"}
    rows = []
    for e in coded or []:
        detail = " · ".join(x for x in (e.get("issue_label") or e.get("issue") or "",
                                         (e.get("situation_label") if e.get("situation") else "") or e.get("situation") or "")
                            if x)
        extra = _second_player(e)
        if extra:
            detail = " · ".join(x for x in (detail, extra) if x)
        second = _second(e.get("video_s"))
        if second is None and board_readings:
            placed = _board_placed(e, board_readings)
            if placed:
                second = placed["second"]
                window = (f"vers {_fr_s(placed['low'])} s" if placed["high"] - placed["low"] < 0.5 else
                          f"entre {_fr_s(placed['low'])} et {_fr_s(placed['high'])} s")
                detail = " · ".join(x for x in (detail, f"instant vidéo non codé : situé d'après le chrono lu au tableau "
                                                        f"({window}), à vérifier") if x)
        # P2-2701 : instant du but codé (codé, ou situé d'après le chrono lu au tableau) pour le rapprocher d'un but candidat
        goal_s = (second if e.get("type") == "tir" and e.get("issue") == "but" and e.get("situation") != "tirs_au_but"
                  else None)
        rows.append(dict(second=second, source=SOURCE_CODED, **({"_goal_s": goal_s} if goal_s is not None else {}),
                         action=e.get("type") or "", coded_label=e.get("type_label") or "", team=names.get(e.get("equipe"), e.get("equipe") or ""),
                         who=" · ".join(x for x in (str(e.get("joueur") or ""), str(e.get("nom") or "")) if x),  # P2-230
                         detail=detail,
                         match_time=_coded_match_time(e), url=""))
    for e in verified or []:
        rows.append(dict(second=_second(e.get("second")), source=SOURCE_VERIFIED,
                         action=e.get("event_type") or "", team=side_names.get(e.get("perspective"), ""),
                         who=e.get("player") or "", detail=e.get("note") or "", match_time="", url=""))
    for c in candidates or []:
        label = c.get("confidence_label") or ""
        if label:  # P3-63 : « confiance LOW » brut -> libellé français (« Confiance faible »)
            from services.rating_labels import confidence_label_fr
            label = confidence_label_fr(label)
        # P2-579 : but candidat dont le côté du bandeau est prouvé par les noms lus (P2-578) → équipe de ce côté, avec sa
        # provenance écrite ; le candidat reste « à vérifier ».
        side_team = str(c.get("side_team") or "").strip()
        # P3-2020 : variation de bandeau de part et d'autre d'une fin de période avec saut de la vidéo (début de la
        # période suivante / fin de la précédente non filmés) : la fin de la fenêtre sert au temps de jeu (« entre … et … »).
        ev = c.get("evidence") if isinstance(c.get("evidence"), dict) else {}
        jump_end = _second(ev.get("bracket_end_second")) if ev.get("unfilmed_jump") else None
        # P3-2030 : lectures de fin de période et de début de la suivante à moins d'une seconde l'une de l'autre (captures
        # YouTube successives) : le temps de jeu se lit de chaque côté de la fin de période (`board_period_end`).
        across_end = ev.get("time_precision") == "score_bracket_across_period_end"
        window = None
        etype = str(c.get("event_type") or "")
        # P3-2752 (sonde 715) : fenêtre « variation du score » d'un seul but de ce côté (ex. capture d'une partie arrêtée
        # avant le but codé) : appariée comme un but candidat, une à une, jamais comptée
        if etype.startswith("goal_candidate_") or (etype.startswith("score_change_window_") and ev.get("delta") == 1):
            lo, hi = _second(ev.get("bracket_start_second")), _second(ev.get("bracket_end_second"))
            sec = _second(c.get("second"))
            if sec is not None:
                window = (lo if lo is not None and lo <= sec else sec, hi if hi is not None and hi >= sec else sec)
        rows.append(dict(second=_second(c.get("second")), source=SOURCE_CANDIDATE,
                         **({"_goal_window": window} if window else {}),
                         action=c.get("event_type") or "", team=side_team, who="",
                         detail=" · ".join(x for x in (c.get("summary") or "", (label if label.lower().startswith("confiance") else f"confiance {label.lower()}") if label else "",
                                                       "équipe = côté du bandeau où son nom a été lu" if side_team else "") if x),
                         match_time="", url="", **({"board_jump_end": jump_end} if jump_end is not None else {}),
                         **({"board_period_end": True} if across_end else {})))
    for a in video_actions or []:
        conf = a.get("confidence")
        conf_text = "confiance " + f"{float(conf):.2f}".replace(".", ",") if isinstance(conf, (int, float)) else ""
        if not a.get("counted", True):
            why = ("doublon probable : passage filmé deux fois" if a.get("overlap_twin_key")  # P2-1471
                   else "issues contradictoires" if a.get("conflict") else "confiance faible")
            conf_text = (conf_text + " · " if conf_text else "") + f"non comptée ({why})"
        elif a.get("overlap_repeat"):
            conf_text = (conf_text + " · " if conf_text else "") + "passage filmé deux fois, à vérifier"
        rows.append(dict(second=_second(a.get("second")), source=SOURCE_CANDIDATE,
                         action=a.get("label") or a.get("event_type") or "",
                         team=side_names.get(a.get("side"), ""), who=a.get("identity") or "",
                         detail=conf_text, match_time="", url=a.get("clip_url") or ""))
    for a in auto_actions or []:
        rows.append(dict(second=_second(a.get("second")), source=SOURCE_CANDIDATE, action=a.get("action") or "",
                         team=a.get("team") or "", who=a.get("who") or "", detail=a.get("detail") or "",
                         match_time="", url=""))
    _pair_board_goals(rows)
    timed = sorted((r for r in rows if r["second"] is not None), key=lambda r: r["second"])
    untimed = [r for r in rows if r["second"] is None]
    ordered = timed + untimed
    for r in rows:  # P2-206 : libellé français affiché ; `action` garde la valeur d'origine
        r["action_label"] = r.pop("coded_label", "") or _action_label(r["action"], r["source"])
    counts = {s: sum(1 for r in rows if r["source"] == s) for s in (SOURCE_CODED, SOURCE_VERIFIED, SOURCE_CANDIDATE)}
    # P3-589 : lignes AVEC instant par source, comptées avant la troncature à ``max_rows`` (la liste des candidats à revoir
    # du codage affichait sinon un total plafonné par la chronologie tronquée).
    timed_counts = {s: sum(1 for r in timed if r["source"] == s) for s in counts}
    for r in ordered:
        s = r["second"]
        r["video_time"] = video_clock(s, pad=True) if s is not None else ""
    return dict(rows=ordered[:max_rows], total=len(ordered), truncated=len(ordered) > max_rows,
                counts=counts, timed_counts=timed_counts, untimed=len(untimed),
                sources=sum(1 for v in counts.values() if v))


PAIR_MARGIN_S = 20.0  # même marge que le contrôle des buts codés avec le tableau (scoreboard_clock.GOAL_MARGIN_S)


def _pair_board_goals(rows) -> None:
    """P2-2701 (lacune 709) : but candidat du bandeau (fenêtre du changement de score) et but codé AVEC instant vidéo à moins
    de 20 s de cette fenêtre, de la même équipe (ou équipe du candidat inconnue), en correspondance UNE À UNE : les deux
    lignes restent séparées (rien n'est fusionné ni compté de plus), chacune dit « même but probable » que l'autre, à
    confirmer. Plusieurs buts codés proches d'un candidat (ou l'inverse) : rien n'est dit. Clés internes retirées."""
    goals = [r for r in rows if "_goal_s" in r]
    cands = [r for r in rows if "_goal_window" in r]
    near = {}
    for ci, c in enumerate(cands):
        lo, hi = c["_goal_window"]
        near[ci] = [gi for gi, g in enumerate(goals)
                    if lo - PAIR_MARGIN_S <= g["_goal_s"] <= hi + PAIR_MARGIN_S and (not c.get("team") or c["team"].casefold() == str(g.get("team") or "").casefold())]
    for ci, gis in near.items():
        if len(gis) != 1 or sum(1 for v in near.values() if gis[0] in v) != 1:
            continue
        c, g = cands[ci], goals[gis[0]]
        placed = "situé d'après le chrono lu" in (g.get("detail") or "")
        g_at = (f"{g.get('match_time') or ''}, " + ("situé vers " if placed else "")
                + f"{video_clock(g['_goal_s'])} de vidéo" + (" d'après son chrono" if placed else "")).strip(", ")
        lo, hi = c["_goal_window"]
        c_at = (f"vers {video_clock(lo)}" if hi - lo < 1 else f"entre {video_clock(lo)} et {video_clock(hi)}") + " de vidéo"
        c["detail"] = " · ".join(x for x in (c.get("detail"), f"même but probable que le but codé de {g.get('team') or '?'} "
                                             f"({g_at}) : lignes gardées séparées, à confirmer") if x)
        g["detail"] = " · ".join(x for x in (g.get("detail"), f"changement de score lu au bandeau {c_at} : même but probable, "
                                             "à confirmer") if x)
    for r in rows:
        r.pop("_goal_s", None)
        r.pop("_goal_window", None)


def review_candidates(timeline: dict | None, team_a: str = "", team_b: str = "", max_rows: int = 300) -> dict:
    """Candidats à vérifier PLACÉS sur la vidéo du match, pour la page de codage (P2-30).

    Ne garde que les lignes « candidat à vérifier » qui ont un instant vidéo (les non alignées ne peuvent pas être
    revues à l'image). Ajoute deux indices de pré-sélection pour la personne qui code — jamais un événement :
    ``side`` = "A"/"B" seulement si l'équipe est nommée sans ambiguïté (nom exact du match, ou Équipe/Adversaire des
    actions vidéo) ; ``cap`` = numéro de bonnet seulement s'il est un entier de 1 à 99. Sinon vide.
    """
    def norm(value):
        return " ".join(str(value or "").split()).casefold()

    a, b = norm(team_a), norm(team_b)
    side_of = {norm("Équipe"): "A", norm("Adversaire"): "B"}
    if a and a != b:
        side_of[a] = "A"
    if b and a != b:
        side_of[b] = "B"
    rows = [r for r in (timeline or {}).get("rows") or []
            if r.get("source") == SOURCE_CANDIDATE and r.get("second") is not None]
    out = []
    for r in rows[:max_rows]:
        who = str(r.get("who") or "").strip().lstrip("#").strip()
        cap = who if who.isdecimal() and 1 <= int(who) <= 99 else ""
        out.append(dict(second=r["second"], video_time=r.get("video_time") or "", action=r.get("action") or "",
                        action_label=r.get("action_label") or r.get("action") or "",
                        team=r.get("team") or "", who=r.get("who") or "", detail=r.get("detail") or "",
                        side=side_of.get(norm(r.get("team")), ""), cap=cap))
    # P3-589 : total réel des candidats placés, même si la chronologie reçue est déjà tronquée.
    total = max(len(rows), int(((timeline or {}).get("timed_counts") or {}).get(SOURCE_CANDIDATE) or 0))
    return dict(rows=out, total=total, truncated=total > len(out))
