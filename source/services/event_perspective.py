"""Camp effectif d'un événement (P1-208).

Une joueuse renseignée sur un événement appartient TOUJOURS à l'effectif de l'équipe du match
(contrôle `player.team_id == match.team_id` dans les formulaires). Depuis P1-207, une telle action
saisie au camp « Neutre / incertain » est enregistrée « Notre équipe ». Les événements plus anciens
restent stockés « neutral » : sans relecture commune, ils étaient crédités sur la fiche joueuse
mais écartés des statistiques d'équipe et de la ligne de la joueuse → chiffres contradictoires.
Cette fonction applique la même règle à la LECTURE, sans migrer les données.
Le camp « against » enregistré n'est jamais réécrit (choix explicite de l'utilisateur).
"""
from __future__ import annotations


def event_perspective(event) -> str:
    meta = getattr(event, "context_meta", None)
    raw = getattr(meta, "perspective", None) if meta is not None else None
    perspective = (str(raw or "for").strip().lower() or "for")
    if perspective not in {"for", "against"} and getattr(event, "player_id", None):
        return "for"
    return perspective
