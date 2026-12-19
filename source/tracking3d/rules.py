"""R63 : règles officielles du water-polo utilisées par l'analyse (World Aquatics, en vigueur depuis le
25 juin 2025 ; FFN, toutes compétitions depuis la saison 2025-2026).

Sources :
- World Aquatics Competition Regulations, Part Six — Water Polo Rules (25.06.2025), résumé des changements
  (WP8.12 : 28 s / 18 s ; corner -> 18 s ; exclusion -> 18 s).
- FFN, Direction technique nationale, note du 20 mai 2025 (28 s, 18 s, exclusion 18 s) ;
  FFN, Réglementation en compétition (version FRA, 25.09.2025), art. 4.1.1.
"""
PERIODS = 4
PERIOD_S = 480.0                 # 8 min de jeu effectif par période (chrono arrêté à chaque coup de sifflet)
POSSESSION_S = 28.0              # temps maximum de possession
SECOND_POSSESSION_S = 18.0       # rebond récupéré par l'équipe qui a tiré, corner, après exclusion, penalty sans changement
EXCLUSION_S = 18.0               # durée d'une exclusion (supériorité numérique de l'adversaire)
TIMEOUTS_PER_TEAM = 2
TIMEOUT_S = 60.0
SWITCH_ENDS_BEFORE_PERIOD = 3    # les équipes changent de côté avant la 3e période (et seulement là)
VIDEO_PER_PLAY_S = 1.2           # ≈ secondes de vidéo par seconde de jeu effectif (arrêts courts) — mesuré GWP–CNM


def same_ends(period_a: int, period_b: int) -> bool:
    """Deux périodes jouées dans le même sens ? (Q1 = Q2, Q3 = Q4)."""
    return (period_a < SWITCH_ENDS_BEFORE_PERIOD) == (period_b < SWITCH_ENDS_BEFORE_PERIOD)
