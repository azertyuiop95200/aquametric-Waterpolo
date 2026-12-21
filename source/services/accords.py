"""Accords en nombre des messages affichés (P3-24) : remplace les « partie(s) importée(s) ».

Règle française : 0 et 1 au singulier, à partir de 2 au pluriel.
"""


def pl(n, sing: str, plur: str) -> str:
    """Forme accordée au nombre ``n`` (``sing`` si |n| < 2, sinon ``plur``)."""
    try:
        return sing if abs(float(n)) < 2 else plur
    except (TypeError, ValueError):
        return plur


def nb(n, sing: str, plur: str) -> str:
    """« 1 partie », « 3 parties » : le nombre suivi de sa forme accordée."""
    return f"{n} {pl(n, sing, plur)}"
