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


def _exact(a, b):
    def norm(x):
        x = fold_ascii(x)
        return " ".join("".join(c if c.isalnum() else " " for c in x).split())
    return bool(norm(a)) and norm(a) == norm(b)


def team_side(name_a, name_b, team_name, opponent=None):
    """P1-461 : côté (« A » / « B ») de l'équipe dans un codage, ou None si on ne peut pas le dire.

    L'équipe est reconnue d'un seul côté (``same_club``) ; sinon l'adversaire du match reconnu d'un seul côté donne
    l'autre côté. Aucun des deux (noms abrégés : « CNM ») ou les deux : None — jamais « A » supposé (avant, le cumul
    de la fiche équipe et la fiche joueuse prenaient alors le côté A, parfois les chiffres de l'ADVERSAIRE, alors que le
    bilan V / N / D du même écran ne comptait pas ce match)."""
    ta, tb = same_club(name_a, team_name), same_club(name_b, team_name)
    if ta != tb:
        return "A" if ta else "B"
    if ta:  # deux équipes du même club (« CN Marseille » / « CN Marseille 2 ») : seul le nom EXACT tranche
        ea, eb = _exact(name_a, team_name), _exact(name_b, team_name)
        return ("A" if ea else "B") if ea != eb else None
    if not ta and opponent:
        oa, ob = same_club(name_a, opponent), same_club(name_b, opponent)
        if oa != ob:
            return "B" if oa else "A"
    return None
