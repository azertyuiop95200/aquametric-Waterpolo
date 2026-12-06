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
    return EVENT_TYPE_LABELS.get(key) or key.replace("_", " ").strip().capitalize() or "—"


def phase_label(value) -> str:
    """Libellé français d'une phase ; phase inconnue = valeur lisible."""
    key = str(value or "")
    return PHASE_LABELS.get(key) or key.replace("_", " ").strip().capitalize() or "—"
