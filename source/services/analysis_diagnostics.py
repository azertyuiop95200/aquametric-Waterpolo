"""User-visible outcomes derived from saved evidence, including legacy reports."""
import re

from services.autonomous_engine import (PERIOD_END_GAP_TOLERANCE_S, UNFILMED_GAP_TOLERANCE_S, _clock, _clocks_agree, _stable_score, _status_blocked, _status_kind,
                                       _valid_score_rows, impossible_early_readings, period_end_gaps, unfilmed_gaps)


def scoreboard_sides(observations: list, team_names=None, *, min_readings: int = 3) -> dict | None:
    """P2-577 : côté du bandeau de chaque équipe, PROUVÉ par les noms lus sur le bandeau.

    ``team_names`` = ((noms de l'équipe suivie…), (noms de l'adversaire…)) ; le premier nom de chaque côté sert de
    libellé. Retenu seulement si, sur les lectures où un score a été reconnu en jeu (confiance ≥ 65 %), les deux équipes
    sont reconnues par leur nom au moins ``min_readings`` fois, TOUJOURS dans le même ordre (une seule lecture dans
    l'ordre inverse → rien n'est dit). Sinon None : l'ordre gauche/droite reste « équipes à confirmer »."""
    if not team_names or len(team_names) != 2:
        return None
    from services.scoreboard_ocr import _matches_team, broadcast_side_aliases
    own_names, opp_names = ([n for n in ([s] if isinstance(s, str) else (s or [])) if (n or "").strip()]
                            for s in team_names)
    if not own_names or not opp_names:
        return None
    own, opp = broadcast_side_aliases(own_names, opp_names)  # P1-1341 : « GRA » / « LIL » aussi
    if not own or not opp or own & opp:
        return None
    orders: list = []
    example = None
    for row in _valid_score_rows(observations or []):
        if _status_kind(row) in {"replay", "break"} or float(row.get("ocr_confidence") or 0) < .65:
            continue
        text = str(row.get("raw_text") or row.get("normalized_text") or "")
        # P1-1388 : RapidOCR (moteur en ligne) colle le score aux noms (« GRANVILLE2-1LILLE ») : coupé aussi entre
        # lettres et chiffres, sinon aucun nom n'était jamais reconnu et les côtés restaient « équipes à confirmer ».
        tokens = [t for t in re.split(r"[^\w]+|(?<=\d)(?=[^\W\d_])|(?<=[^\W\d_])(?=\d)", text) if t]
        own_hits = [i for i, t in enumerate(tokens) if _matches_team(t, own)]
        opp_hits = [i for i, t in enumerate(tokens) if _matches_team(t, opp)]
        if not own_hits or not opp_hits or set(own_hits) & set(opp_hits):
            continue
        if max(own_hits) < min(opp_hits):
            orders.append("own_left")
        elif max(opp_hits) < min(own_hits):
            orders.append("own_right")
        else:
            orders.append("mixed")
        example = example or text.strip()
    if len(orders) < min_readings or len(set(orders)) != 1 or orders[0] == "mixed":
        return None
    own_label, opp_label = own_names[0].strip(), opp_names[0].strip()
    left, right = (own_label, opp_label) if orders[0] == "own_left" else (opp_label, own_label)
    return {"left": left, "right": right, "own_side": "left" if orders[0] == "own_left" else "right",
            "readings": len(orders), "example": example}


def coded_team_side(names: dict | None, ocr: dict | None) -> str | None:
    """P2-577 : côté du bandeau (« left » / « right ») de l'équipe A du codage, quand le dernier score relu porte les
    équipes lues sur le bandeau (``left_team`` / ``right_team``) et que les noms A / B s'y reconnaissent sans ambiguïté."""
    if not names or not ocr or not ocr.get("left_team") or not ocr.get("right_team"):
        return None
    from services.scoreboard_ocr import _side_aliases
    a, b = _side_aliases(str(names.get("A") or "")), _side_aliases(str(names.get("B") or ""))
    left, right = _side_aliases(str(ocr["left_team"])), _side_aliases(str(ocr["right_team"]))
    if (a & left) and (b & right) and not (a & right) and not (b & left):
        return "left"
    if (a & right) and (b & left) and not (a & left) and not (b & right):
        return "right"
    return None


SIDED_CANDIDATE_PREFIXES = ("goal_candidate_", "score_change_window_", "shootout_goal_candidate_")


def label_candidate_sides(candidates: list, sides: dict | None) -> list:
    """P2-578 : candidats lus au tableau (« … — gauche / droite du bandeau ») complétés par le NOM de l'équipe de ce
    côté (``side_team``), seulement quand ``scoreboard_sides`` a prouvé les côtés par les noms lus. Le candidat reste
    « à vérifier » : seul le côté du bandeau est relié à une équipe. Nouvelles copies, la liste source n'est pas modifiée."""
    if not sides or not sides.get("left") or not sides.get("right"):
        return list(candidates or [])
    out = []
    for c in candidates or []:
        kind = str((c or {}).get("event_type") or "") if isinstance(c, dict) else ""
        if kind.startswith(SIDED_CANDIDATE_PREFIXES) and kind.endswith(("_home", "_away")):
            c = dict(c, side_team=sides["left"] if kind.endswith("_home") else sides["right"])
        out.append(c)
    return out


def unset_length_txt(default_setting: bool, goal: str = "l’affirmer") -> str:
    """P2-2180 (sonde 658) : raison pour laquelle la durée de période est seulement supposée. Sans réglage : « durée de
    période non réglée, supposée ; la régler dans « Coder le match » pour l’affirmer ». Réglage 4 × 8:00 enregistré
    (sélecteur par défaut de la page de codage, P2-1262) mais qu'aucun chrono lu au-delà de 7:00 ne confirme : la phrase
    « non réglée … la régler » était fausse pour l'utilisatrice qui avait choisi 8 min (et le réglage ne changeait rien)."""
    if default_setting:
        return ("durée de période de 8:00 non confirmée : réglage par défaut de « Coder le match », aucun chrono lu au "
                "tableau au-delà de 7:00")
    return f"durée de période non réglée, supposée ; la régler dans « Coder le match » pour {goal}"


def analysis_diagnostics(automatic: dict, verified_events: list, team_names=None, period_s: int | None = None,
                         uncaptured_after: dict | None = None, uncaptured_middle: dict | None = None,
                         short_parts: list | None = None, capture_start: dict | None = None,
                         period_default_unconfirmed: bool = False, file_parts: list | None = None) -> dict:
    observations = automatic.get("observations") or []
    candidates = automatic.get("candidates") or []
    summary = automatic.get("summary") or {}
    link_parts = link_part_offsets(automatic)  # P2-2520 : instants de la chronologie d'un match en plusieurs liens
    # Do not equate a DB row, playback completion or a visual peak with a
    # measured sporting event. Historical 'complete' reports need this too.
    scores = _valid_score_rows(observations)
    # P1-309 : lectures OCR du bandeau où un score a réellement été reconnu (les autres : texte illisible, chrono…).
    score_readings = len(scores)
    # P1-1457 : lectures Q1 au score impossible à ce moment du match (0 lu 6 dès 7:57) : jamais retenues comme score.
    impossible = impossible_early_readings(observations)
    rejected = {(float(r.get("second", 0) or 0), r.get("roi_name"), r["home_score"], r["away_score"]) for r in impossible}
    in_play = [r for r in scores if _status_kind(r) not in {"replay", "break"}
               and (float(r.get("second", 0) or 0), r.get("roi_name"), r["home_score"], r["away_score"]) not in rejected]
    scores = [r for r in in_play if float(r.get("ocr_confidence") or 0) >= .65]
    latest = None
    # P2-1453 : une lecture sûre (≥ 65 %) déjà précédée d'une lecture en jeu du MÊME score, même moins sûre, est retenue
    # (bandeau 1–1 relu à 61 %, 63 % puis 77 % en fin de vidéo : « Dernier score relu : 1–0 », la lecture sûre 1–1 citée
    # nulle part, alors que le but 1–0 → 1–1 était listé). Une lecture sûre isolée reste non retenue.
    for row in scores:
        pair = (row["home_score"], row["away_score"])
        if any((old["home_score"], old["away_score"]) == pair
               and float(old["second"]) < float(row["second"])
               for old in in_play):
            latest = {"left": pair[0], "right": pair[1], "second": row["second"]}
    # P2-1493 : instants des lectures sûres (≥ 65 %) du dernier score retenu, relu sans interruption (aucune lecture sûre
    # d'un autre score entre elles) jusqu'à la dernière : le contrôle tableau / codage P2-1490 peut prendre l'une d'elles
    # quand un but est codé tout près de la dernière lecture (sinon indécidable). Les plus récentes d'abord.
    latest_same = []
    if latest:
        pair = (latest["left"], latest["right"])
        for row in sorted(scores, key=lambda r: float(r.get("second") or 0), reverse=True):
            if float(row.get("second") or 0) > float(latest["second"]):
                continue
            if (row["home_score"], row["away_score"]) != pair:
                break
            latest_same.append(float(row.get("second") or 0))
    # P2-544 : lectures en jeu PLUS RÉCENTES que le dernier score retenu, sous le seuil de 65 %, mais relues au moins deux
    # fois à l'identique (bandeau 3–2 relu 4 fois à 54–64 % → seul « 2–2 » était affiché, sans mention). Jamais retenues
    # comme score : signalées « moins sûres, à vérifier ».
    later_uncertain = None
    sides = scoreboard_sides(observations, team_names)
    if latest and sides:
        latest["left_team"], latest["right_team"] = sides["left"], sides["right"]  # P2-577
    after = float(latest["second"]) if latest else -1.0
    weak = [r for r in _valid_score_rows(observations)
            if _status_kind(r) not in {"replay", "break"} and float(r.get("second") or 0) > after
            and float(r.get("ocr_confidence") or 0) < .65]
    pairs: dict = {}
    for row in weak:
        pair = (int(row["home_score"]), int(row["away_score"]))
        info = pairs.setdefault(pair, {"left": pair[0], "right": pair[1], "count": 0, "second": 0.0,
                                       "first": float(row["second"])})
        info["count"] += 1
        info["second"] = max(info["second"], float(row["second"]))
        info["first"] = min(info["first"], float(row["second"]))
    # P2-1258 : lectures plus récentes, moins sûres, du MÊME score que le dernier retenu : la page disait « 3–2 à 17,0 s »
    # alors que le bandeau était relu identique jusqu'à 39,8 s (confiance < 65 %), comme si la suite n'avait pas été lue.
    if latest:
        same = pairs.get((int(latest["left"]), int(latest["right"])))
        if same and same["second"] > float(latest["second"]):
            latest["weak_same_count"], latest["weak_same_until"] = same["count"], same["second"]
    repeated = [v for k, v in pairs.items() if v["count"] >= 2 and (not latest or k != (latest["left"], latest["right"]))]
    if repeated:
        later_uncertain = max(repeated, key=lambda v: v["second"])
    # P2-1280 : sonde bandeau clair « GRA 3 : 1 LIL » sous H.264 : 3–1 relu 4 fois (32–58 s, le but candidat confirmé
    # 2–1 → 3–1) puis 33–2 relu 4 fois (64–87 s, erreur de lecture) : seul « 33–2 » était cité, le 3–1 plausible jamais.
    # Tous les scores moins sûrs relus au moins deux fois, dans l'ordre de la vidéo ; aucun n'est retenu.
    later_uncertain_all = sorted((dict(r) for r in repeated), key=lambda v: (v["first"], v["second"]))
    # P2-1240 : score lu (« 1 lecture du score ») mais ni retenu (relu ≥ 2 fois à ≥ 65 %) ni signalé « moins sûr » (relu
    # ≥ 2 fois sous 65 %) : la page annonçait la lecture sans jamais dire laquelle. Lecture en jeu la plus récente,
    # montrée « non retenue, à vérifier » ; jamais utilisée comme score.
    unretained = None
    if not latest and not later_uncertain:
        live = [r for r in _valid_score_rows(observations) if _status_kind(r) not in {"replay", "break"}]
        if live:
            row = max(live, key=lambda r: float(r.get("second") or 0))
            pair = (int(row["home_score"]), int(row["away_score"]))
            conf = row.get("ocr_confidence")
            unretained = {"left": pair[0], "right": pair[1], "second": float(row.get("second") or 0),
                          "confidence": None if conf is None else float(conf),
                          "count": sum((int(r["home_score"]), int(r["away_score"])) == pair for r in live)}
    shootout = _shootout_read(candidates)
    reason = summary.get("ocr_reason") or ("scoreboard_unreadable" if not observations else "")
    messages = {
        "ocr_unavailable": "Le moteur de lecture du score est indisponible sur le serveur.",
        "no_scoreboard_regions": "Aucune zone de tableau de score n’a été localisée.",
        "no_frames": "Aucune image de capture exploitable n’est disponible.",
        "scoreboard_unreadable": "Aucune lecture exploitable du score n’a été enregistrée.",
    }
    missing = missing_periods(candidates)
    if not any(c.get("event_type") == "period_change_candidate" for c in candidates or []):
        missing = sorted(set(missing) | set(video_start_unfilmed(observations)))  # P2-1458
    # P1-1611 : période lue au tableau (au moins deux lectures de suite, hors relectures et périodes isolées) jamais dite
    # absente : agrégat de parties dont seule la jonction porte un changement de période (« Q2 → Q3 » à la jonction, Q1
    # lue dans la partie 1) faisait dire « Période Q1 absente de la vidéo » alors que la partie 1 la montre.
    seen = periods_read(observations)
    missing = [q for q in missing if q not in seen]
    message = messages.get(reason, "Résultats partiels : la couverture exhaustive du match n’est pas établie.")
    lead = video_start_unread_lead(observations, period_s)
    files_lead = None if lead else video_start_unread_files(observations, file_parts)  # P1-2310
    lead_unread = [q for q in missing if (lead or files_lead) and q < (lead or files_lead)["period"]]
    unread = [q for q in missing if q in unread_periods(candidates) and q not in lead_unread]
    if lead_unread and files_lead:
        # P1-2310 : fichiers importés avant celui de la première lecture, sans aucune lecture du tableau.
        n, fl = len(lead_unread), files_lead
        names = ", ".join(f"{f['index']} ({f['name']}, {_mmss(f['duration'])})" if f.get("name")
                          else f"{f['index']} ({_mmss(f['duration'])})" for f in fl["files"])
        clock = f" {_mmss(fl['clock'])}" if fl.get("clock") is not None else ""
        message += (f" {'Période' if n < 2 else 'Périodes'} {', '.join(f'Q{q}' for q in lead_unread)} jamais "
                    f"lue{'s' if n > 1 else ''} au tableau de score : {'le fichier' if len(fl['files']) < 2 else 'les fichiers'} "
                    f"{names}, avant celui de la première lecture (Q{fl['period']}{clock} à {_sec_fr(fl['second'])}), "
                    f"{'n’a' if len(fl['files']) < 2 else 'n’ont'} aucune lecture du tableau — "
                    f"{'cette période peut y être filmée' if n < 2 else 'ces périodes peuvent y être filmées'} (tableau "
                    "absent, masqué ou illisible) : aucune action n’en est comptée d’après le tableau, passage à vérifier.")
    elif lead_unread:
        # P1-2300 : vidéo avant la première lecture du tableau, plus longue que le jeu écoulé dans la période lue.
        n = len(lead_unread)
        clock = f" {_mmss(lead['clock'])}" if lead.get("clock") is not None else ""
        message += (f" {'Période' if n < 2 else 'Périodes'} {', '.join(f'Q{q}' for q in lead_unread)} jamais "
                    f"lue{'s' if n > 1 else ''} au tableau de score : {_mmss(lead['second'])} de vidéo avant la première "
                    f"lecture (Q{lead['period']}{clock} à {_sec_fr(lead['second'])}), plus que le jeu déjà écoulé dans "
                    f"Q{lead['period']} — {'cette période peut y être filmée' if n < 2 else 'ces périodes peuvent y être filmées'} "
                    "(tableau absent, masqué ou illisible, ou pause filmée) : aucune action n’en est comptée d’après le "
                    "tableau, passage à vérifier.")
    if unread:
        # P1-834 : la vidéo continue pendant ce passage : « absente de la vidéo » serait affirmé sans preuve.
        message += (f" {'Période' if len(unread) < 2 else 'Périodes'} {', '.join(f'Q{q}' for q in unread)} jamais "
                    f"lue{'s' if len(unread) > 1 else ''} au tableau de score, alors que la vidéo continue (tableau illisible ou "
                    f"masqué, ou période non filmée) : aucune action de {'cette période' if len(unread) < 2 else 'ces périodes'} "
                    "n’est comptée, passage à vérifier.")
    unread = sorted(unread + lead_unread)
    absent, all_missing = [q for q in missing if q not in unread], missing
    missing = absent
    if missing:
        # Passage 188 : une période jamais filmée (fichiers Q1 + Q3, vidéo commencée en Q3…) se voit en tête du
        # rapport, pas seulement dans le candidat de changement de période.
        message += (f" {'Période' if len(missing) < 2 else 'Périodes'} {', '.join(f'Q{q}' for q in missing)} "
                    f"absente{'s' if len(missing) > 1 else ''} de la vidéo : aucune action de "
                    f"{'cette période' if len(missing) < 2 else 'ces périodes'} n’est comptée.")
    # P2-569 : morceaux du match absents DANS une période filmée (fichiers / parties qui ne se suivent pas, coupure de
    # diffusion ou de capture), même sans changement de score.
    gaps = sorted(unfilmed_gaps(observations) + period_end_gaps(observations, period_s=period_s), key=lambda g: g["second_before"])
    for g in gaps:
        if g.get("kind") == "period_end":  # P2-1260
            g["label"] = (f"fin de Q{g['period']} : dernier chrono lu {_mmss(g['clock_before'])} à {_sec_fr(g['second_before'])}, "
                          f"puis Q{g['period'] + 1} dès {_sec_fr(g['second_after'])} de la vidéo, au moins "
                          f"{int(round(float(g['missing_play_s'])))} s de jeu absentes"
                          + _next_start_maybe_missing(g, period_s))
            continue
        if g.get("kind") == "period_start":  # P2-1261
            g["label"] = (f"début de Q{g['period'] + 1} : premier chrono lu {_mmss(g['clock_after'])} à "
                          f"{_sec_fr(g['second_after'])} de la vidéo (période réglée à {_mmss(g['period_length_s'])}), au moins "
                          f"{int(round(float(g['missing_play_s'])))} s de jeu absentes")
            continue
        if g.get("kind") == "period_junction":  # P2-1261 : un seul morceau, vidéo écoulée comptée une fois
            # P2-1531 : dernière lecture de Qp à 0:00 : la fin de Qp est filmée, seul le début de Qp+1 manque
            # P2-2580 (sonde 698 : 3 fichiers, « Q3.mp4 » ouvert sur Q3 7:00, lu 6:57 3 s plus tard) : le reste de Qp+1 (ou de
            # Qp) tient dans la vidéo écoulée entre les deux lectures (marge des jonctions) : seul l'autre bout est nommé.
            elapsed = float(g.get("video_elapsed_s") or 0)
            end_left = float(g['clock_before'])
            start_left = (float(g['period_length_s']) - float(g['clock_after'])
                          if g.get('period_length_s') is not None and g.get('clock_after') is not None else None)
            end_named = end_left > 1 and end_left - elapsed > PERIOD_END_GAP_TOLERANCE_S
            start_named = start_left is None or start_left - elapsed > PERIOD_END_GAP_TOLERANCE_S
            if end_left <= 1 or (start_named and not end_named):
                edge = f"début de Q{g['period'] + 1}"
            elif end_named and not start_named:
                edge = f"fin de Q{g['period']}"
            else:
                edge = f"fin de Q{g['period']} et début de Q{g['period'] + 1}"
            g["label"] = (f"{edge} : dernier chrono lu "
                          f"{_mmss(g['clock_before'])} à {_sec_fr(g['second_before'])}, puis Q{g['period'] + 1} lu "
                          f"{_mmss(g['clock_after'])} dès {_sec_fr(g['second_after'])} de la vidéo (période réglée à "
                          f"{_mmss(g['period_length_s'])}), au moins {int(round(float(g['missing_play_s'])))} s de jeu absentes")
            continue
        g["label"] = (f"Q{g['period']} : chrono {_mmss(g['clock_before'])} → {_mmss(g['clock_after'])} entre "
                      f"{_sec_fr(g['second_before'])} et {_sec_fr(g['second_after'])} de la vidéo, environ "
                      f"{int(round(float(g['missing_play_s'])))} s de jeu absentes")
    for g in gaps:  # P2-2550 : morceau absent situé au passage d'un fichier importé au suivant (vidéo assemblée)
        switch = file_switch_between(g.get("second_before"), g.get("second_after"), file_parts)
        if switch and g.get("label"):
            g["file_switch"] = switch
            g["label"] = _with_file_switch(g["label"], switch)
    if len(link_parts or []) > 1:
        # P2-2582 (sonde 698 : lien YouTube en 2 parties, durée réglée) : « dès 90,0 s de la vidéo » = instant de la
        # chronologie du match (il n'y a pas une vidéo), et le morceau est au passage d'un lien au suivant.
        for g in gaps:
            if not g.get("label"):
                continue
            g["label"] = g["label"].replace(" de la vidéo", " de la chronologie du match")
            sw = link_switch_between(g.get("second_before"), g.get("second_after"), link_parts)
            if sw:
                g["link_switch"] = sw
                g["label"] = _with_file_switch(g["label"], sw)
    if gaps:
        total = int(round(sum(float(g["missing_play_s"]) for g in gaps)))
        # P2-1264 : un morceau en fin / début de période (P2-1260 / P2-1261) n'est pas « à l'intérieur des périodes ».
        at_change = sum(1 for g in gaps if str(g.get("kind") or "").startswith("period_"))
        where = ("à l’intérieur des périodes filmées" if not at_change else
                 "aux changements de période" if at_change == len(gaps) else
                 "à l’intérieur des périodes filmées ou à leurs changements")
        message += (f" {len(gaps)} morceau{'x' if len(gaps) > 1 else ''} de jeu absent{'s' if len(gaps) > 1 else ''} "
                    f"de la vidéo {where} "
                    # P3-1990 : en fin / début de période, la quantité est une borne (chrono − vidéo écoulée entre les deux
                    # lectures), pas un temps au chrono (« 0:30 au chrono, au moins 27 s non filmées », P3-1980).
                    f"({f'au moins {total} s de jeu absentes' if at_change else f'environ {total} s de jeu au chrono'}) : "
                    "aucune action de ces moments n’est vue.")
    middle = uncaptured_middle_parts(observations, (uncaptured_middle or {}).get("captured"),
                                     (uncaptured_middle or {}).get("missing"), period_s)
    for m in middle:  # P3-1613
        message += " " + m["label"]
    short = short_captured_parts(observations, short_parts, period_s,
                                 known_from=[g.get("second_before") for g in gaps or [] if isinstance(g, dict)])
    for m in short:  # P2-1731
        message += " " + m["label"]
    if impossible:
        first = impossible[0]
        clock = _clock(first)
        message += (f" {len(impossible)} lecture{'s' if len(impossible) > 1 else ''} du tableau écartée{'s' if len(impossible) > 1 else ''} "
                    f"(score impossible à ce moment du match : « {first['home_score']} - {first['away_score']} » en Q1 "
                    f"{_mmss(clock) if clock is not None else ''} à {_sec_fr(first.get('second') or 0)}"
                    + (f", jusqu'à {_sec_fr(impossible[-1].get('second') or 0)}" if len(impossible) > 1 else "")
                    + ") : chiffre probablement mal lu (0 barré ou pointé lu 6 ou 8 ?), à vérifier sur la vidéo.")
    # P2-1455 : vidéo arrêtée en Q2 à 7:31 (sonde du passage 541) : seul le trou de la fin de Q1 était signalé ; la fin
    # de Q2, Q3 et Q4 non filmées n'étaient dites nulle part (« pas nécessairement le score final », sans la raison).
    origin = float((capture_start or {}).get("second") or 0)
    start = video_start_in_period(observations, period_s, origin)
    if start and start.get("period_floor") and not origin:
        # P3-2192 : durée non réglée (ou 8:00 par défaut non confirmé), début borné par un chrono lu plus loin (Q2 5:00) :
        # la page Statistiques ne disait que la borne basse ; quantité sous l'hypothèse de 8:00 de la page, pour l'en-tête.
        offset = max(0.0, float(start.get("second") or 0))
        assumed = 480 - int(start["clock"]) - offset
        if int(start["clock"]) < 480 and assumed - float(start["missing_play_s"]) >= 1:
            start["missing_if_default_s"] = round(assumed, 1)
            if period_default_unconfirmed:
                start["defaut_non_confirme"] = True
    if start and origin:
        start["capture_start"] = dict(capture_start)
    if start and origin:  # P2-1920 : capture du lien commencée au curseur : début pas encore capturé, pas « non filmé »
        message += capture_start_sentence(start, capture_start)
    elif start:  # P2-1469 : vidéo commencée à Q1 5:30 (0–0) : le début de Q1 non filmé n'était dit nulle part
        message += (f" Vidéo commencée en cours de Q{start['period']} (première lecture du tableau : Q{start['period']} "
                    f"{_mmss(start['clock'])} à {place_fr(start['second'], link_parts)}, "
                    + (f"période d'au moins {_mmss(start['period_length_s'])} : chrono lu à Q{start['period_floor']['period']} "
                       f"{_mmss(start['period_floor']['clock'])} à {_sec_fr(start['period_floor']['second'])}"
                       if start.get("period_floor") else f"période réglée à {_mmss(start['period_length_s'])}")
                    + f") : début de Q{start['period']} non filmé, au moins "
                    f"{int(round(start['missing_play_s']))} s de jeu ; aucune action de ces moments n’est vue.")
    # P2-1880 : vidéo (ou capture du lien) commencée à Q1 3:00, durée de période non réglée : rien ne le disait (P2-1469
    # exige une durée réglée), alors que le début de Q2 « peut-être absent » l'était (P2-1524, même hypothèse de 8:00).
    assumed_start = assumed_video_start(observations, period_s, origin_s=origin) if not start else None
    if assumed_start and period_default_unconfirmed:
        assumed_start["defaut_non_confirme"] = True  # P2-2180
    if assumed_start and _unread_files_alt(assumed_start, files_lead):  # P1-2312 : pour l'en-tête de la page Statistiques
        assumed_start["unread_files"] = {"files": [int(f["index"]) for f in files_lead["files"]],
                                         "q1": int(assumed_start["period"]) == 1,
                                         "missing_if_earlier_s": _unread_files_alt_s(assumed_start, files_lead)}
    if assumed_start and origin:
        assumed_start["capture_start"] = dict(capture_start)
        message += capture_start_sentence(assumed_start, capture_start)
    elif assumed_start and assumed_start.get("sure"):
        # P3-1960 (sonde 636) : capture commencée à Q1 1:30 : « peut-être absent » alors qu'aucune période ne dure 1:30.
        q = assumed_start["period"]
        message += (f" Début de Q{q} absent de la vidéo : première lecture du tableau Q{q} "
                    f"{_mmss(assumed_start['clock'])} à {place_fr(assumed_start['second'], link_parts)}, alors qu'une "
                    f"période dure au moins {_mmss(SHORTEST_PERIOD_S)} : au moins {_mmss(assumed_start['sure_missing_s'])} "
                    f"de jeu non filmées, {_mmss(assumed_start['missing_play_s'])} si les périodes durent "
                    f"{_mmss(assumed_start['period_length_s'])} "
                    f"({unset_length_txt(period_default_unconfirmed, 'mesurer ce manque')}) ; "
                    "aucune action de ces moments n’est vue.")
    elif assumed_start:
        q = assumed_start["period"]
        message += (f" Début de Q{q} peut-être absent de la vidéo : première lecture du tableau Q{q} "
                    f"{_mmss(assumed_start['clock'])} à {place_fr(assumed_start['second'], link_parts)} : "
                    f"{'au moins ' if _unread_files_alt(assumed_start, files_lead) else ''}"
                    f"{_mmss(assumed_start['missing_play_s'])} de jeu non filmées si les périodes durent "
                    f"{_mmss(assumed_start['period_length_s'])} ({unset_length_txt(period_default_unconfirmed)})"
                    f"{_unread_files_alt(assumed_start, files_lead)} ; aucune action de ces moments n’est vue.")
    # P2-1524 : 2ᵉ fichier commencé en cours de Q2 (Q2 5:56 juste après Q1 0:00), durée de période non réglée : le
    # rapport d'analyse n'en disait rien (P2-1261 : durée réglée seulement) alors que la page Statistiques le dit sous
    # l'hypothèse de 8:00 (P2-1522). Dit ici avec la même hypothèse, jamais affirmé.
    assumed = []
    if period_s is None:
        from analytics.cli import assumed_period_starts
        assumed = assumed_period_starts(observations, None, 480, known=gaps, any_period=True)
        for g in assumed:
            q, before, after = g["period"] + 1, g["score_before"], g["score_after"]
            g["missing_play_s"] = g["assumed_length"] - g["clock_after"]
            if period_default_unconfirmed:
                g["defaut_non_confirme"] = True  # P2-2180
            # P3-2031 (sonde 643) : Q2 lue dès 1:30 juste après la fin de Q1 : aucune période ne dure 1:30 (P3-1960) ; le
            # début de Q2 manque forcément, seule la quantité reste supposée (comme le début de Q1 dans le même rapport).
            jump = _jump_txt(q, observations, link_parts, file_parts)
            switch = _period_file_switch(q, _period_rows(observations), file_parts)
            if switch:
                g["file_switch"] = switch  # P2-2554 : repris par les contrôles du score (page Statistiques)
            if g["clock_after"] + UNFILMED_GAP_TOLERANCE_S <= SHORTEST_PERIOD_S:
                g["sure"] = True
                g["sure_missing_s"] = int(SHORTEST_PERIOD_S - g["clock_after"])
                head = (f" Début de Q{q} absent de la vidéo : Q{q - 1} lue jusqu'à sa fin, puis Q{q} lue dès "
                        f"{_mmss(g['clock_after'])} ({jump}), alors qu'une période dure au moins "
                        f"{_mmss(SHORTEST_PERIOD_S)} : au moins {_mmss(g['sure_missing_s'])} de jeu non filmées, "
                        f"{_mmss(g['missing_play_s'])} si les périodes durent {_mmss(g['assumed_length'])} "
                        f"({unset_length_txt(period_default_unconfirmed, 'mesurer ce manque')}) ; ")
            else:
                head = (f" Début de Q{q} peut-être absent de la vidéo : Q{q - 1} lue jusqu'à sa fin, puis Q{q} lue "
                        f"dès {_mmss(g['clock_after'])} ({jump}) : {_mmss(g['missing_play_s'])} de jeu non "
                        f"filmées si les périodes durent {_mmss(g['assumed_length'])} "
                        f"({unset_length_txt(period_default_unconfirmed)}) ; ")
            message += (head
                        + (f"score lu inchangé ({before[0]}–{before[1]}) avant et après."
                           if before == after else
                           f"score lu {before[0]}–{before[1]} avant, {after[0]}–{after[1]} après : but(s) dans ce "
                           "morceau, aucune action de ces moments n’est vue."))
    end = video_end_unfilmed(observations)
    if end and uncaptured_after and uncaptured_after.get("parts"):
        # P2-1612 : match en plusieurs liens YouTube dont les DERNIÈRES parties ne sont pas encore capturées : la fin du
        # match n'est pas « non filmée » (elle est sans doute dans ces liens), elle n'est pas encore mesurée.
        later, waiting = end["later_periods"], [int(n) for n in uncaptured_after["parts"]]
        at = f"Q{end['period']} {_mmss(end['clock'])}" if end["clock"] is not None else f"Q{end['period']}"
        rest = (", ".join(f"Q{q}" for q in later) if end["clock"] == 0
                else f"fin de Q{end['period']}" + (f" et {', '.join(f'Q{q}' for q in later)}" if later else ""))
        end["uncaptured_parts"] = waiting
        message += (f" Captures arrêtées à la partie {int(uncaptured_after.get('last_captured') or 0)} du lien (dernière "
                    f"lecture du tableau : {at}, à {_sec_fr(end['second'])} de la chronologie du match) : {rest} pas encore "
                    f"mesuré{'es' if (end['clock'] == 0 and len(later) > 1) or (end['clock'] != 0 and later) else 'e'} — "
                    f"{'partie' if len(waiting) < 2 else 'parties'} {', '.join(str(n) for n in waiting)} du lien "
                    f"pas encore capturée{'s' if len(waiting) > 1 else ''} : {'les' if len(waiting) > 1 else 'la'} capturer pour mesurer la fin du match ; aucune action de ces moments n’est vue, le score final n’est pas lu.")
    elif end and _short_last_part(end, short):
        # P3-1733 : la dernière lecture tombe dans une partie du lien capturée seulement en partie (P2-1731) : la suite
        # de la partie n'est pas « non filmée », elle n'est pas encore mesurée (recapture interrompue).
        cut = _short_last_part(end, short)
        if cut.get("last_part") and _later_beyond_links(end, cut):
            # P3-2274 (lacune 667) : chrono restant de la période en cours ≥ temps de lien non capturé : la période ne peut
            # pas finir avant la fin du dernier lien, les périodes suivantes ne sont dans aucun lien (non filmées).
            cut["later_beyond_links"] = True
        end["capture_short"] = cut
        if cut.get("last_part") and _end_rest(end):
            # P3-2271 (sonde 667) : partie courte = DERNIÈRE vidéo du match : seul le passage jusqu'à la fin de cette
            # partie est « pas encore mesuré » ; après, aucun lien du match ne le montre (avant : « fin de Q2 et Q3, Q4
            # pas encore mesurées jusqu’à 3:30 au moins », comme si Q3, Q4 pouvaient encore être capturées).
            if cut.get("single_link"):  # P1-2273 : lien unique arrêté avant sa fin
                message += (f" Capture arrêtée avant la fin du lien (dernière lecture du tableau : {_end_at(end)}, à "
                            f"{_sec_fr(end['second'])} du lien) : de {_mmss(cut['from_s'])} à {_mmss(cut['to_s'])} (fin du "
                            f"lien, capturé seulement {short_part_span(cut['captured_s'], cut.get('start_s'))}), pas encore "
                            "mesuré — recapturer le lien en entier pour mesurer ce passage ; "
                            f"{_end_rest(end)} : ce qui s’en joue après {_mmss(cut['to_s'])} n’est pas dans le lien (non "
                            "filmé) ; aucune action de ces moments n’est vue, le score final n’est pas lu.")
            else:
                message += (f" Captures arrêtées avant la fin du match (dernière lecture du tableau : {_end_at(end)}, à "
                            f"{_sec_fr(end['second'])} de la chronologie du match) : de {_mmss(cut['from_s'])} à "
                            f"{_mmss(cut['to_s'])} (fin de la partie {cut['part']} du lien, la dernière du match, capturée "
                            f"seulement {short_part_span(cut['captured_s'], cut.get('start_s'))}), pas encore mesuré — "
                            f"recapturer la partie {cut['part']} en entier pour mesurer ce passage ; {_end_rest(end)} : ce "
                            f"qui s’en joue après {_mmss(cut['to_s'])} n’est dans aucun lien du match (non filmé) ; aucune "
                            "action de ces moments n’est vue, le score final n’est pas lu.")
        else:
            message += (f" Captures arrêtées avant la fin du match (dernière lecture du tableau : {_end_at(end)}, à "
                        f"{_sec_fr(end['second'])} de la chronologie du match) : {_end_rest(end)} pas encore "
                        f"{_end_measured(end)} jusqu’à {_mmss(cut['to_s'])} au moins (fin de la partie {cut['part']} du lien, "
                        f"capturée seulement {short_part_span(cut['captured_s'], cut.get('start_s'))}) — recapturer la partie {cut['part']} en entier "
                        "pour mesurer la suite ; aucune action de ces moments n’est vue, le score final n’est pas lu.")
    elif end:
        message += video_end_sentence(end, link_parts)
    # P1-2573 (sonde 697) : durée réglée à 7:00 alors que le tableau lit Q2 7:48 : les quantités non filmées (« au moins
    # 330 s ») et le refus des chronos codés au-delà de 7:00 en dépendent. Dit, jamais corrigé seul.
    from services.autonomous_engine import period_length_contradicted
    contradicted = period_length_contradicted(observations, period_s) if period_s else None
    if contradicted:
        message += (f" Durée de période réglée à {_mmss(period_s)} contredite par le tableau : Q{contradicted['period']} "
                    f"{_mmss(contradicted['clock'])} lu à {place_fr(contradicted['second'], link_parts)} (chrono plus haut que "
                    f"{_mmss(period_s)}, relu de suite) — périodes plus longues ? Vérifier la durée du match (Modifier) : les "
                    f"morceaux non filmés comptés ici et les chronos codés au-delà de {_mmss(period_s)} (refusés) en dépendent.")
    return {
        "period_length_contradicted": contradicted,  # P1-2573
        "outcome": "partial" if observations or verified_events else "no_measurements",
        # P2-2532 : « place » = instant de la fin dans la chronologie du match (match en plusieurs liens), pour les contrôles
        "video_end_unfilmed": (dict(end, place=place_fr(end["second"], link_parts))
                               if end and link_parts and end.get("second") is not None else end),
        "video_start_in_period": start,
        "assumed_video_start": assumed_start,  # P2-1880
        # P2-2543 : match en plusieurs liens : « Début de Q2 absent des vidéos du match » (aucun lien ne le filme)
        "message": _in_match_videos(message) if len(link_parts or []) > 1 else message,
        "missing_periods": all_missing,
        "unread_periods": unread,
        "unfilmed_gaps": gaps,
        "uncaptured_middle": middle,  # P3-1613
        "short_captured_parts": short,  # P2-1731
        "assumed_period_starts": assumed,  # P2-1524
        "ocr_reason": reason,
        "observations": len(observations),
        "score_readings": score_readings,
        "verified_events": len(verified_events),
        "goal_candidates": sum(str(c.get("event_type", "")).startswith("goal_candidate_") for c in candidates),
        # P3-2060 : fenêtres « plusieurs buts entre deux lectures » (score_change_window_*) : changements de score
        # candidats eux aussi (avant : « 0 changement de score candidat à vérifier » au-dessus de deux fenêtres listées).
        "score_change_windows": sum(str(c.get("event_type", "")).startswith("score_change_window") for c in candidates),
        "unclassified_candidates": sum(c.get("event_type") == "unclassified_action_candidate" for c in candidates),
        # P2-2532 : match en plusieurs liens : « place » = instant dit dans les contrôles du score (chronologie du match)
        "latest_repeated_score": (dict(latest, place=place_fr(latest["second"], link_parts))
                                  if latest and link_parts and latest.get("second") is not None else latest),
        # P2-2520 : « 179,9 s de la chronologie du match (89,9 s de la vidéo 2) » pour un match en plusieurs liens
        "latest_score_place": place_fr(latest["second"], link_parts) if latest and link_parts else None,
        "latest_same_seconds": latest_same[:200],  # P2-1493
        "later_uncertain_score": ({k: v for k, v in later_uncertain.items() if k != "first"} if later_uncertain else None),
        "later_uncertain_scores": later_uncertain_all,
        "unretained_score": unretained,
        "shootout_read": shootout,
        "scoreboard_sides": sides,
        "goals_reconciliation": goals_reconciliation(observations, candidates, latest, sides),
        "video_start_score": video_start_score(observations, latest),
        "video_start_clock": video_start_clock(observations, latest),  # P2-1487
        "impossible_early_readings": len(impossible),
    }


def _jump_txt(q: int, observations: list, link_parts: list | None, file_parts: list | None = None) -> str:
    """P2-2520 : « saut de la vidéo » ; Q(q-1) lue jusqu'à la fin d'un lien YouTube du match et Qq dès le début du lien
    suivant : « passage de la vidéo 1 à la vidéo 2 » (il n'y a pas une vidéo, mais un lien par partie)."""
    rows = []
    for r in observations or []:
        p = _period_of(r)
        try:
            rows.append((float(r.get("second")), p))
        except (TypeError, ValueError):
            continue
    rows = sorted(x for x in rows if x[1] is not None)
    for (n0, _o0), (n1, o1) in zip(link_parts or [], (link_parts or [])[1:]):
        before = [p for sec, p in rows if sec < o1 - 0.05]
        after = [p for sec, p in sorted(rows) if sec >= o1 - 0.05]
        if before and after and before[-1] == q - 1 and after[0] == q:
            return f"passage de la vidéo {n0} à la vidéo {n1}"
    sw = _period_file_switch(q, rows, file_parts)
    if sw:
        name = f" « {sw['name']} »" if sw.get("name") else ""
        return f"passage du fichier {sw['from']} au fichier {sw['to']}{name}"
    return "saut de la vidéo"


def _period_file_switch(q: int, rows: list, file_parts: list | None) -> dict | None:
    """P2-2551 : vidéo assemblée de fichiers importés : Q(q-1) lue pour la dernière fois dans un fichier, Qq lue pour la
    première fois dans le suivant → le passage de fichier (``file_switch_between``) ; None sinon. ``rows`` : [(s, période)]."""
    if not file_parts or not rows:
        return None
    last = [sec for sec, p in rows if p == q - 1]
    first = [sec for sec, p in rows if p == q]
    return file_switch_between(max(last), min(first), file_parts) if last and first else None


def _period_rows(observations: list) -> list:
    rows = []
    for r in observations or []:
        p = _period_of(r)
        try:
            rows.append((float(r.get("second")), p))
        except (TypeError, ValueError):
            continue
    return sorted(x for x in rows if x[1] is not None)


def _periods_fr(periods) -> str:
    names = [f"Q{p}" for p in periods]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " et " + names[-1]


BEFORE_VIDEO_S = 5.0   # P2-1460 : première lecture faite dans les 5 premières secondes de la vidéo
VIDEO_START_S = 0.5    # … ou dès sa première image : buts marqués avant le début de la vidéo


def video_start_score(observations: list, latest: dict | None) -> dict | None:
    """P2-1461 : score déjà au tableau dès la première image (vidéo commencée en cours de match), lu sur la première
    lecture retenue faite dans les BEFORE_VIDEO_S premières secondes ; None si 0–0, lue plus tard, ou incohérente
    avec le dernier score relu (un côté au-dessus). Sert à comparer un codage des seuls moments filmés aux buts VUS."""
    if not latest:
        return None
    rows = [r for r in _stable_score([dict(o) for o in observations or []])
            if _status_kind(r) not in {"replay", "break"} and r.get("score_state_confirmed")
            and float(r.get("second") or 0) <= float(latest["second"])]
    if not rows:
        return None
    first = min(rows, key=lambda r: float(r["second"]))
    left, right, second = int(first["home_score"]), int(first["away_score"]), float(first["second"])
    if second > BEFORE_VIDEO_S or left + right == 0 or left > int(latest["left"]) or right > int(latest["right"]):
        return None
    return {"left": left, "right": right, "second": second}


def video_start_clock(observations: list, latest: dict | None) -> dict | None:
    """P2-1487 : période et chrono de la première lecture quand le score était déjà au tableau dès la première image
    (``video_start_score``), corroborés par la lecture suivante de la même période (chronos cohérents) ; None sinon.
    Sert à comparer le score CODÉ à ce moment (codage du match entier) au score déjà affiché. Rien n'est compté."""
    start = video_start_score(observations, latest)
    if not start:
        return None
    stable = [r for r in _stable_score([dict(o) for o in observations or []]) if not _status_blocked(r)]
    if len(stable) < 2:
        return None
    first, second = stable[0], stable[1]
    if abs(float(first.get("second") or 0) - float(start["second"])) > 0.01:
        return None
    try:
        p, q = int(first.get("period")), int(second.get("period"))
    except (TypeError, ValueError):
        return None
    c1, c2 = _clock(first), _clock(second)
    if p != q or not 1 <= p <= 4 or c1 is None or c2 is None or not _clocks_agree(first, second):
        return None
    return {"period": p, "clock": float(c1), "second": float(start["second"]),
            "left": start["left"], "right": start["right"]}


def goals_reconciliation(observations: list, candidates: list, latest: dict | None, sides: dict | None = None) -> dict | None:
    """P1-866 : chaque but du dernier score relu a-t-il une fenêtre à revoir ? Un match part de 0–0 : le n-ième but d'un côté
    du bandeau est « repéré » si un candidat fait passer ce côté de moins de n à n ou plus. Les autres (tableau masqué
    longtemps, saut de plus de deux buts, vidéo commencée en cours de match, partie absente) étaient passés sous silence.
    Pour eux : intervalle entre la dernière lecture qui ne les montre pas et la première qui les montre. Rien n'est compté."""
    if not latest:
        return None
    rows = [r for r in _stable_score([dict(o) for o in observations or []])
            if _status_kind(r) not in {"replay", "break"} and float(r.get("second") or 0) <= float(latest["second"])]
    total, ranges = int(latest["left"]) + int(latest["right"]), []
    for index, (side, key, suffix) in enumerate((("left", "home_score", "_home"), ("right", "away_score", "_away"))):
        covered: set[int] = set()
        for c in candidates or []:
            kind, ev = str(c.get("event_type") or ""), c.get("evidence") or {}
            before, after = ev.get("before"), ev.get("after")
            if (kind.startswith(SIDED_CANDIDATE_PREFIXES) and kind.endswith(suffix)
                    and isinstance(before, (list, tuple)) and isinstance(after, (list, tuple)) and len(before) == len(after) == 2):
                covered.update(range(int(before[index]) + 1, int(after[index]) + 1))
        for goal in range(1, int(latest[side]) + 1):
            if goal in covered:
                continue
            shown = next((i for i, r in enumerate(rows) if int(r[key]) >= goal and r.get("score_state_confirmed")), None)
            end = float(rows[shown]["second"]) if shown is not None else float(latest["second"])
            before_rows = [r for r in rows[:shown] if int(r[key]) < goal]
            start_row = max(before_rows, key=lambda r: float(r["second"]), default=None)
            start = float(start_row["second"]) if start_row is not None else None
            # P2-1259 : intervalle qui enjambe un changement de période (fichiers Q1 puis Q2, fin de période non filmée).
            end_row = rows[shown] if shown is not None else None
            periods = (_period_of(start_row), _period_of(end_row))
            last = ranges[-1] if ranges else None
            if last and last["side"] == side and last["last_goal"] == goal - 1 and last["end_second"] == end:
                last["last_goal"], last["count"] = goal, last["count"] + 1
            else:
                ranges.append({"side": side, "team": (sides or {}).get(side) or "", "first_goal": goal, "last_goal": goal,
                               "count": 1, "start_second": start, "end_second": end,
                               "periods": periods if None not in periods and periods[0] != periods[1] else None})
    missing = sum(r["count"] for r in ranges)
    impossible = impossible_early_readings(observations)  # P1-1457

    def dropped_before(second) -> bool:
        return any(float(o.get("second", 0) or 0) < float(second) for o in impossible)

    from analytics.scoreboard_clock import _link_parts_of, link_switch_parts
    multi_link = bool(_link_parts_of(observations))
    for r in ranges:
        who = r["team"] or ("gauche du bandeau" if r["side"] == "left" else "droite du bandeau")
        which = (f"but n° {r['first_goal']}" if r["count"] == 1 else f"buts n° {r['first_goal']} à {r['last_goal']}")
        when = ((f"déjà au score à la première lecture retenue du tableau ({_sec_fr(r['end_second'])} ; lectures précédentes "
                 "écartées : score impossible à ce moment du match)" if dropped_before(r["end_second"]) else
                 f"déjà au score à la première lecture du tableau ({_sec_fr(r['end_second'])})") if r["start_second"] is None
                else f"entre {_sec_fr(r['start_second'])} et {_sec_fr(r['end_second'])}")
        if r.get("periods") and r["start_second"] is not None:
            a, b = r["periods"]
            when += (f" (lu en Q{a} puis en Q{b} : changement de période entre ces deux lectures, "
                     f"{'ces buts ont' if r['count'] > 1 else 'ce but a'} pu être marqué{'s' if r['count'] > 1 else ''} "
                     f"pendant un passage absent de la vidéo, fin de Q{a}"
                     # P2-1266 : période sautée (Q1 puis Q3) : la période entière manque, pas seulement fin / début.
                     + (f", {_periods_fr(range(a + 1, b))} (absente{'s' if b - a > 2 else ''} de la vidéo)" if b - a > 1 else "")
                     + f" ou début de Q{b})")
        # P2-1460 : déjà au score à la première lecture, faite dans les toutes premières secondes de la vidéo : ces buts
        # ont été marqués AVANT le début de la vidéo (vidéo commencée en cours de match) ; ils étaient dits « à chercher
        # sur la vidéo » avec un lien « revoir » vers 0 s, où ils sont introuvables.
        r["before_video"] = r["start_second"] is None and not dropped_before(r["end_second"]) and r["end_second"] <= BEFORE_VIDEO_S
        if r["before_video"]:
            many = r["count"] > 1
            when += ((f" : marqué{'s' if many else ''} avant le début de la vidéo, non filmé{'s' if many else ''}")
                     if r["end_second"] < VIDEO_START_S else
                     f" : marqué{'s' if many else ''} avant le début de la vidéo ou dans ses {_sec_fr(r['end_second'])} premières")
        if multi_link and r["before_video"]:
            # P3-2586 (lacune 694/697) : plusieurs liens : « avant le début de la vidéo » = avant le début du 1er lien
            when = when.replace("avant le début de la vidéo", "avant le début de la vidéo 1 (premier lien du match)", 1)
        if multi_link:  # P2-2544 : match YouTube en plusieurs liens : chronologie du match, passage d'un lien au suivant
            sw = (link_switch_parts(observations, r["start_second"], r["end_second"])
                  if r["start_second"] is not None else None)
            unit = " de la chronologie du match" + (
                f", au passage de la vidéo {sw[0]} à la vidéo {sw[1]} (lien suivant du match)" if sw else "")
            when = _in_match_videos(when.replace(" et " + _sec_fr(r["end_second"]),
                                                 " et " + _sec_fr(r["end_second"]) + unit, 1)
                                    if r["start_second"] is not None else when)
        r["label"] = f"{who} : {which}, {when}"
    unfilmed = sum(r["count"] for r in ranges if r["before_video"] and r["end_second"] < VIDEO_START_S)
    return {"total": total, "located": total - missing, "missing": missing, "unfilmed": unfilmed,
            "ranges": sorted(ranges, key=lambda r: (r["end_second"], r["side"]))}


def _period_of(row) -> int | None:
    try:
        period = int((row or {}).get("period"))
    except (TypeError, ValueError):
        return None
    return period if period > 0 else None


def _mmss(seconds) -> str:
    seconds = int(seconds)
    return f"{seconds // 60}:{seconds % 60:02d}"


def short_part_span(captured, start=0.0) -> str:
    """P2-1910 : « sur 0:28 » (capture depuis le début de la partie) ; lien ouvert plus loin (curseur &t=) : « de 7:45 à
    8:13, soit 0:28 lues » — ``captured`` est l'instant de la partie atteint, pas une durée."""
    captured, start = float(captured), float(start or 0)
    if start <= 0.5:
        return f"sur {_mmss(captured)}"
    return f"de {_mmss(start)} à {_mmss(captured)}, soit {_mmss(max(0.0, captured - start))} lues"


def _sec_fr(second) -> str:
    return f"{float(second):.1f}".replace(".", ",") + " s"


def link_part_offsets(automatic: dict | None) -> list[tuple[int, float]]:
    """P2-2520 : match YouTube en plusieurs liens capturés partie par partie (agrégat) : ``[(partie, début dans la
    chronologie du match)]`` triés ; [] hors agrégat (vidéo importée, lien unique) — les instants sont alors ceux de
    la vidéo."""
    rows = ((automatic or {}).get("summary") or {}).get("capture_parts") or []
    out = []
    for row in rows if isinstance(rows, list) else []:
        try:
            out.append((int(row["part"]), float(row.get("offset_s") or 0)))
        except (KeyError, TypeError, ValueError):
            continue
    return sorted(out, key=lambda x: x[1])


def _in_match_videos(text: str) -> str:
    """P2-2543 : « absent de la vidéo » → « absent des vidéos du match » (match YouTube en plusieurs liens)."""
    from analytics.scoreboard_clock import in_match_videos
    return in_match_videos(text)


def place_fr(second, link_parts: list | None = None, inline: bool = False) -> str:
    """P2-2520 : « 179,9 s de la vidéo » ; match en plusieurs liens YouTube (instants recalés sur la chronologie du
    match, pas ceux d'une vidéo) : « 179,9 s de la chronologie du match (89,9 s de la vidéo 2) »."""
    if not link_parts:
        return f"{_sec_fr(second)} de la vidéo"
    sec = float(second)
    part, offset = link_parts[0]
    for n, off in link_parts:
        if sec + 0.05 >= off:
            part, offset = n, off
    local = f"{_sec_fr(max(0.0, sec - offset))} de la vidéo {part}"
    return f"{_sec_fr(sec)} de la chronologie du match" + (f", soit {local}" if inline else f" ({local})")


def _shootout_read(candidates: list) -> dict | None:
    """P2-565 : séance de tirs au but lue au bandeau (P1-564) : score du match avant la séance et tirs au but réussis
    par côté du bandeau. Le « dernier score relu » inclut alors la séance : la page le dit au lieu de le laisser passer
    pour le score du match."""
    shots = [c for c in candidates or [] if str(c.get("event_type", "")).startswith("shootout_goal_candidate_")]
    if not shots:
        return None
    start = None
    left = right = 0
    for c in sorted(shots, key=lambda c: float(c.get("second") or 0)):
        ev = c.get("evidence") or {}
        if start is None and len(ev.get("shootout_start_score") or []) == 2:
            start = [int(v) for v in ev["shootout_start_score"]]
        delta = int(ev.get("delta") or 1)
        if str(c.get("event_type")).endswith("_home"):
            left += delta
        else:
            right += delta
    if start is None:
        return None
    return {"match_left": start[0], "match_right": start[1], "shootout_left": left, "shootout_right": right,
            "count": len(shots), "second": float(shots[0].get("second") or 0)}


def unread_periods(candidates: list) -> set[int]:
    """P1-834 : périodes sautées au tableau pendant un long passage de vidéo sans lecture (pas forcément absentes)."""
    out: set[int] = set()
    for c in candidates or []:
        ev = c.get("evidence") or {}
        if c.get("event_type") == "period_change_candidate" and ev.get("unread_between"):
            out |= {int(q) for q in ev.get("skipped_periods") or [] if str(q).isdigit()}
    return out


def video_start_unfilmed(observations: list) -> list[int]:
    """P2-1458 : vidéo filmée dans une seule période autre que Q1 (bandeau « 2ND 8:00 » dès la première image, aucun
    changement de période) : ``missing_periods`` ne voyait les périodes d'avant que par un changement de période lu, Q1 absente
    n'était dite nulle part. Les deux premières lectures en jeu retenues (périodes isolées écartées) sont de la même période
    Qp (2 à 4) : Q1 … Qp−1 sont avant le début de la vidéo. Rien n'est compté."""
    from services.autonomous_engine import without_period_spikes
    rows = [r for r in without_period_spikes([dict(o) for o in observations or []]) if "period_rejected" not in r]
    stable = [r for r in _stable_score(rows) if not _status_blocked(r)]
    if len(stable) < 2:
        return []
    try:
        first, second = int(stable[0].get("period")), int(stable[1].get("period"))
    except (TypeError, ValueError):
        return []
    return list(range(1, first)) if first == second and 2 <= first <= 4 else []


def _next_start_maybe_missing(g: dict, period_s: int | None) -> str:
    """P2-2570 : fin de Qp non filmée où le score change, Qp+1 lue dès un chrono plus court qu'une période (durée non
    réglée) : le but a pu être marqué au début de Qp+1, lui aussi absent peut-être. Même règle et même texte que le rapport
    statistique (P2-2561, ``analytics/cli.filmed_gaps``) ; rien n'est compté en plus."""
    try:
        before, after = [int(x) for x in g["score_before"]], [int(x) for x in g["score_after"]]
        floor = float(g["clock_next_read"]) + float(g.get("video_elapsed_s") or 0)
    except (KeyError, TypeError, ValueError):
        return ""
    if len(before) != 2 or len(after) != 2 or sum(after) <= sum(before) or min(a - b for a, b in zip(after, before)) < 0:
        return ""
    if floor + 20 >= float(period_s or 480):
        return ""
    nxt = int(g["period"]) + 1
    if floor + 20 <= SHORTEST_PERIOD_S:
        return f" (et début de Q{nxt} : une période dure au moins {_mmss(SHORTEST_PERIOD_S)})"
    return f" (et début de Q{nxt} si les périodes durent plus de {_mmss(int(round(floor)))})"


def video_start_unread_lead(observations: list, period_s: int | None = None) -> dict | None:
    """P1-2300 : vidéo dont la première lecture retenue du tableau (Qp, p ≥ 2) arrive tard (fichier 1 filmé des tribunes,
    sans tableau lisible, puis une partie avec bandeau) : ``video_start_unfilmed`` disait « Q1 … Qp−1 absentes de la
    vidéo » alors que la vidéo d'avant peut les montrer. Vidéo avant la première lecture moins le jeu déjà écoulé dans Qp
    au chrono (période réglée, sinon la plus longue usuelle, 8 min : borne qui ne fait jamais dire « illisible » à tort
    pour une vidéo commencée au début de Qp) : au-delà de ``LEAD_TOLERANCE_S``, ces périodes sont « jamais lues au
    tableau », pas « absentes ». Rien n'est compté."""
    rows = [r for r in [dict(o) for o in observations or []] if "period_rejected" not in r]
    stable = [r for r in _stable_score(rows) if not _status_blocked(r)]
    if not stable or not video_start_unfilmed(observations):
        return None
    first = stable[0]
    try:
        second = float(first.get("second") or 0)
        p = int(first.get("period"))
    except (TypeError, ValueError):
        return None
    # Jeu écoulé dans Qp à la première lecture : au plus celui de la première lecture de Qp dont le chrono est connu (le
    # chrono décompte) ; chrono tronqué « 7:5 » → au moins 7:50. Aucun chrono : toute la période (rien n'est affirmé).
    clock = None
    for r in stable:
        if str(r.get("period")) == str(p):
            clock = _clock_lower_bound(r)
            if clock is not None:
                break
    played = max(0.0, float(period_s or 480) - clock) if clock is not None else float(period_s or 480)
    lead = second - played
    if lead <= LEAD_TOLERANCE_S:
        return None
    return {"second": second, "period": p, "clock": first.get("clock_seconds"), "lead_s": lead}


def video_start_unread_files(observations: list, file_parts: list | None) -> dict | None:
    """P1-2310 : vidéo assemblée de plusieurs fichiers dont le(s) premier(s) n'ont AUCUNE lecture du tableau (filmés des
    tribunes, bandeau absent), puis un fichier ouvert en Qp (p ≥ 2) : ``video_start_unfilmed`` disait « Q1 absente de la
    vidéo » et P1-2300 ne voyait rien quand le jeu déjà écoulé dans Qp dépasse la vidéo d'avant (début de Qp non filmé
    lui aussi). Ces fichiers peuvent montrer les périodes d'avant : « jamais lues au tableau », pas « absentes ». Seuls
    les fichiers entiers d'au moins ``UNREAD_FILE_MIN_S`` avant celui de la première lecture retenue, sans aucune lecture
    (même illisible au score) dans leur durée, comptent. Rien n'est compté."""
    if not file_parts or len(file_parts) < 2:  # P1-2313 : aussi pour une première lecture en Q1 (début de Q1 supposé)
        return None
    rows = [r for r in [dict(o) for o in observations or []] if "period_rejected" not in r]
    stable = [r for r in _stable_score(rows) if not _status_blocked(r)]
    if not stable:
        return None
    first = stable[0]
    try:
        second, p = float(first.get("second") or 0), int(first.get("period"))
        spans = [(int(fp.get("index") or i + 1), str(fp.get("name") or ""), float(fp.get("offset") or 0),
                  float(fp.get("duration"))) for i, fp in enumerate(file_parts) if isinstance(fp, dict)]
        seconds = [float(o.get("second") or 0) for o in observations or [] if isinstance(o, dict)]
    except (TypeError, ValueError):
        return None
    before = [sp for sp in spans if sp[2] + sp[3] <= second + 0.5]
    if not before or before[0][2] > 0.5:
        return None
    files = []
    for index, name, offset, duration in before:
        if any(offset - 0.5 <= t < offset + duration - 0.5 for t in seconds):
            files = []  # un fichier lu au tableau : seuls les fichiers APRÈS lui compteraient, mais pas au début
            break
        files.append({"index": index, "name": name, "duration": duration})
    files = [f for f in files if f["duration"] >= UNREAD_FILE_MIN_S]
    if not files:
        return None
    clock = None
    for r in stable:
        if str(r.get("period")) == str(p) and r.get("clock_seconds") is not None:
            clock = r.get("clock_seconds")
            break
    return {"files": files, "second": second, "period": p, "clock": clock}


UNREAD_FILE_MIN_S = 20.0


def file_switch_between(second_before, second_after, file_parts: list | None) -> dict | None:
    """P2-2550 : vidéo assemblée de plusieurs fichiers importés (manifeste ``services.video_parts``) : le début d'un
    fichier (hors le premier) tombe entre les deux lectures du tableau qui bordent un morceau absent → ce morceau est au
    passage d'un fichier au suivant (fichiers qui ne se suivent pas), pas une coupure au milieu d'un fichier. None sinon
    (un seul fichier, lien YouTube, frontière hors de l'intervalle)."""
    if not file_parts or len(file_parts) < 2:
        return None
    try:
        t0, t1 = float(second_before), float(second_after)
    except (TypeError, ValueError):
        return None
    spans = []
    for i, fp in enumerate(file_parts):
        if not isinstance(fp, dict):
            continue
        try:
            spans.append((int(fp.get("index") or i + 1), str(fp.get("name") or ""), float(fp.get("offset") or 0)))
        except (TypeError, ValueError):
            continue
    spans.sort(key=lambda x: x[2])
    for (i0, n0, _o0), (i1, n1, o1) in zip(spans, spans[1:]):
        if t0 - 0.05 <= o1 <= t1 + 0.05:
            return {"from": i0, "to": i1, "name": n1, "offset": o1}
    return None


def link_switch_between(second_before, second_after, link_parts: list | None) -> dict | None:
    """P2-2582 : match YouTube en plusieurs liens (``link_part_offsets``) : début d'un lien (hors le premier) entre les
    deux lectures qui bordent un morceau absent → ``{"from", "to", "offset", "link": True}`` ; None sinon."""
    if not link_parts or len(link_parts) < 2:
        return None
    try:
        t0, t1 = float(second_before), float(second_after)
    except (TypeError, ValueError):
        return None
    for (n0, _o0), (n1, o1) in zip(link_parts, link_parts[1:]):
        if t0 - 0.05 <= o1 <= t1 + 0.05:
            return {"from": n0, "to": n1, "offset": o1, "link": True}
    return None


def _with_file_switch(label: str, switch: dict) -> str:
    name = f" « {switch['name']} »" if switch.get("name") else ""
    note = (f"au passage de la vidéo {switch['from']} à la vidéo {switch['to']} (lien suivant du match), qui commence à "
            f"{_sec_fr(switch['offset'])} de la chronologie du match" if switch.get("link") else
            f"au passage du fichier {switch['from']} au fichier {switch['to']}{name}, qui commence à "
            f"{_sec_fr(switch['offset'])} de la vidéo assemblée")
    head, sep, tail = label.rpartition(", ")
    if not sep:
        head, tail = label, ""
    # « (période réglée à 8:00) (au passage …) » → une seule parenthèse
    head = f"{head[:-1]} ; {note})" if head.endswith(")") else f"{head} ({note})"
    return f"{head}{sep}{tail}"


def _unread_files_alt_s(start: dict, files_lead: dict | None) -> float | None:
    """P1-2312 : jeu de Qp non filmé si les premiers fichiers sans lecture (P1-2310) montrent une période d'avant (le début
    de Qp n'est alors compté qu'à partir du premier fichier lu) ; None sans écart avec le manque déjà dit."""
    if not files_lead or int(files_lead.get("period") or 0) != int(start.get("period") or 0):
        return None
    try:
        unread_s = sum(float(f["duration"]) for f in files_lead["files"])
        alt = float(start["period_length_s"]) - float(start["clock"]) - (float(start["second"]) - unread_s)
        if alt - float(start.get("missing_play_s") or 0) < 1:
            return None
    except (KeyError, TypeError, ValueError):
        return None
    return round(alt, 1)


def _unread_files_alt(start: dict, files_lead: dict | None) -> str:
    """P1-2312 : début de Qp supposé compté depuis le début de la vidéo, alors que les premiers fichiers, sans aucune
    lecture du tableau (P1-2310), peuvent montrer les périodes d'avant : le manque est alors plus grand. Rien de
    nouveau sans ces fichiers."""
    alt = _unread_files_alt_s(start, files_lead)
    if alt is None:
        return ""
    n = len(files_lead["files"])
    what = ((f"ne montre{'nt' if n > 1 else ''} pas de jeu de Q1 (échauffement, présentation)") if int(start["period"]) == 1
            else f"{'montre' if n < 2 else 'montrent'} une période d'avant")
    return (f", compté depuis le début de la vidéo ; si {'le fichier' if n < 2 else 'les fichiers'} "
            f"{', '.join(str(f['index']) for f in files_lead['files'])}, sans lecture du tableau, "
            f"{what}, {_mmss(alt)} de Q{start['period']} non filmées")


def _clock_lower_bound(row: dict) -> float | None:
    """Chrono lu (``clock_seconds``), sinon borne basse d'un chrono tronqué en fin de bandeau (« Q3 7:5 » → 7:50)."""
    if row.get("clock_seconds") is not None:
        try:
            return float(row["clock_seconds"])
        except (TypeError, ValueError):
            return None
    m = re.search(r"\b(\d{1,2}):(\d)\s*$", str(row.get("raw_text") or ""))
    return float(int(m.group(1)) * 60 + int(m.group(2)) * 10) if m else None


LEAD_TOLERANCE_S = 60.0


def video_start_in_period(observations: list, period_s: int | None, origin_s: float = 0.0) -> dict | None:
    """P2-1469 : vidéo commencée EN COURS de période (première lecture Q1 5:30, à 0–0 ou non). P2-1261 ne voyait un début
    de période absent qu'à une jonction entre deux périodes lues. Seulement avec une durée de période RÉGLÉE (jamais le
    défaut 480 s : un match à 4 × 7 min ferait signaler 60 s à tort) ; les deux premières lectures en jeu retenues sont de
    la même période Qp (1 à 4), aux chronos cohérents et qui DÉCOMPTENT (contre une erreur d'OCR). Jeu absent au moins
    ``period_s - chrono - instant vidéo de la lecture`` (le chrono s'arrête souvent : borne basse), au-delà de la
    tolérance (20 s). Rien n'est compté. ``origin_s`` (P2-1920) : instant où la capture commence (curseur du lien) ; le jeu
    d'avant n'est pas capturé, il ne compte pas comme filmé."""
    rows = [dict(o) for o in observations or []]
    stable = [r for r in _stable_score(rows) if not _status_blocked(r)]
    if len(stable) < 2:
        return None
    floor = None
    if not period_s:
        # P2-1519 : durée non réglée, mais le tableau a montré plus loin (Q2 7:46 dans le fichier suivant) : la période
        # dure AU MOINS ce chrono lu (deux lectures consécutives concordantes) — borne basse, jamais le défaut 480 s.
        floor = observed_period_floor(stable)
        if not floor:
            return None
        period_s = floor["clock"]
    first, second = stable[0], stable[1]
    try:
        p = int(first.get("period"))
    except (TypeError, ValueError):
        return None
    c1, c2 = _clock(first), _clock(second)
    if not 1 <= p <= 4 or c1 is None or c2 is None or not _clocks_agree(first, second) or c1 - c2 < 2:
        return None
    at = float(first.get("second") or 0)
    missing = int(period_s) - c1 - max(0.0, at - float(origin_s or 0))
    if c1 >= int(period_s) or missing <= UNFILMED_GAP_TOLERANCE_S:
        return None
    out = {"period": p, "clock": c1, "second": at, "missing_play_s": round(missing, 1),
           "period_length_s": int(period_s)}
    if floor:
        out["period_floor"] = floor
    return out


def capture_start_sentence(start: dict, capture_start: dict) -> str:
    """P2-1920 (sonde 632) : lien YouTube ouvert au curseur (&t=465s) et capturé à partir de là, première lecture Q1 1:30 :
    rien ne disait que le début de Q1 manque (P2-1469 / P2-1880 comptaient les 7:45 d'avant la capture comme du jeu filmé).
    Ce début n'est pas « non filmé » : il est dans le lien, avant le curseur, pas encore capturé."""
    q, origin = start["period"], float(capture_start.get("second") or 0)
    part = capture_start.get("part")
    where = f"la partie {part} du lien" if part else "le lien"
    of = f"de la partie {part} du lien" if part else "du lien"
    length = (f"si les périodes durent {_mmss(start['period_length_s'])} "
              f"({unset_length_txt(bool(start.get('defaut_non_confirme')))})" if start.get("assumed")
              else f"période d'au moins {_mmss(start['period_length_s'])}" if start.get("period_floor")
              else f"période réglée à {_mmss(start['period_length_s'])}")
    # P3-2100 (lacune 648 (1)) : curseur COURT (0:30) alors que le jeu manquant est plus long (6:30) : la vidéo d'avant le
    # curseur contient au plus sa durée de jeu (le chrono ne tourne pas plus vite que la vidéo) ; le reste du début de la
    # période n'est pas dans le lien du tout : non filmé, et une recapture depuis 0:00 ne le montrera pas.
    # P3-2120 (sonde 652) : « (5:30 de jeu période réglée à 7:00) » : virgule devant une durée réglée ou bornée.
    beyond = float(start["missing_play_s"]) - origin
    outside = ""
    if beyond > UNFILMED_GAP_TOLERANCE_S:
        if start.get("assumed"):
            sure = (SHORTEST_PERIOD_S - float(start["clock"]) - max(0.0, float(start["second"]) - origin) - origin)
            # P3-2622 (sonde 702) : « au moins 1:10, 6:10 si les périodes durent 8:00 de ce début de Q1 » se lisait mal :
            # la durée supposée entre parenthèses.
            amount = (f"au moins {_mmss(sure)} ({_mmss(beyond)} si les périodes durent {_mmss(start['period_length_s'])})"
                      if sure > UNFILMED_GAP_TOLERANCE_S else f"{_mmss(beyond)} (si les périodes durent "
                      f"{_mmss(start['period_length_s'])})")
        else:
            amount = f"au moins {_mmss(beyond)}"
        outside = (f" ; ces {_mmss(origin)} de vidéo avant le curseur contiennent au plus {_mmss(origin)} de jeu : "
                   f"{amount} de ce début de Q{q} ne sont pas dans {where} (non filmées, aucune recapture ne les montrera)")
    return (f" Capture {of} commencée à {_mmss(origin)} (curseur du lien), en cours de Q{q} : première lecture du "
            # P3-2585 (sonde 698, lien unique `--debut 20`) : lien seul → « de la vidéo », comme « Vidéo arrêtée … à
            # 109,9 s de la vidéo » dans le même message ; la chronologie du match n'existe qu'avec plusieurs liens.
            f"tableau Q{q} {_mmss(start['clock'])} à {_sec_fr(start['second'])} "
            f"{'de la chronologie du match' if part else 'de la vidéo'} — début de Q{q} "
            f"{'absent de la capture' if outside else 'pas encore capturé'} ({_mmss(start['missing_play_s'])} de jeu{' ' if start.get('assumed') else ', '}{length}) : de 0:00 à {_mmss(origin)} {of}, "
            f"rien n’est mesuré ; recapturer {where} depuis 0:00 pour le mesurer{outside} ; aucune action de ces moments "
            "n’est vue.")


from services.autonomous_engine import SHORTEST_PERIOD_S  # noqa: E402  P3-1960 (définie avec la tolérance, P3-2031)


def capture_start_outside_link(start: dict | None) -> dict | None:
    """Lacune 650 (2) (suite de P3-2100) : part du début de période SÛREMENT hors du lien quand la capture commence à un
    curseur COURT (0:30) : la vidéo d'avant le curseur contient au plus sa durée de jeu, le reste du début de la période
    n'est dans aucune vidéo (non filmé). Pour la page Statistiques, qui ne bornait rien dès qu'une capture partait du
    curseur (P2-1920). ``start`` : ``video_start_in_period`` / ``assumed_video_start`` portant ``capture_start``.
    Renvoie période, ``first_clock`` (première lecture), ``bound_clock`` (chrono le plus haut que le début du lien peut
    montrer : période − part hors du lien), ``missing_play_s`` (part hors du lien), ``origin`` (curseur), ``part`` ;
    ``assumed`` (durée supposée) avec ``sure`` / ``sure_missing_s`` quand une part est sûre quelle que soit la durée
    (aucune période ne dure moins de 3:00). None si la part hors du lien reste dans la tolérance."""
    if not isinstance(start, dict) or not isinstance(start.get("capture_start"), dict):
        return None
    try:
        origin = float(start["capture_start"].get("second") or 0)
        beyond = float(start["missing_play_s"]) - origin
        c1, at, length = float(start["clock"]), float(start["second"]), int(start["period_length_s"])
        period = int(start["period"])
    except (TypeError, ValueError, KeyError):
        return None
    if origin <= 0 or beyond <= UNFILMED_GAP_TOLERANCE_S:
        return None
    out = {"period": period, "first_clock": c1, "second": at, "origin": origin,
           "part": start["capture_start"].get("part"), "missing_play_s": round(beyond, 1), "period_length_s": length,
           "bound_clock": int(round(length - beyond)), "hors_lien": True}
    if start.get("period_floor"):
        out["period_floor"] = start["period_floor"]
    if start.get("assumed"):
        out["assumed"] = True
        if start.get("defaut_non_confirme"):
            out["defaut_non_confirme"] = True  # P2-2180
        sure = SHORTEST_PERIOD_S - c1 - max(0.0, at - origin) - origin
        if sure > UNFILMED_GAP_TOLERANCE_S:
            out["sure"] = True
            out["sure_missing_s"] = int(sure)
    return out


def assumed_video_start(observations: list, period_s: int | None, assumed_s: int = 480,
                        origin_s: float = 0.0) -> dict | None:
    """P2-1880 : vidéo commencée en cours de période quand la durée de période n'est PAS réglée et qu'aucune borne lue ne
    permet de l'affirmer (``video_start_in_period`` → None) : mêmes critères que P2-1469 sous l'hypothèse de périodes de
    ``assumed_s`` (8:00), comme P2-1524 pour un début de période après un saut. Jamais affirmé : clé ``assumed`` ; le
    texte dit « peut-être » et « si les périodes durent 8:00 ». None si la durée est réglée."""
    if period_s or video_start_in_period(observations, period_s, origin_s):
        return None
    start = video_start_in_period(observations, assumed_s, origin_s)
    if not start:
        return None
    start["assumed"] = True
    # P3-1960 : début de période FORCÉMENT absent quand le chrono lu à l'ouverture (plus le temps de vidéo déjà écoulé et la
    # tolérance) est sous la plus courte durée de période possible (3:00) : seule la quantité reste supposée.
    seen = start["clock"] + max(0.0, start["second"] - float(origin_s or 0))
    if seen + UNFILMED_GAP_TOLERANCE_S <= SHORTEST_PERIOD_S:
        start["sure"] = True
        start["sure_missing_s"] = int(SHORTEST_PERIOD_S - seen)
    return start


def observed_period_floor(stable: list) -> dict | None:
    """P2-1519 : plus grand chrono de temps réglementaire (Q1–Q4) lu au tableau et confirmé par la lecture SUIVANTE de la
    même période (chronos cohérents, qui décomptent) : la période dure au moins ce chrono. On garde le plus petit des deux
    (borne basse). ``stable`` : lectures retenues (``_stable_score``). None si aucune paire."""
    best = None
    for a, b in zip(stable, stable[1:]):
        try:
            pa, pb = int(a.get("period")), int(b.get("period"))
        except (TypeError, ValueError):
            continue
        ca, cb = _clock(a), _clock(b)
        if pa != pb or not 1 <= pa <= 4 or ca is None or cb is None or ca - cb < 1 or not _clocks_agree(a, b):
            continue
        if best is None or cb > best["clock"]:
            best = {"period": pa, "clock": int(cb), "second": float(b.get("second") or 0)}
    return best


def video_end_unfilmed(observations: list) -> dict | None:
    """P2-1455 : vidéo arrêtée AVANT la fin du match (première mi-temps seule, capture interrompue…). Les deux dernières
    lectures en jeu retenues sont de la même période Qp (1 à 4, prolongations exclues) et aucune lecture « final » n'a
    été vue ; en Q4, le dernier chrono lu, corroboré par la lecture précédente qui décompte, doit dépasser la tolérance
    (20 s). Renvoie la période, le dernier chrono lu et les périodes suivantes jamais filmées ; rien n'est compté."""
    rows = [dict(o) for o in observations or []]
    if any(_status_kind(r) == "final" for r in _valid_score_rows(rows)):
        return None
    stable = [r for r in _stable_score(rows) if not _status_blocked(r)]
    if len(stable) < 2:
        return None
    prev, last = stable[-2], stable[-1]
    try:
        p, q = int(last.get("period")), int(prev.get("period"))
    except (TypeError, ValueError):
        return None
    if p != q or not 1 <= p <= 4:
        return None
    clock, before = _clock(last), _clock(prev)
    if p == 4 and not (clock is not None and before is not None and before - clock >= 2
                       and clock > UNFILMED_GAP_TOLERANCE_S):
        return None
    out = {"period": p, "clock": clock, "second": float(last.get("second") or 0),
           "later_periods": list(range(p + 1, 5))}
    # P2-1940 : dernier score lu (gauche, droite) : une fin de période non filmée n'explique pas un but de la feuille de cette
    # période quand ce score atteint déjà le total de la feuille jusqu'à la fin de la période.
    try:
        out["score"] = [int(last["home_score"]), int(last["away_score"])]
    except (KeyError, TypeError, ValueError):
        pass
    # P3-1760 : première lecture confirmée de cette période (score, chrono, instant) : le contrôle des feuilles de période sait
    # si le tableau comptait déjà moins de buts que les feuilles des périodes précédentes au début de la période de l'arrêt.
    for r in stable[:-1]:
        try:
            if int(r.get("period")) != p or not r.get("score_state_confirmed"):
                continue
            out["period_start"] = {"left": int(r["home_score"]), "right": int(r["away_score"]), "clock": _clock(r),
                                   "second": float(r.get("second") or 0)}
        except (KeyError, TypeError, ValueError):
            continue
        break
    # P3-2010 (lacune 640) : fin de la période précédente lue (dernière lecture confirmée de Q(p-1), chrono à 0:00) : le contrôle
    # des feuilles de période y renvoie, plutôt qu'à la première lecture de Qp, quand le tableau y compte déjà moins de buts.
    for i in range(len(stable) - 2, -1, -1):
        r, nxt = stable[i], stable[i + 1]
        try:
            if int(r.get("period")) != p - 1:
                continue
            # lecture confirmée, ou relue à l'identique par la lecture confirmée suivante (début de Qp)
            same_next = bool(nxt.get("score_state_confirmed")) and (int(nxt["home_score"]), int(nxt["away_score"])) == (
                int(r["home_score"]), int(r["away_score"]))
            # P3-2021 (sonde 642) : ou même score que la lecture confirmée précédente de la même période (le score ne
            # redescend pas) — quand un but marqué dans le début non filmé de Qp change la lecture suivante.
            prv = stable[i - 1] if i >= 1 else None
            same_prev = bool(prv is not None and prv.get("score_state_confirmed") and int(prv.get("period") or 0) == p - 1
                             and (int(prv["home_score"]), int(prv["away_score"])) == (int(r["home_score"]), int(r["away_score"])))
            if not (r.get("score_state_confirmed") or same_next or same_prev):
                break
            c = _clock(r)
            if c is None or c > 0:
                break
            out["prev_period_end"] = {"left": int(r["home_score"]), "right": int(r["away_score"]), "clock": c,
                                      "second": float(r.get("second") or 0), "period": p - 1}
        except (KeyError, TypeError, ValueError):
            continue
        break
    return out


def _end_at(end: dict) -> str:
    return f"Q{end['period']} {_mmss(end['clock'])}" if end["clock"] is not None else f"Q{end['period']}"


def _end_rest(end: dict) -> str:
    later = end["later_periods"]
    if end["clock"] == 0:
        return ", ".join(f"Q{q}" for q in later)
    return f"fin de Q{end['period']}" + (f" et {', '.join(f'Q{q}' for q in later)}" if later else "")


def _end_plural(end: dict) -> bool:
    later = end["later_periods"]
    return (end["clock"] == 0 and len(later) > 1) or (end["clock"] != 0 and bool(later))


def _end_measured(end: dict) -> str:
    return "mesurées" if _end_plural(end) else "mesurée"


def video_end_sentence(end: dict, link_parts: list | None = None) -> str:
    """Phrase « Vidéo arrêtée avant la fin du match … non filmée(s) » du diagnostic (P2-1455). P2-2520 : match en
    plusieurs liens YouTube, dernière partie capturée en entier : instant de la chronologie du match (et de la vidéo de
    la partie), et ce qui suit n'est dans aucun lien du match."""
    if link_parts:
        # la dernière lecture peut tomber dans une vidéo qui n'est pas la dernière (vidéo suivante = passage revu, lien
        # en double) : « la dernière du match » / « dans aucun lien du match » seulement si c'est la dernière vidéo.
        sec = float(end["second"])
        last = max(link_parts, key=lambda x: x[1])
        in_last = sec + 0.05 >= last[1]
        return (f" Vidéo arrêtée avant la fin du match (dernière lecture du tableau : {_end_at(end)}, à "
                f"{place_fr(sec, link_parts, inline=True)}{', la dernière du match' if in_last else ''}) : "
                f"{_end_rest(end)} non filmée{'s' if _end_plural(end) else ''}"
                f"{' (dans aucun lien du match)' if in_last else ''} ; aucune action de ces moments n’est vue, le score "
                "final n’est pas lu.")
    return (f" Vidéo arrêtée avant la fin du match (dernière lecture du tableau : {_end_at(end)}, à "
            f"{_sec_fr(end['second'])} de la vidéo) : {_end_rest(end)} non filmée{'s' if _end_plural(end) else ''}"
            " ; aucune action de ces moments n’est vue, le score final n’est pas lu.")


LATER_BEYOND_LINKS_TOLERANCE_S = 2.0


def _later_beyond_links(end: dict, cut: dict) -> bool:
    """P3-2274 : dernière vidéo du match capturée courte : vrai si le chrono restant de la période en cours à la dernière
    lecture couvre (à ``LATER_BEYOND_LINKS_TOLERANCE_S`` près) tout le temps de lien qui suit cette lecture jusqu'à la
    fin de la partie : le chrono ne s'écoule jamais plus vite que la vidéo, la période ne peut donc pas finir dans le
    lien et les périodes suivantes (``later_periods``) n'y sont pas. Chrono ou instants inconnus → faux."""
    try:
        if not end.get("later_periods") or end.get("clock") is None:
            return False
        remaining_link = float(cut["to_s"]) - float(end["second"])
        return float(end["clock"]) + LATER_BEYOND_LINKS_TOLERANCE_S >= remaining_link > 0
    except (KeyError, TypeError, ValueError):
        return False


def _short_last_part(end: dict, short: list) -> dict | None:
    """P3-1733 : partie du lien capturée seulement en partie (P2-1731) qui contient la dernière lecture du tableau."""
    try:
        second = float(end["second"])
    except (KeyError, TypeError, ValueError):
        return None
    for item in sorted(short or [], key=lambda x: -int(x.get("part") or 0)):
        if item.get("refilmed_in_next"):
            continue  # P1-2260 : suite de la partie remontrée par la vidéo suivante
        try:
            offset = (float(item["offset_s"]) if item.get("offset_s") is not None  # P1-2260 : ``to_s`` borné
                      else float(item["to_s"]) - float(item["duration_s"]))
        except (KeyError, TypeError, ValueError):
            continue
        if offset - 0.5 <= second <= float(item["from_s"]) + 0.5:
            captured = float(item["captured_s"])
            start = float(item.get("start_s") or 0)
            return {"part": int(item["part"]), "captured_s": captured, "duration_s": float(item["duration_s"]),
                    "to_s": float(item["to_s"]), "start_s": start, "from_s": float(item["from_s"]),
                    "last_part": bool(item.get("last_part")),  # P3-2271
                    "single_link": bool(item.get("single_link")),  # P1-2273
                    "txt": (f"lien capturé seulement {short_part_span(captured, start)} (durée du lien : "
                            f"{_mmss(float(item['duration_s']))})" if item.get("single_link") else
                            f"partie {int(item['part'])} du lien capturée seulement {short_part_span(captured, start)} "
                            f"(durée de la partie : {_mmss(float(item['duration_s']))})")}
    return None


def mark_shorter_than_earlier_capture(diag: dict, found: dict) -> None:
    """P3-1733 : lien unique dont la dernière capture s'arrête avant une capture précédente (P2-1732) : la phrase « vidéo
    arrêtée … non filmée(s) » devient « pas encore mesurée(s) » (non filmée seulement si la vidéo s'arrête vraiment là),
    et ``video_end_unfilmed`` porte ``capture_short`` pour la page Statistiques. Rien n'est fusionné ni compté."""
    end = diag.get("video_end_unfilmed")
    if not isinstance(end, dict) or end.get("uncaptured_parts") or end.get("capture_short"):
        return
    try:
        old = video_end_sentence(end)
    except (KeyError, TypeError, ValueError):
        return
    new = (f" Dernière capture arrêtée avant la fin du match (dernière lecture du tableau : {_end_at(end)}, à "
           f"{_sec_fr(end['second'])} de la vidéo) : {_end_rest(end)} pas encore {_end_measured(end)} (non "
           f"{'filmées' if _end_plural(end) else 'filmée'} seulement si la vidéo s’arrête là : une capture précédente "
           "allait plus loin) ; aucune action de ces moments n’est vue, le score final n’est pas lu.")
    message = str(diag.get("message") or "")
    if old in message:
        diag["message"] = message.replace(old, new)
    end["capture_short"] = {"earlier_s": found.get("earlier_s"), "latest_s": found.get("latest_s"),
                            "txt": "dernière capture du lien plus courte qu’une capture précédente"}


def shorter_than_earlier_capture(latest: list, earlier_runs: list) -> dict | None:
    """P2-1732 : dernière lecture fiable (hors relectures / pauses) de la dernière capture comparée à celle de chaque
    capture précédente du même match ; la plus longue des précédentes, si elle va au moins 10 s plus loin, est dite.
    Rien n'est compté ni deviné."""
    def last_read(rows):
        good = [r for r in rows or [] if isinstance(r, dict) and not r.get("is_replay")
                and _status_kind(r) not in {"replay", "break"} and _period_of(r) is not None]
        return max(good, key=lambda r: float(r.get("second") or 0), default=None)

    mine = last_read(latest)
    if mine is None:
        return None
    stop = float(mine.get("second") or 0)
    best = None
    for rows in earlier_runs or []:
        row = last_read(rows)
        if row is not None and float(row.get("second") or 0) > stop + 10 and (
                best is None or float(row.get("second") or 0) > float(best.get("second") or 0)):
            best = row
    if best is None:
        return None

    def read(row):
        clk = _clock(row)
        score = (f", score {row['home_score']}–{row['away_score']}" if row.get("home_score") is not None
                 and row.get("away_score") is not None else "")
        return f"Q{_period_of(row)}" + (f" {_mmss(clk)}" if clk is not None else "") + score
    far = float(best.get("second") or 0)
    note = (f"Une capture précédente de ce match allait plus loin (dernière lecture du tableau : {read(best)} à {_sec_fr(far)}, "
            f"contre {read(mine)} à {_sec_fr(stop)} pour la dernière capture) : si c'est le même lien, la vidéo continue après "
            "l'arrêt de la dernière capture, et ce qui suit n'est pas encore mesuré plutôt que non filmé — le rapport ne garde "
            "que la dernière capture ; recapturer le lien en entier.")
    return {"latest_s": round(stop, 1), "earlier_s": round(far, 1), "note": note}


def _play_outside_links(before, after, period_s=None):
    """P2-2291 (sonde 669, ``sonde_youtube_capture.py --parties 2 --lille-saut --recapture courte-apres --recapture-partie 1``) :
    partie 1 du lien capturée courte (dernière lecture Q1 1:02 à 27,8 s), lecture suivante au début de la vidéo 2 (Q2 1:30
    à 90 s) : tout le jeu entre les deux passait pour « pas encore mesuré — recapturer la partie 1 », but(s) « pas encore
    vu(s) », alors que de Q1 1:02 à Q2 1:30 il y a au moins 2:32 de jeu (périodes d'au moins 3:00) pour 1:02 de vidéo : le
    début de Q2 n'est dans aucun lien, aucune recapture ne le montrera. Jeu au chrono entre les deux lectures (borne basse :
    durée de période réglée, sinon la plus courte possible) comparé à la vidéo écoulée (le chrono ne court pas plus vite
    que la vidéo) ; au-delà de la tolérance → {'play_s', 'video_s', 'outside_s', 'basis'}. Sinon None."""
    if not before or not after:
        return None
    (sb, b), (sa, a) = before, after
    pb, pa, cb, ca = _period_of(b), _period_of(a), _clock(b), _clock(a)
    if None in (pb, pa, cb, ca) or pa < pb or not 1 <= pa <= 4:
        return None
    length = int(period_s) if period_s else SHORTEST_PERIOD_S
    if pa == pb:
        play = float(cb) - float(ca)
    else:
        play = float(cb) + (pa - pb - 1) * length + max(0.0, length - float(ca))
    video = max(0.0, float(sa) - float(sb))
    extra = play - video
    if extra <= UNFILMED_GAP_TOLERANCE_S:
        return None
    basis = f"période réglée à {_mmss(length)}" if period_s else f"périodes d'au moins {_mmss(SHORTEST_PERIOD_S)}"
    if pa == pb:
        basis = "même période"
    return {"play_s": round(play, 1), "video_s": round(video, 1), "outside_s": round(extra, 1), "basis": basis}


def short_captured_parts(observations: list, short_parts, period_s: int | None = None, known_from=None) -> list[dict]:
    """P2-1731 : partie du lien dont la dernière capture (seule agrégée) s'arrête bien avant la fin de la partie
    (``short_parts`` de l'agrégat : partie, décalage, durée lue, durée de la partie, capture précédente plus longue).
    Dernière lecture du tableau dans la partie, première lecture après (partie suivante), score avant / après. Rien
    n'est compté ni deviné ; la fin de partie est dite « pas encore mesurée »."""
    rows = []
    for r in observations or []:
        if not isinstance(r, dict) or r.get("is_replay") or _status_kind(r) in {"replay", "break"}:
            continue
        if _period_of(r) is None:
            continue
        rows.append((float(r.get("second") or 0), r))
    rows.sort(key=lambda x: x[0])

    def read(second, row):
        clk = _clock(row)
        score = (f", score {row['home_score']}–{row['away_score']}" if row.get("home_score") is not None
                 and row.get("away_score") is not None else "")
        return f"Q{_period_of(row)}" + (f" {_mmss(clk)}" if clk is not None else "") + score + f" à {_sec_fr(second)}"
    out = []
    for item in short_parts or []:
        try:
            part, offset = int(item["part"]), float(item["offset_s"])
            captured, duration = float(item["captured_s"]), float(item["duration_s"])
        except (KeyError, TypeError, ValueError):
            continue
        stop, end = offset + captured, offset + duration
        before = [x for x in rows if offset - 0.5 <= x[0] <= stop + 0.5]
        after = [x for x in rows if x[0] >= end - 0.5]
        start = float(item.get("start_s") or 0)  # P2-1910
        single = bool(item.get("single_link"))  # P1-2273 : lien unique (une seule vidéo)
        head = (f"Lien capturé seulement {short_part_span(captured, start)} (durée du lien : {_mmss(duration)}, dernière "
                "capture)" if single else
                f"Partie {part} du lien capturée seulement {short_part_span(captured, start)} (durée de la partie : "
                f"{_mmss(duration)}, dernière capture de cette partie)")
        seen = item.get("refilmed_in_next") if isinstance(item.get("refilmed_in_next"), dict) else None
        if seen:
            # P1-2260 : la suite de la partie est remontrée au début de la vidéo suivante (recouvrement mesuré) : vue
            nxt = int(seen.get("part") or part + 1)
            label = (f"{head} : la suite de cette partie (de {_mmss(stop)} à {_mmss(end)} de la chronologie du match) est "
                     f"remontrée au début de la vidéo {nxt}"
                     + (f", qui reprend dès le début de la vidéo {part}" if seen.get("from_start") else "")
                     + f" (recouvrement mesuré), où elle est lue de {_mmss(float(seen['from_s']))} à "
                     f"{_mmss(float(seen['to_s']))} : ce passage du jeu est vu, rien n’y manque.")
            if item.get("earlier_longer_s"):
                label += (f" Une capture précédente de cette partie couvrait {_mmss(float(item['earlier_longer_s']))} : le "
                          "rapport ne garde que la dernière capture de chaque partie.")
            out.append({"part": part, "from_s": round(stop, 1), "to_s": round(end, 1), "label": label,
                        "offset_s": offset, "captured_s": round(captured, 1), "duration_s": duration, "start_s": start,
                        "refilmed_in_next": dict(seen), "score_before": None, "score_after": None,
                        "read_before": None, "read_after": None})
            continue
        resumes = item.get("next_resumes_s")  # P1-2260 : la vidéo suivante ne reprend qu'après la fin de la capture
        if resumes is not None and stop < float(resumes) < end:
            end = float(resumes)
            after = [x for x in rows if x[0] >= offset + duration - 0.5]
        label = (f"{head} : de {_mmss(stop)} à {_mmss(end)} {'du lien' if single else 'de la chronologie du match'}, "
                 "pas encore mesuré"
                 + (f" (la vidéo {part + 1} reprend le jeu de la partie {part} à {_mmss(end)} : la suite y est remontrée)"
                    if resumes is not None and end == float(resumes) else ""))
        reads = []
        if before:
            reads.append(f"dernière lecture du tableau{'' if single else ' dans cette partie'} : {read(*before[-1])}")
        if after:
            reads.append(f"lecture suivante : {read(*after[0])}")
        if reads:
            label += " (" + " ; ".join(reads) + ")"
        label += (" — recapturer le lien en entier (ou coder ce passage sur son lecteur)" if single else
                  f" — recapturer la partie {part} en entier") + " ; aucune action de ce passage n’est vue."
        bs = as_ = None
        outside = _play_outside_links(before[-1] if before else None, after[0] if after else None, period_s)  # P2-2291
        known = before and any(x is not None and abs(float(x) - before[-1][0]) <= 1 for x in known_from or [])
        if outside and not known:  # morceau déjà listé (« Morceaux du match absents ») : pas répété
            label += (f" Entre ces deux lectures, au moins {_mmss(outside['play_s'])} de jeu au chrono ({outside['basis']}) "
                      f"pour {_mmss(outside['video_s'])} de vidéo : au moins {_mmss(outside['outside_s'])} de ce jeu ne "
                      "sont dans aucun lien du match (non filmées, aucune recapture ne les montrera).")
        if before and after:
            b, a = before[-1][1], after[0][1]
            bs, as_ = (b.get("home_score"), b.get("away_score")), (a.get("home_score"), a.get("away_score"))
            if None not in bs and None not in as_:
                label += (f" Score lu inchangé ({bs[0]}–{bs[1]}) avant et après." if bs == as_ else
                          f" Score lu {bs[0]}–{bs[1]} avant, {as_[0]}–{as_[1]} après : but(s) marqué(s) pendant ce passage, "
                          "pas encore vu(s)." if not outside else
                          f" Score lu {bs[0]}–{bs[1]} avant, {as_[0]}–{as_[1]} après : but(s) marqué(s) pendant ce passage "
                          "(pas encore vu(s), visible(s) en recapturant la partie) ou pendant le jeu hors des liens (non "
                          "filmé(s)).")
        if item.get("earlier_longer_s"):
            label += (f" Une capture précédente de cette partie "
                      + (f"couvrait {_mmss(float(item['earlier_longer_s']))}" if start <= 0.5 else
                         f"allait jusqu’à {_mmss(float(item['earlier_longer_s']))} de la partie")
                      + " : le rapport "
                      "ne garde que la dernière capture de chaque partie.")
        def edge(x):  # P2-2091 : lecture qui borne le passage non capturé (page Statistiques : morceau absent du déroulé)
            return ({"period": _period_of(x[1]), "clock": _clock(x[1]), "second": round(x[0], 1)} if x else None)
        out.append({"part": part, "from_s": round(stop, 1), "to_s": round(end, 1), "label": label, "offset_s": offset,
                    "captured_s": round(captured, 1), "duration_s": duration, "start_s": start,  # P3-1733, P2-1910
                    "last_part": bool(item.get("last_part")), "single_link": single,  # P3-2271, P1-2273
                    "outside_links_s": outside["outside_s"] if outside else None,  # P2-2291
                    "score_before": list(bs) if bs else None, "score_after": list(as_) if as_ else None,
                    "read_before": edge(before[-1] if before else None), "read_after": edge(after[0] if after else None)})
    return out


def uncaptured_middle_parts(observations: list, captured, missing, period_s: int | None = None) -> list[dict]:
    """P3-1613 : match en plusieurs liens YouTube dont une partie du MILIEU n'est pas encore capturée (parties 1 et 3
    capturées, partie 2 non) : seule l'en-tête « Parties non capturées : 2 » le disait, sans les périodes qu'elle contient
    (aucun changement de période n'est lu à travers une partie manquante). Dernière lecture du tableau avant la partie
    manquante, première après : périodes entre les deux, fin / début de période seulement d'après le chrono lu (début
    affirmé seulement si la durée de période est réglée), score avant / après. Rien n'est compté, rien n'est deviné."""
    captured = sorted({int(n) for n in captured or []})
    missing = sorted({int(n) for n in missing or []})
    runs: list[list[int]] = []
    for n in missing:
        if runs and runs[-1][-1] == n - 1:
            runs[-1].append(n)
        else:
            runs.append([n])
    rows = []
    for r in observations or []:
        if not isinstance(r, dict) or r.get("is_replay") or _status_kind(r) in {"replay", "break"}:
            continue
        try:
            part = int(r.get("partie"))
        except (TypeError, ValueError):
            continue
        if _period_of(r) is None:
            continue
        rows.append((float(r.get("second") or 0), part, r))
    rows.sort(key=lambda x: x[0])
    out = []
    for run in runs:
        first, last = run[0], run[-1]
        if not any(n < first for n in captured) or not any(n > last for n in captured):
            continue  # parties manquantes au début (P2-1458) ou à la fin (P2-1612) : dites ailleurs
        before = [x for x in rows if x[1] < first]
        after = [x for x in rows if x[1] > last]
        if not before or not after:
            continue
        b, a = before[-1][2], after[0][2]
        bp, ap, bc, ac = _period_of(b), _period_of(a), _clock(b), _clock(a)
        if ap < bp:
            continue  # chronologie incohérente : rien affirmé
        pieces = []
        if ap == bp:
            pieces.append(f"suite de Q{bp}")
        else:
            if bc is None or bc > 1:
                pieces.append(f"fin de Q{bp}")
            pieces += [f"Q{q}" for q in range(bp + 1, ap)]
            if period_s and ac is not None and ac < int(period_s) - 5:
                pieces.append(f"début de Q{ap}")
        if not pieces:
            pieces.append(f"passage entre Q{bp} et Q{ap}")
        what = pieces[0] if len(pieces) == 1 else ", ".join(pieces[:-1]) + " et " + pieces[-1]
        many_parts = len(run) > 1
        names = ", ".join(str(n) for n in run)

        def read(row):
            clk = _clock(row)
            score = (f", score {row['home_score']}–{row['away_score']}" if row.get("home_score") is not None
                     and row.get("away_score") is not None else "")
            return f"Q{_period_of(row)}" + (f" {_mmss(clk)}" if clk is not None else "") + score
        bs = (b.get("home_score"), b.get("away_score"))
        as_ = (a.get("home_score"), a.get("away_score"))
        score_note = ""
        if None not in bs and None not in as_:
            score_note = (f" Score lu inchangé ({bs[0]}–{bs[1]}) avant et après." if bs == as_ else
                          f" Score lu {bs[0]}–{bs[1]} avant, {as_[0]}–{as_[1]} après : but(s) marqué(s) pendant "
                          f"{'ces parties' if many_parts else 'cette partie'}, pas encore vu(s).")
        masc = any(x.startswith(("début", "passage")) for x in pieces)
        agree = ("é" if masc else "ée") + ("s" if len(pieces) > 1 else "")
        label = (f"{'Parties' if many_parts else 'Partie'} {names} du lien pas encore capturée{'s' if many_parts else ''} "
                 f"(dernière lecture du tableau avant : {read(b)} à {_sec_fr(before[-1][0])} de la chronologie du match, "
                 f"partie {before[-1][1]} ; première lecture après : {read(a)} à {_sec_fr(after[0][0])}, partie {after[0][1]}) : "
                 f"{what} pas encore mesur{agree} — "
                 f"{'les' if many_parts else 'la'} capturer pour compléter le match ; aucune action de ces moments n’est vue."
                 + score_note)
        out.append({"parts": run, "periods": list(range(bp + 1, ap)), "label": label,
                    "score_before": list(bs), "score_after": list(as_)})
    return out


def periods_read(observations: list) -> set[int]:
    """P1-1611 : périodes lues au tableau au moins deux fois de suite (relectures et lectures isolées contredites écartées)."""
    from services.autonomous_engine import without_period_spikes
    rows = [r for r in without_period_spikes([dict(o) for o in observations or [] if isinstance(o, dict)])
            if r.get("period") in (1, 2, 3, 4, 5, 6, 7, 8) and not r.get("is_replay") and _status_kind(r) != "replay"]
    seen, prev = set(), None
    for row in rows:
        q = int(row["period"])
        if q == prev:
            seen.add(q)
        prev = q
    return seen


def missing_periods(candidates: list) -> list[int]:
    """Périodes absentes de la vidéo d'après les changements de période lus au tableau (lectures stables) :
    périodes sautées entre deux lectures, et périodes avant la première période lue (vidéo commencée en Q3)."""
    changes = []
    for c in candidates or []:
        if c.get("event_type") != "period_change_candidate":
            continue
        ev = c.get("evidence") or {}
        try:
            changes.append((float(c.get("second") or 0), int(ev.get("before_period")),
                            [int(q) for q in ev.get("skipped_periods") or []]))
        except (TypeError, ValueError):
            continue
    if not changes:
        return []
    changes.sort(key=lambda row: row[0])
    first = changes[0][1]
    missing = set(range(1, first)) if 1 < first <= 8 else set()
    for _second, _before, skipped in changes:
        missing.update(q for q in skipped if 1 <= q <= 8)
    return sorted(missing)


def uploaded_parts_overlaps(observations: list, parts: list) -> list[dict]:
    """P2-1470 : fichiers vidéo importés ensemble (vidéo assemblée, manifeste ``services.video_parts``) qui se RECOUVRENT :
    le 2e fichier reprend avant la fin du 1er (deux téléphones, enregistrement relancé). Les buts revus ne sont comptés
    qu'une fois (un score ne redescend pas), mais ce passage était analysé deux fois sans que rien ne le dise.

    Même mesure que pour les liens YouTube (P1-1043, ``youtube_parts.measured_overlap``) : un même chrono du tableau lu à
    la fin d'un fichier et au début du suivant ; rien n'est affirmé sans au moins 3 écarts concordants. ``parts`` :
    lignes du manifeste (``index``, ``name``, ``offset``, ``duration``), instants de la vidéo assemblée."""
    if not isinstance(parts, list) or len(parts) < 2:
        return []
    from services.youtube_parts import measured_overlap
    try:
        bounds = sorted((float(p.get("offset") or 0), int(p.get("index") or i + 1), str(p.get("name") or ""))
                        for i, p in enumerate(parts) if isinstance(p, dict))
    except (TypeError, ValueError):
        return []
    buckets: list[list[dict]] = [[] for _ in bounds]
    for row in observations or []:
        if not isinstance(row, dict) or row.get("is_replay"):
            continue
        try:
            second = float(row.get("second"))
        except (TypeError, ValueError):
            continue
        k = max((i for i, b in enumerate(bounds) if second >= b[0]), default=None)
        if k is not None:
            buckets[k].append(row)
    out = []
    for k in range(1, len(bounds)):
        lap, method = measured_overlap(buckets[k - 1], buckets[k]), "same_clock"
        if lap is None:
            lap, method = _junction_clock_reversal(buckets[k - 1], buckets[k], bounds[k][0] - bounds[k - 1][0]), "reversal"
        if lap is None:
            # P1-2201 (sonde 660) : le fichier remontre un passage d'un fichier PLUS ANCIEN que le précédent (même partie
            # importée deux fois, sans être placée juste après elle par l'ordre des noms) : chrono qui recule de plus que
            # la durée du fichier précédent, non mesuré — ses lectures (score revu 1–0 après 1–1) passaient pour un but
            # « absent du codage » et un score codé « au-dessus du tableau ».
            ends = [b[0] for b in bounds[k + 1:]] + [_parts_end(parts)]
            earlier = _earlier_clock_replay(buckets[:k], buckets[k], bounds[k][0], ends[0])
            if earlier is None:
                continue
            lap, shift, src = earlier
            out.append({"parts": [bounds[src][1], bounds[k][1]], "names": [bounds[src][2], bounds[k][2]],
                        "seconds": lap, "junction_second": bounds[k][0], "method": "earlier", "shift": shift,
                        "previous": [bounds[k - 1][1], bounds[k - 1][2]]})
            continue
        row = {"parts": [bounds[k - 1][1], bounds[k][1]], "names": [bounds[k - 1][2], bounds[k][2]],
               "seconds": lap, "junction_second": bounds[k][0], "method": method}
        if lap >= bounds[k][0] - bounds[k - 1][0] - 3:
            # P3-2212 (sonde 661 `--doublon video-reenc-avant`) : le fichier reprend dès le DÉBUT du précédent (tout le fichier
            # précédent est revu) : même partie importée deux fois ? — avant, seul « reprend environ 1:30 avant la fin » était dit.
            row["from_start"] = True
        out.append(row)
    return out


def _parts_end(parts: list) -> float | None:
    """Fin de la vidéo assemblée d'après le manifeste (début + durée de la dernière partie), None si inconnue."""
    try:
        return max(float(p.get("offset") or 0) + float(p.get("duration")) for p in parts if isinstance(p, dict))
    except (TypeError, ValueError):
        return None


def _earlier_clock_replay(earlier_buckets: list, after: list, junction: float, file_end: float | None):
    """P1-2201 : (secondes du fichier revues, décalage entre les deux fois filmées, indice du fichier déjà filmé) quand les
    lectures du début du fichier (au moins 3, même période, chrono qui décompte normalement) retrouvent CHACUNE le même
    chrono de la même période dans un fichier antérieur, avec des décalages concordants (± 3 s) et un chrono plus haut
    qu'à la fin du fichier précédent (il recule à la jonction) ; None sinon. Le passage revu va jusqu'à la dernière lecture
    du fichier dont le chrono était déjà lu au même décalage (fin du fichier si toutes)."""
    def usable(rows):
        out = []
        for r in rows or []:
            try:
                if r.get("period") in (None, "") or r.get("clock_seconds") is None:
                    continue
                out.append((float(r["second"]), str(r["period"]), float(r["clock_seconds"]),
                            (r.get("home_score"), r.get("away_score"))))
            except (KeyError, TypeError, ValueError):
                continue
        return sorted(out)
    b = usable(after)
    prev = usable(earlier_buckets[-1]) if earlier_buckets else []
    if len(b) < 3 or not prev:
        return None
    head = b[:3]
    if len({x[1] for x in head}) != 1:
        return None
    if prev[-1][1] == head[0][1]:
        if head[0][2] - prev[-1][2] < 3:
            return None
    else:
        # P1-2210 (sonde 661) : copie d'une partie placée après un fichier d'une AUTRE période (Q1, Q2, puis la copie de
        # Q1) : la période RECULE à la jonction ; même mesure ensuite (3 chronos et scores retrouvés au même décalage).
        try:
            if int(head[0][1]) >= int(prev[-1][1]):
                return None
        except ValueError:
            return None
    for (t1, _, c1, _s1), (t2, _, c2, _s2) in zip(head, head[1:]):
        if t2 <= t1 or abs((c1 - c2) - (t2 - t1)) > 2:
            return None  # chrono arrêté ou lecture incohérente : rien n'est affirmé
    # chronos déjà filmés : chaque lecture d'un fichier antérieur, et entre deux lectures successives du même fichier où le
    # chrono tourne normalement (lectures espacées), l'instant interpolé — (indice du fichier, t, période, chrono haut,
    # chrono bas, scores possibles)
    olds = []
    for i, rows in enumerate(earlier_buckets):
        seq = usable(rows)
        for (t1, p1, c1, s1), (t2, p2, c2, s2) in zip(seq, seq[1:]):
            if p1 == p2 and 0 < t2 - t1 <= 30 and abs((c1 - c2) - (t2 - t1)) <= 2:
                olds.append((i, t1, p1, c1, c2, (s1, s2)))
        olds.extend((i, t, p, c, c, (sc,)) for t, p, c, sc in seq)

    def same(a, b):  # score revu identique (lecture absente d'un côté : non contredit)
        return None in a or None in b or tuple(map(str, a)) == tuple(map(str, b))

    def match(row, shift=None):
        t, period, clock, score = row
        cands = [(i, t - (ot + max(0.0, hi - clock))) for i, ot, op, hi, lo, scores in olds
                 if op == period and lo - 1.5 <= clock <= hi + 1.5 and ot < junction and any(same(score, x) for x in scores)]
        if shift is not None:
            cands = [c for c in cands if abs(c[1] - shift) <= 3]
        return cands
    found = next(((src, shift) for src, shift in match(head[0])
                  if all(match(row, shift=shift) for row in head[1:])), None)
    if found is None:
        return None
    src, shift = found
    last, stop = head[-1][0], None
    for row in b[3:]:
        t = row[0]
        if not match(row, shift=shift):
            stop = t  # 1re lecture à un chrono jamais lu avant : la suite du fichier est nouvelle
            break
        last = t
    if stop is None:
        stop = file_end if file_end is not None and file_end > last else last + 1.0
    lap = round(stop - junction, 1)
    return (lap, round(shift, 1), src) if lap >= 3 else None


def _junction_clock_reversal(before: list, after: list, span: float) -> float | None:
    """P2-1542 : recouvrement mesuré par le chrono qui RECULE à la jonction de deux fichiers, quand les lectures sont trop
    espacées pour trouver 3 chronos communs (P2-1470). Les deux dernières lectures du 1er fichier et les deux premières du
    suivant : même période, chrono qui tourne normalement de chaque côté (1 s de jeu par seconde de vidéo, ± 2 s), puis
    chrono plus haut au début du suivant qu'à la fin du précédent (au moins 3 s) sans score plus haut (un score ne
    redescend pas : sinon lecture douteuse). Recouvrement = écart de chrono + vidéo écoulée entre les deux lectures."""
    def usable(rows):
        out = []
        for r in rows:
            try:
                out.append((float(r["second"]), str(r["period"]), float(r["clock_seconds"]), r))
            except (KeyError, TypeError, ValueError):
                continue
            if r.get("period") in (None, "") or r.get("clock_seconds") is None:
                out.pop()
        return sorted(out, key=lambda x: x[0])
    a, b = usable(before)[-2:], usable(after)[:2]
    if len(a) < 2 or len(b) < 2 or len({x[1] for x in a + b}) != 1:
        return None
    for (t1, _, c1, _r1), (t2, _, c2, _r2) in (a, b):
        if t2 <= t1 or c1 - c2 < 1 or abs((c1 - c2) - (t2 - t1)) > 2:
            return None  # chrono arrêté ou lecture incohérente : rien n'est affirmé
    (ta, _, ca, ra), (tb, _, cb, rb) = a[1], b[0]
    if cb - ca < 3:
        return None
    for side in ("home_score", "away_score"):
        try:
            if int(rb.get(side)) > int(ra.get(side)):
                return None
        except (TypeError, ValueError):
            continue
    lap = (cb - ca) + (tb - ta)
    if lap < 3 or lap > span:
        return None
    return round(lap, 1)


def mark_refilmed_observations(observations: list, overlaps: list) -> list:
    """P1-1534 : lectures du tableau du passage FILMÉ DEUX FOIS (fichiers importés qui se recouvrent, P2-1470 ; ex. la même
    partie importée deux fois sous deux noms, réencodée) marquées ``is_replay`` (``replay_reason`` = « refilmed_overlap »),
    comme un ralenti : le score revu (redescendu à 0–0 puis remonté) n'est plus pris pour un nouveau but au tableau par les
    contrôles du codage (« but oublié au codage », déroulé coupé « score codé faux »). Fenêtre : du début du fichier
    suivant (``junction_second``) à la fin du recouvrement mesuré (``seconds``). Copie : la liste d'origine est intacte."""
    windows = []
    for o in overlaps or []:
        try:
            start = float(o["junction_second"])
            # P1-2250 : passage revu borné à ce que la capture précédente a capturé (``refilmed_seconds``, décalage ``shift``)
            length = float(o["refilmed_seconds"]) if o.get("refilmed_seconds") is not None else float(o["seconds"])
            windows.append((start, start + length, o.get("shift")))
        except (KeyError, TypeError, ValueError):
            continue
    if not windows:
        return list(observations or [])
    out = []
    for row in observations or []:
        try:
            second = float(row.get("second")) if isinstance(row, dict) else None
        except (TypeError, ValueError):
            second = None
        window = next(((a, b, sh) for a, b, sh in windows if second is not None and a <= second < b), None)
        if window and not row.get("is_replay"):
            # P1-1546 : fenêtre gardée sur la lecture : un but codé à l'instant du passage revu (2ᵉ fois filmé) est
            # ramené à l'instant de la 1re fois (``scoreboard_clock._event_instant``) pour les contrôles du codage.
            row = dict(row, is_replay=True, replay_reason="refilmed_overlap",
                       refilmed_window=[round(window[0], 3), round(window[1], 3)])
            if window[2] is not None:  # P1-2201 : passage d'un fichier plus ancien : décalage mesuré, pas la fenêtre
                row["refilmed_shift"] = float(window[2])
        out.append(row)
    return out


def overlaps_note(overlaps: list) -> str:
    """Phrase du diagnostic pour ``uploaded_parts_overlaps`` (vide sans recouvrement mesuré)."""
    notes = []
    for o in overlaps or []:
        lap = float(o["seconds"])
        mins = f"{int(lap) // 60} min {int(lap) % 60:02d} s" if lap >= 60 else f"{lap:.0f} s"
        a, b = o["parts"]
        na, nb = (o.get("names") or ["", ""])[:2]
        how = ("chrono du tableau qui recule à la jonction, dans la même période" if o.get("method") == "reversal"
               else "même chrono du tableau lu aux deux bouts")  # P2-1542
        if o.get("method") == "earlier":  # P1-2201 : passage d'un fichier plus ancien que le précédent
            notes.append(f"le fichier {b}{f' ({nb})' if nb else ''} remontre un passage déjà filmé dans le fichier "
                         f"{a}{f' ({na})' if na else ''} (même chrono du tableau, même score, lus dans les deux ; "
                         f"environ {mins} de ce fichier ; même partie importée deux fois ?)")
            continue
        notes.append(f"le fichier {b}{f' ({nb})' if nb else ''} reprend environ {mins} avant la fin du fichier "
                     f"{a}{f' ({na})' if na else ''} ({how}"
                     + (f" ; il reprend dès le début du fichier {a} : même partie importée deux fois ?" if o.get("from_start")
                        else "") + ")")
    if not notes:
        return ""
    return (" Fichiers vidéo qui se recouvrent : " + " ; ".join(notes) + ". Ce passage du match est filmé deux fois : "
            "un but revu n’est compté qu’une fois ; une action candidate revue au début du fichier suivant et déjà vue à la fin "
            "du précédent est marquée doublon probable et exclue des totaux automatiques (gardée visible, à vérifier) ; les "
            "lectures du tableau du passage revu ne servent pas aux contrôles du codage ; les durées analysées comptent ce "
            "passage deux fois.")


def youtube_overlaps_note(windows: list) -> str:
    """P2-2221 (sonde 662) : phrase du diagnostic (page résultat) pour les liens YouTube d'un même match qui se recouvrent
    (``automatic.overlap_windows`` de ``youtube_parts.aggregate_captures``, P1-1544). Avant, seule la page Statistiques le
    disait (et seulement avec un codage) : la page résultat ne nommait que le changement de score revu. Vide sinon."""
    notes = []
    for o in windows or []:
        if not isinstance(o, dict) or o.get("kind") != "youtube":
            continue
        try:
            lap = float(o["seconds"])
            a, b = (int(x) for x in o["parts"][:2])
        except (KeyError, TypeError, ValueError):
            continue
        mins = f"{int(lap) // 60} min {int(lap) % 60:02d} s" if lap >= 60 else f"{lap:.0f} s"
        how = ("chrono du tableau qui recule à la jonction, dans la même période" if o.get("method") == "reversal"
               else "même chrono du tableau lu aux deux bouts")
        seen = o.get("previous_captured_s")
        notes.append(f"la vidéo {b} reprend environ {mins} avant la fin de la vidéo {a} ({how}"
                     + (f" ; elle reprend dès le début de la vidéo {a} : même vidéo capturée deux fois ?"
                        if o.get("from_start") else "")
                     + (f" ; seules les {int(seen) // 60}:{int(seen) % 60:02d} capturées de la vidéo {a} sont revues, la suite "
                        f"de la vidéo {b} est nouvelle" if isinstance(seen, (int, float)) else "") + ")")  # P1-2250
    if not notes:
        return ""
    return (" Vidéos YouTube qui se recouvrent : " + " ; ".join(notes) + ". Ce passage du match est filmé deux fois : un "
            "changement de score revu n’est compté qu’une fois ; les lectures du tableau du passage revu ne servent pas aux "
            "contrôles du codage ; ses instants sont placés après la fin de la vidéo précédente (retirer la durée du "
            "recouvrement pour l’heure de jeu réelle) ; les durées analysées comptent ce passage deux fois.")


def _read_periods(observations: list, min_readings: int = 3) -> dict[int, list]:
    """Lectures stables du tableau par période (au moins ``min_readings``), dans l'ordre de la vidéo."""
    from services.autonomous_engine import without_period_spikes
    rows = [r for r in without_period_spikes([dict(o) for o in observations or []]) if "period_rejected" not in r]
    by_period: dict[int, list] = {}
    for r in _stable_score(rows):
        if _status_blocked(r) or r.get("is_replay"):
            continue
        period = _period_of(r)
        if period:
            by_period.setdefault(period, []).append(r)
    return {p: rs for p, rs in by_period.items() if len(rs) >= min_readings}


def link_capture_superseded_note(captures: list, source: str = "du lien YouTube") -> str:
    """P1-1549 : fichier vidéo ajouté à un match capturé par lien YouTube (« Ajouter la vidéo du match »), analyse du
    fichier pas encore enregistrée (en cours, échouée ou jamais lancée). La dernière analyse automatique restait celle
    de la capture du lien et s'affichait comme analyse de la vidéo importée (« à 950,3 s de la vidéo », « revoir » sur le
    fichier) : chronologie d'une AUTRE vidéo. Message de mise de côté (rien n'est supprimé), avec ce que la capture avait
    lu (périodes stables, dernier score) pour ne pas le taire."""
    pieces = []
    for capture in sorted(captures or [], key=lambda c: int(c.get("part") or 0)):
        periods = _read_periods(capture.get("observations") or [])
        if not periods:
            continue
        qs = sorted(periods)
        last = periods[qs[-1]][-1]
        label = f"partie {int(capture.get('part') or 0)} du lien : " if int(capture.get("part") or 0) > 0 else ""
        pieces.append(f"{label}{', '.join(f'Q{q}' for q in qs)} lue{'s' if len(qs) > 1 else ''} au tableau, dernier "
                      f"score lu {last.get('home_score')}–{last.get('away_score')} en Q{qs[-1]}")
    read = f" ({' ; '.join(pieces)})" if pieces else ""
    return ("Analyse du fichier vidéo importé pas encore enregistrée : les lectures du tableau connues jusqu’ici viennent de "
            f"la capture {source}{read}. Le fichier importé remplace le lien et n’a pas la même chronologie : ces "
            "lectures et candidats ne sont plus affichés comme analyse de la vidéo, ni utilisés pour dater les événements, "
            "contrôler le codage ou le score. Lancer / relancer l’analyse de la vidéo importée si elle n’est pas en cours.")


def youtube_captures_not_in_file(captures: list, file_observations: list) -> dict | None:
    """P2-1545 : match capturé par lien YouTube partie par partie, puis fichier vidéo importé (« Ajouter la vidéo du
    match ») qui ne filme pas toutes les périodes lues sur ces captures (ex. Q1–Q2 capturées sur le lien, fichier de
    Q3–Q4). Le fichier importé remplace le lien : le rapport ne lit que lui et disait « Q1, Q2 absentes de la vidéo » sans
    un mot des captures qui les avaient lues. On le dit (périodes, dernier score lu sur la capture), sans rien fusionner
    ni compter : les deux vidéos n'ont pas la même chronologie.

    ``captures`` : ``[{"part": n, "observations": [...]}, ...]``. None si le fichier n'a aucune lecture stable (analyse
    pas encore faite) ou couvre toutes les périodes lues sur les captures."""
    file_periods = set(_read_periods(file_observations))
    if not file_periods:
        return None
    parts = []
    for capture in sorted(captures or [], key=lambda c: int(c.get("part") or 0)):
        periods = _read_periods(capture.get("observations") or [])
        only = sorted(set(periods) - file_periods)
        if not only:
            continue
        last = periods[max(only)][-1]
        parts.append({"part": int(capture.get("part") or 0), "periods": only,
                      "last_score": [last.get("home_score"), last.get("away_score")],
                      "last_period": max(only)})
    if not parts:
        return None
    pieces = []
    for p in parts:
        qs = ", ".join(f"Q{q}" for q in p["periods"])
        a, b = p["last_score"]
        pieces.append(f"partie {p['part']} du lien : {qs} lue{'s' if len(p['periods']) > 1 else ''} au tableau, dernier score "
                      f"lu {a}–{b} en Q{p['last_period']}")
    all_q = sorted({q for p in parts for q in p["periods"]})
    qs = ", ".join(f"Q{q}" for q in all_q)
    note = (f" Capture{'s' if len(parts) > 1 else ''} du lien YouTube non reprise{'s' if len(parts) > 1 else ''} dans ce "
            f"rapport ({' ; '.join(pieces)}) : le fichier vidéo importé remplace le lien et ne filme pas "
            f"{'cette période' if len(all_q) < 2 else 'ces périodes'} ({qs}). Rien n’en est compté ici (chronologies "
            "différentes, jamais fusionnées) ; pour l’analyser, ajouter la vidéo de "
            f"{'cette période' if len(all_q) < 2 else 'ces périodes'} au fichier (« Ajouter des parties à la vidéo », au "
            "début) ou la coder dans « Coder le match ».")
    return {"parts": parts, "periods": all_q, "note": note}
