"""Libellés français des types d'événements et des phases saisis à la main (P2-153).

La page du match affichait les valeurs internes (« Shot On Target », « Power Play ») dans les listes et la chronologie.
Les valeurs envoyées au serveur ne changent pas : seuls les libellés affichés sont traduits.
"""
from services.video_action_schema import EVENT_LABELS

EVENT_TYPE_LABELS = {
    **EVENT_LABELS,
    "exclusion": "Exclusion",
    "whistle": "Coup de sifflet",
}

CANDIDATE_LABELS = {
    "goal_candidate": "But candidat",
    # P2-300 : buts / variations lus au tableau (côté = chiffre de gauche ou de droite du bandeau, équipe à
    # confirmer) ; affichés avant « Goal candidate home ».
    "goal_candidate_home": "But candidat — score de gauche du bandeau",
    "goal_candidate_away": "But candidat — score de droite du bandeau",
    "score_change_window": "Variation du score au tableau",
    "score_change_window_home": "Variation du score au tableau — gauche du bandeau",
    "score_change_window_away": "Variation du score au tableau — droite du bandeau",
    # P1-564 : séance de tirs au but (chrono figé à 0:00 en fin de match) : jamais un but du match.
    "shootout_goal_candidate_home": "Tir au but réussi (séance, hors score du match) — gauche du bandeau",
    "shootout_goal_candidate_away": "Tir au but réussi (séance, hors score du match) — droite du bandeau",
    "whistle_candidate": "Coup de sifflet candidat",
    "period_change_candidate": "Changement de période candidat",
    "unclassified_action_candidate": "Action non classée candidate",
    "visual_candidate": "Moment visuel candidat",
    "vision_baseline_candidate": "Moment visuel candidat",
    "automatic_candidate": "Candidat automatique",
}

PHASE_LABELS = {
    "auto": "À confirmer",
    "even_attack": "Attaque à égalité (6c6)",
    "even_defence": "Défense à égalité (6c6)",
    "power_play": "Supériorité (6c5)",
    "penalty_kill": "Infériorité (5c6)",
    "counterattack": "Contre-attaque",
    "defensive_recovery": "Repli défensif",
    "centre_play": "Jeu au centre",
    "restart": "Remise en jeu",
}


def event_label(value) -> str:
    """Libellé français d'un type d'événement ; type inconnu = valeur lisible (« mon_type » -> « Mon type »)."""
    key = str(value or "")
    if key in CANDIDATE_LABELS:
        return f"{CANDIDATE_LABELS[key]} (à vérifier)"
    if key.endswith("_candidate") and key[:-10] in EVENT_TYPE_LABELS:
        return f"{EVENT_TYPE_LABELS[key[:-10]]} — candidat à vérifier"
    return EVENT_TYPE_LABELS.get(key) or key.replace("_", " ").strip().capitalize() or "—"


def phase_label(value) -> str:
    """Libellé français d'une phase ; phase inconnue = valeur lisible."""
    key = str(value or "")
    return PHASE_LABELS.get(key) or key.replace("_", " ").strip().capitalize() or "—"
