"""Arrondi des pourcentages affichés (P3-35).

Python arrondit au pair (``round(12.5) == 12`` mais ``round(37.5) == 38``) : sur les petits dénominateurs courants
(8 tirs, 16 observations…), 1/8 s'écrirait 12 % et 3/8 38 %. Toutes les pages arrondissent donc moitié vers le haut,
comme le rapport statistique (P2-192) et les feuilles de stats habituelles.
"""
import math


def half_up(v):
    """Entier le plus proche, moitié vers le haut (12,5 -> 13 ; 37,5 -> 38). ``None`` reste ``None``."""
    if v is None:
        return None
    return int(math.floor(float(v) + 0.5 + 1e-9))
