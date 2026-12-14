"""Rapprochement de noms de clubs (P2-259) : matchs analysés ↔ adversaires du calendrier / fiches de repérage."""
from analytics.translit import fold_ascii


def same_club(a, b):
    """P2-259 : même club ? Noms comparés sans casse, accents ni ponctuation ; l'un contenu dans l'autre seulement à
    partir de 4 lettres (« Lille » ↔ « LUC Lille Métropole »), jamais sur un nom vide."""
    def norm(x):
        x = fold_ascii(x)  # P2-430 : cyrillique / grec translittérés, « ł » « đ » « ø » gardés (plus effacés)
        return " ".join("".join(c if c.isalnum() else " " for c in x).split())
    na, nb_ = norm(a), norm(b)
    if not na or not nb_:
        return False
    if na == nb_:
        return True
    short, long_ = sorted((na, nb_), key=len)
    return len(short) >= 4 and f" {short} " in f" {long_} "
