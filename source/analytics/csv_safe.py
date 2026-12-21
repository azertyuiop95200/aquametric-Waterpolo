"""Neutralisation des formules dans les CSV téléchargés (injection de formules Excel / LibreOffice / Sheets).

Un nom de joueuse, d'équipe ou une note venant d'un fichier importé (ou d'un texte produit par l'IA) qui commence par
``=``, ``+``, ``-``, ``@``, une tabulation ou un retour chariot serait exécuté comme une formule à l'ouverture du CSV
(``=HYPERLINK(...)`` qui exfiltre des données, ``=cmd|...`` sur d'anciens Excel). Ces cellules reçoivent une
apostrophe en tête (recommandation OWASP) ; les nombres (« -3 », « +1.5 ») restent intacts pour rester calculables.
"""

import json
import re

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


def safe_csv_text(text, delimiter=','):
    """CSV complet réécrit avec ses cellules neutralisées (fichier brut produit par un calcul puis téléchargé tel quel :
    noms d'équipes saisis par l'utilisatrice). BOM et séparateur conservés ; nombres inchangés."""
    import csv
    import io
    bom = text.startswith('\ufeff')
    out = io.StringIO()
    writer = csv.writer(out, delimiter=delimiter, lineterminator='\r\n' if '\r\n' in text else '\n')
    for row in csv.reader(io.StringIO(text[1:] if bom else text), delimiter=delimiter):
        writer.writerow(safe_row(row))
    return ('\ufeff' if bom else '') + out.getvalue()


def unsafe_cell(value):
    """Inverse de ``safe_cell`` à la RELECTURE d'un CSV exporté puis réimporté (P1-617) : « '=1+2 » redevient « =1+2 »
    (aller-retour sans apostrophe ajoutée). Seule une apostrophe suivie d'un déclencheur de formule est retirée."""
    if isinstance(value, str) and len(value) > 1 and value[0] == "'" and value[1] in _TRIGGERS:
        return value[1:]
    return value


_HALF_CHAR = re.compile('[\ud800-\udfff]')


def _whole_chars(value):
    if isinstance(value, str):
        # Deux moitiés qui se suivent redeviennent un caractère ; une moitié seule devient « \ufffd ».
        return value.encode('utf-16', 'surrogatepass').decode('utf-16', 'replace') if _HALF_CHAR.search(value) else value
    if isinstance(value, list):
        return [_whole_chars(v) for v in value]
    if isinstance(value, dict):
        return {_whole_chars(k): _whole_chars(v) for k, v in value.items()}
    return value


def load_json(raw):
    """P1-823 : ``json.loads`` pour un JSON reçu d'une page ou d'un fichier. Une note coupée au milieu d'un emoji (moitié
    « \\ud83e » seule, écrite telle quelle par JavaScript) ne pouvait pas être enregistrée (UnicodeEncodeError, erreur 500,
    codage non sauvegardé) ; JSON imbriqué à l'infini = ValueError comme tout JSON illisible."""
    try:
        return _whole_chars(json.loads(raw))
    except RecursionError:
        raise ValueError('JSON trop imbriqué') from None


# P1-821 : « donnée absente » écrite par les outils qui exportent un tableau : Python / pandas (« nan », « NaN », « <NA> »,
# « NaT »), R (« NA ») et recherches Excel sans résultat (« #N/A », « #N/D » en français, « #DIV/0! » d'un pourcentage).
# Écriture exacte (« Na », « Nan » restent des noms) ; les erreurs de formule « #REF! », « #VALEUR! » ne sont pas effacées.
MISSING_CELLS = frozenset({'nan', 'NaN', 'NAN', '<NA>', '<na>', 'NaT', 'NA', '#N/A', '#n/a', '#N/D', '#n/d', '#DIV/0!'})


def is_missing_cell(value):
    return isinstance(value, str) and value.strip() in MISSING_CELLS


def excel_fr_csv_text(text, delimiter=';', out_delimiter=None):
    """P3-619 : variante « Excel français » d'un CSV brut à « ; » (point décimal) : formules neutralisées comme
    ``safe_csv_text`` ET nombres décimaux écrits avec une virgule (Excel FR lit « 6.4 » comme une date ou du texte).
    Seules les cellules entièrement numériques changent ; le fichier brut (relu par le calcul) n'est pas modifié.
    ``out_delimiter`` (P3-624) : séparateur écrit (« ; » pour un CSV source à « , » : Excel français range sinon toute
    la ligne dans la colonne A)."""
    import csv
    import io
    import re
    decimal = re.compile(r'^[+-]?\d+\.\d+(?:[eE][+-]?\d+)?$')
    bom = text.startswith('\ufeff')
    out = io.StringIO()
    writer = csv.writer(out, delimiter=out_delimiter or delimiter, lineterminator='\r\n' if '\r\n' in text else '\n')
    for row in csv.reader(io.StringIO(text[1:] if bom else text), delimiter=delimiter):
        writer.writerow(safe_row([c.replace('.', ',') if decimal.match(c.strip()) else c for c in row]))
    return '\ufeff' + out.getvalue()
