"""P0-956 : BUT ou TIR suivi de mots qui le décrivent (« But 6m », « But poste 2 », « But pivot », « But lucarne », « Tir 6m arrêté »).

Avant : « type inconnu » et le BUT disparaissait du score (ligne listée, mais score faux). Tous les mots doivent être connus : un seul mot inconnu (« But Ana »,
« But 2 », « But EN ») et rien n'est lu. Ce que le rapport sait compter va dans la situation ou la zone ; le reste est gardé tel quel dans la note."""
import re

_LINKS = {'de', 'du', 'des', 'd', 'en', 'a', 'au', 'aux', 'la', 'le', 'les', 'l', 'dans', 'sur', 'par', 'son', 'sa', 'une', 'un', 'cote', 'tir', 'shoot'}
_ISSUES = [(re.compile(p), i) for p, i in (
    (r'arretee?(?:_(?:par_)?(?:la_|le_)?(?:gb|gk|gardienne?|goal))?|arret(?:_(?:gb|gk|gardienne?))?', 'arret'),
    (r'hors_cadre|non_cadree?|a_cote|au_dessus|par_dessus|dehors', 'hors_cadre'),
    (r'(?:sur_)?(?:le_|la_)?(?:poteau|barre|montant|transversale)', 'poteau'), (r'contree?|bloquee?', 'contre'))]
_SITUATIONS = [(re.compile(p), s) for p, s in (
    (r'contre_attaque|ca', 'contre_attaque'), (r'superiorite(?:_numerique)?|sup(?:_num)?|zone_\+|\+|\+_?1|h_?\+|power_play|6_?[cxv]_?5', 'superiorite'),
    (r'inferiorite(?:_numerique)?|inf(?:_num)?|zone_-|-_?1|h_?-|5_?[cxv]_?6', 'inferiorite'), (r'egalite(?:_numerique)?|6_?[cxv]_?6', 'jeu_place'),
    (r'coup_franc|direct', 'coup_franc'))]
_ZONES = [(re.compile(p), z) for p, z in (
    (r'ailes?|ailiere?', 'aile'), (r'pointe|pivot|avant_centre', 'pointe'), (r'loin|ext|exterieure?|longue_distance', 'extérieur'))]
_NOTES = re.compile(r'(?:poste|p)_?[1-6]|(?:1[0-5]|[1-46-9])_?(?:m|metres?)|1_?[cxv]_?1|[1-4]_?[cxv]_?[0-4]|(?:un_)?contre_un|duel|(?:demi|mi)_distance|zone|rapide|seconde_balle|apres_'
                    r'(?:une_)?(?:faute|feinte|passe|rebond|corner)|contre|feinte|haut|bas|gauche|droite|milieu|axe|lucarne|petit_filet|ras_de_l_eau|ras_du_poteau|croisee?|'
                    r'premier_poteau|second_poteau|deuxieme_poteau|entre_les_(?:bras|jambes)|puissante?|pique|piquee|lob|lobe|revers|retournee?|retournement|rebond(?:_eau)?|'
                    r'devie|deviee|vissee?|bras_roule|pousse|poussee|reprise|volee|claquette|tip|rush|deuxieme_vague|2e_vague')


def _longest(tokens, i, patterns):
    """(nombre de mots, valeur) du plus long groupe reconnu à partir du mot ``i``."""
    for n in range(min(5, len(tokens) - i), 0, -1):
        text = '_'.join(tokens[i:i + n])
        for pattern, value in patterns:
            if pattern.fullmatch(text):
                return n, value
    return 0, None


def describe(key, has_issue=False):
    """« but_poste_2 », « tir_6m_arrete » -> {'issue', 'situation', 'zone', 'note'} ; None dès qu'un mot est inconnu, que deux situations, deux zones ou
    deux issues sont écrites, ou qu'un tir n'a pas d'issue (``has_issue`` : elle est dans sa colonne)."""
    m = re.fullmatch(r'(but|tir)_(.+)', str(key or ''))
    if not m:
        return None
    tokens = [t for t in re.split(r"[_\s'’,;:()/]+", m.group(2)) if t]
    goal, out, notes, i = m.group(1) == 'but', {'issue': 'but' if m.group(1) == 'but' else '', 'situation': '', 'zone': '', 'note': ''}, [], 0
    said = False
    while i < len(tokens):
        best = max(((*_longest(tokens, i, pats), field) for field, pats in (
            ('situation', _SITUATIONS), ('zone', _ZONES), ('note', [(_NOTES, '')]), *(() if goal else (('issue', _ISSUES),)))), key=lambda b: b[0])
        size, value, field = best
        if not size:
            if tokens[i] not in _LINKS:
                return None
            i += 1
            continue
        said = True
        if field == 'note':
            notes.append(' '.join(tokens[i:i + size]))
        elif out[field] and out[field] != value:
            return None
        else:
            out[field] = value
            if field == 'zone' and i + size < len(tokens) and tokens[i + size] in ('droite', 'gauche'):
                size += 1
                notes.append(' '.join(tokens[i:i + size]))
        i += size
    if not said or not out['issue'] and not has_issue:
        return None
    out['note'] = ', '.join(notes)
    return out
