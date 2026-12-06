"""Neutralisation des formules dans les CSV téléchargés (injection de formules Excel / LibreOffice / Sheets).

Un nom de joueuse, d'équipe ou une note venant d'un fichier importé (ou d'un texte produit par l'IA) qui commence par
``=``, ``+``, ``-``, ``@``, une tabulation ou un retour chariot serait exécuté comme une formule à l'ouverture du CSV
(``=HYPERLINK(...)`` qui exfiltre des données, ``=cmd|...`` sur d'anciens Excel). Ces cellules reçoivent une
apostrophe en tête (recommandation OWASP) ; les nombres (« -3 », « +1.5 ») restent intacts pour rester calculables.
"""

_TRIGGERS = ('=', '+', '-', '@', '\t', '\r')


def _is_number(text):
    try:
        float(text.replace(',', '.'))
    except ValueError:
        return False
    return True


def safe_cell(value):
    """Valeur prête pour une cellule CSV : texte « formule » préfixé d'une apostrophe, le reste inchangé."""
    if not isinstance(value, str) or not value or not value.startswith(_TRIGGERS):
        return value
    if _is_number(value.strip()):
        return value
    return "'" + value


def safe_row(values):
    """Liste de cellules neutralisées (ligne pour ``csv.writer``)."""
    return [safe_cell(v) for v in values]


def safe_dict(row):
    """Dictionnaire de cellules neutralisées (ligne pour ``csv.DictWriter``)."""
    return {k: safe_cell(v) for k, v in row.items()}
