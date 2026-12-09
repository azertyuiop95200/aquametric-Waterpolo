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
            return None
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

    return {"count": int(coding.event_count), "name_a": names.get("A") or "Équipe A",
            "name_b": names.get("B") or "Équipe B", "score_a": _goals("A"), "score_b": _goals("B")}


def has_video(match) -> bool:
    """Vidéo importée (fichier) ou lien enregistré ; faux pour un match créé depuis des fichiers de stats seuls."""
    return bool(getattr(match, "video_path", None) or getattr(match, "video_url", None))
