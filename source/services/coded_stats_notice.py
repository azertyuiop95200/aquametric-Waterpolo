"""P1-308 : bandeau « statistiques codées / importées » des pages qui lisent seulement les événements tagués.

Le rapport coach (`/report`), l'analyse approfondie (`/intelligence`) et l'analyse tactique (`/tactics`) lisent la table
des événements vérifiés de l'appli ; le codage statistique (saisi sur `/codage` ou importé depuis des fichiers de stats)
est lu par le rapport statistique complet. Sans ce bandeau, un match importé depuis un CSV affichait « 0 événement
tagué » et « Score tagué —–— » sans dire où se trouvaient ses statistiques. Rien n'est recopié ni inventé : le bandeau
donne le nombre d'actions codées et le score codé (inconnu = « ? », mêmes règles que la page résultat), avec le lien.
"""


def coded_stats_notice(db, match) -> dict | None:
    """{count, name_a, name_b, score_a, score_b} du codage du match, ou None sans codage valide."""
    try:
        from analysis_result_clean_v2 import _stats_summary
        from match_stats_routes import _coding
        coding = _coding(db, match.id)
        if not coding or not coding.event_count:
            return _box_only_notice(db, match) or _team_sheet_notice(db, match)
        summary = _stats_summary(db, match)
    except Exception:
        return None
    if not summary:
        return None
    score = summary.get("score") or {}
    names = summary.get("names") or {}

    def _goals(team):
        value = score.get(team)
        return "?" if value is None else str(value)

    name_a, name_b = names.get("A") or "Équipe A", names.get("B") or "Équipe B"
    # P2-1187 : « 15 actions codées » comptait la séance de tirs au but (le rapport dit « 10 événements + 5 tirs au but »).
    shootout_n = int(summary.get("shootout_events") or 0)
    so = summary.get("shootout") or {}
    shootout = ({T: (so.get(T) or {}).get("buts") for T in ("A", "B")}
                if shootout_n and isinstance(so, dict) and so.get("A") is not None else None)
    return {"count": max(int(coding.event_count) - shootout_n, 0), "shootout_events": shootout_n, "shootout": shootout,
            "name_a": name_a, "name_b": name_b,
            "score_a": _goals("A"), "score_b": _goals("B"),
            # P2-267 : périodes réglementaires sans aucune action codée -> score partiel (bilans d'équipe)
            "missing_periods": list(summary.get("missing_periods") or []),
            # P1-318 : équipe sans aucune action propre codée (codage d'une seule équipe) -> hors bilans d'équipe
            "silent_teams": list(summary.get("silent_teams") or []),
            "teams": _team_rows(summary, {"A": name_a, "B": name_b}),
            "situations": _situation_rows(summary)}


def coded_stats_json(db, match) -> dict | None:
    """P2-218 : même renvoi que le bandeau HTML (P1-308) — sans lui, un match importé depuis des fichiers de stats
    rendait (report.json, /api/…/performance) « Score tagué —–— » et 0 événement sans dire que son codage existe. Inconnu = null, jamais 0."""
    notice = coded_stats_notice(db, match)
    if not notice:
        return None

    def _score(value):
        return None if value in (None, "?") else int(value)

    if notice.get("team_sheet_only"):  # P2-508
        return {"source": "tableau de totaux par équipe importé (sans joueuses ni chronologie)", "actions": 0,
                "players": 0, "teams": {"A": notice["name_a"], "B": notice["name_b"]},
                "score": {"A": _score(notice["score_a"]), "B": _score(notice["score_b"])},
                "shots_by_team": [], "situations": [], "report_url": f"/matches/{match.id}/statistiques"}
    if notice.get("box_only"):
        partial = notice.get("partial_scope") or ""
        return {"source": "feuille de totaux par joueuse importée (sans chronologie)"
                          + (", buts complétés par le tableau d'équipes importé" if notice.get("goals_from_team_sheet") else ""),
                "actions": 0, "players": notice["players"], "teams": {"A": notice["name_a"], "B": notice["name_b"]},
                # P2-2391 : feuille d'une partie du match seulement : score du match inconnu (null), buts de la feuille à part
                "score": ({"A": None, "B": None} if partial
                          else {"A": _score(notice["score_a"]), "B": _score(notice["score_b"])}),
                **({"partial_scope": partial,
                    "sheet_goals": {"A": _score(notice["score_a"]), "B": _score(notice["score_b"])}} if partial else {}),
                # P2-2425 : score de la feuille pas sûr (gardiennes qui encaissent plus que les buts adverses, P1-2421)
                **({"score_a_verifier": notice.get("scope_note") or "à vérifier"} if notice.get("score_doubt") else {}),
                "shots_by_team": [], "situations": [], "report_url": f"/matches/{match.id}/statistiques"}
    return {
        "source": "codage statistique (saisi sur /codage ou importé depuis des fichiers de stats)",
        "actions": notice["count"],
        "shootout_shots": notice.get("shootout_events") or 0,  # P2-1187 : tirs au but, hors « actions » du match
        "shootout_goals": notice.get("shootout"),
        "teams": {"A": notice["name_a"], "B": notice["name_b"]},
        "score": {T: (None if T in (notice.get("silent_teams") or []) else _score(notice[f"score_{T.lower()}"]))
                  for T in ("A", "B")},
        "shots_by_team": [({"team": t["name"], "goals": None, "shots": None, "pct": None}  # P2-2443 : non mesuré
                           if T in (notice.get("silent_teams") or []) else
                           {"team": t["name"], "goals": t["goals"], "shots": t["shots"], "pct": t["pct"]})
                          for T, t in zip(("A", "B"), notice["teams"])],
        "situations": [{"label": s["label"], "A": s["teams"][0], "B": s["teams"][1]} for s in notice["situations"]],
        # P2-2442 : codage arrêté avant la fin (période sans aucune action) : score de ce qui est codé seulement
        **({"periodes_non_codees": list(notice["missing_periods"])} if notice.get("missing_periods") else {}),
        # P2-2443 : équipe sans aucune action codée (codage d'une seule équipe) : son score n'est pas mesuré (listes : « score non
        # mesuré ») — le JSON exportait « 0 », un 0 supposé ; nul + nom de l'équipe à part.
        **({"equipes_sans_action": [notice["name_a"] if t == "A" else notice["name_b"] for t in notice["silent_teams"]]}
           if notice.get("silent_teams") else {}),
        "report_url": f"/matches/{match.id}/statistiques",
    }


def _box_only_notice(db, match) -> dict | None:
    """P1-316 : aucune action codée mais une feuille de totaux par joueuse importée — même bandeau, avec les buts de la
    feuille (somme des lignes de joueuses ; inconnu = « ? ») au lieu d'un silence (« 0 événement », « Score tagué —–— »)."""
    try:
        from analysis_result_clean_v2 import _box_score_summary
        from match_stats_routes import _coding, _names
        box = _box_score_summary(db, match)
        if not box:
            return None
        name_a, name_b = _names(match, _coding(db, match.id))
    except Exception:
        return None
    goals = box.get("goals") or {}
    # P2-2391 (sonde 679) : buts complétés par le tableau d'équipes, ou feuille d'une partie du match seulement (totaux de
    # « Q1.csv ») : le bandeau disait « Feuille de totaux importée · buts 3 – 1 » puis « buts = somme des lignes de
    # joueuses » (faux : 3 – 1 vient du tableau d'équipes, la feuille dit 1 – 0) ; feuille partielle seule : ses buts
    # étaient donnés comme le score du match (listes de matchs comprises).
    from_team = bool(box.get("goals_from_team_sheet"))
    partial = "" if from_team else str(box.get("partial_scope") or "")
    scope = ("buts mêlant la feuille et le tableau d'équipes importé, à vérifier" if box.get("goals_mixed")
             else "buts du tableau d'équipes importé" if from_team
             else f"buts de cette partie seulement, pas le score du match : {partial}" if partial else "")
    if not scope and not from_team:
        # P1-2421 : gardiennes qui encaissent plus de buts que l'adversaire n'en marque sur la feuille : score pas sûr
        try:
            from match_stats_routes import _box_score_conceded_doubt
            doubt = _box_score_conceded_doubt(db, match, (name_a or "Équipe A", name_b or "Équipe B"))
        except Exception:
            doubt = ""
        if doubt:
            scope = doubt[0].lower() + doubt[1:].rstrip(".")
    return {"box_only": True, "count": 0, "players": int(box.get("players") or 0),
            "name_a": name_a or "Équipe A", "name_b": name_b or "Équipe B",
            "score_a": "?" if goals.get("A") is None else str(goals["A"]),
            "score_b": "?" if goals.get("B") is None else str(goals["B"]),
            "goals_from_team_sheet": from_team, "partial_scope": partial, "scope_note": scope,
            "score_doubt": "à vérifier" in scope,  # P2-2423 : listes de matchs (score de la feuille pas sûr)
            "teams": [], "situations": []}


def _team_sheet_notice(db, match) -> dict | None:
    """P2-508 : aucune action codée ni feuille par joueuse, mais un tableau de totaux par équipe importé : score du
    tableau (tel qu'importé) au lieu d'un silence dans les listes de matchs et sur la page résultat."""
    try:
        from match_stats_routes import _coding, _names, _team_sheet
        sheet = _team_sheet(db, match)
        if not sheet:
            return None
        name_a, name_b = _names(match, _coding(db, match.id))
    except Exception:
        return None
    return {"team_sheet_only": True, "box_only": False, "count": 0, "players": 0,
            "name_a": name_a or "Équipe A", "name_b": name_b or "Équipe B",
            "score_a": str(sheet["A"]["buts"]), "score_b": str(sheet["B"]["buts"]),
            "teams": [], "situations": []}


def _team_rows(summary, names) -> list[dict]:
    """P2-215 : buts / tirs / efficacité codés par équipe (inconnu = None, mêmes règles que le rapport complet)."""
    score, shots = summary.get("score") or {}, summary.get("shots") or {}
    rows = []
    for team in ("A", "B"):
        goals, tirs = score.get(team), shots.get(team)
        rows.append({"name": names[team], "goals": goals, "shots": tirs,
                     "pct": round(100 * goals / tirs, 1) if goals is not None and tirs else None})
    return rows if any(r["goals"] is not None or r["shots"] is not None for r in rows) else []


def _situation_rows(summary) -> list[dict]:
    """P2-215 : buts / tirs codés par situation (supériorité, contre-attaque, penalty…), hors jeu placé."""
    out = []
    for s in summary.get("situations") or []:
        if s.get("situation") in ("jeu_place", "", None):
            continue
        teams = s.get("teams") or {}
        out.append({"label": s.get("label") or s.get("situation"),
                    "teams": [teams.get("A"), teams.get("B")]})
    return out


def has_video(match) -> bool:
    """Vidéo importée (fichier) ou lien enregistré ; faux pour un match créé depuis des fichiers de stats seuls."""
    return bool(getattr(match, "video_path", None) or getattr(match, "video_url", None))
