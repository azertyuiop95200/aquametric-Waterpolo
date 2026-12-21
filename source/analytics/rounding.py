"""Arrondi des pourcentages affichés (P3-35).

Python arrondit au pair (``round(12.5) == 12`` mais ``round(37.5) == 38``) : sur les petits dénominateurs courants
(8 tirs, 16 observations…), 1/8 s'écrirait 12 % et 3/8 38 %. Toutes les pages arrondissent donc moitié vers le haut,
comme le rapport statistique (P2-192) et les feuilles de stats habituelles.
"""
import math
from decimal import ROUND_HALF_UP, Decimal


def half_up(v):
    """Entier le plus proche, moitié vers le haut (12,5 -> 13 ; 37,5 -> 38). ``None`` reste ``None``."""
    if v is None:
        return None
    return int(math.floor(float(v) + 0.5 + 1e-9))


def fixed(v, nd=1):
    """``v`` écrit avec ``nd`` décimales, moitié loin de zéro (P1-965) : 6 buts pour 48 possessions = 0,125 s'écrit
    « 0.13 » ; le format Python (binaire, au pair) donnait « 0.12 », et 0,15 -> « 0.1 » mais 0,25 -> « 0.2 »."""
    return str(Decimal(repr(round(float(v), 9))).quantize(Decimal(1).scaleb(-nd), rounding=ROUND_HALF_UP))
