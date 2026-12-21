"""Tableaux de totaux PAR ÉQUIPE tenus à la main, ramenés à « Statistique ; équipe ; équipe » ou « Équipe ; Buts ; … ».

Texte rendu tel quel si la mise en page n'est pas reconnue (P1-917). Avant : titre au-dessus du tableau, « Nous ; Adversaire », colonne des
indicateurs au milieu ou sans en-tête, « Tirs (buts/total) ; 9/25 » = fichier refusé."""
import csv
import io
import re

_FRACTION = re.compile(r'(\d{1,3})\s*/\s*(\d{1,3})(?:\s*\(?\s*\d{1,3}(?:[.,]\d+)?\s*%\s*\)?)?')
_PENALTY = {'penalty', 'penaltys', 'penalties', 'pen', 'jets_de_5m', '5m', 'penaltis', 'rigori'}


def side(cell, aliases):
    """'A' / 'B' / None : lettre, nom d'une des deux équipes, « Nous / Adversaire », « Équipe A »."""
    from analytics.app_bridge import short_team_name
    from analytics.box_score import _label_team
    cell = (cell or '').strip()
    found = _label_team(cell, aliases) or short_team_name(cell, aliases or {})
    return found if found in ('A', 'B') else None


def normalize(text, aliases=None):
    from analytics.app_bridge import _PERIOD_SHEET_OTHER, _TEAM_SHEET_GOALS, _TEAM_SHEET_TEAM, _canon_header, period_from_name, sniff_delimiter
    from analytics.box_score import GOALS_SHOTS, _column, _norm
    source = re.sub(r'\r\n?', '\n', str(text or '').lstrip('\ufeff'))
    first = next((ln for ln in source.split('\n')[:12] if ln.count(sniff_delimiter(ln)) >= 1), '')
    if not first or len(source) > 200_000:
        return text
    delimiter = sniff_delimiter(first)
    try:
        table = [[c.strip() for c in row] for row in csv.reader(io.StringIO(source), delimiter=delimiter)]
    except csv.Error:
        return text
    table = [r for r in table if any(r)]

    def goals(cell):
        return bool(cell) and (_column(cell) in ('buts', GOALS_SHOTS) or _canon_header(cell) in _TEAM_SHEET_GOALS and _norm(cell) != 'total')

    out = None
    for i, row in enumerate(table[:10]):
        cells = [c for c in row if c]
        if not 2 <= len(cells) <= 3:
            continue
        sides = [(j, side(c, aliases)) for j, c in enumerate(row) if c and side(c, aliases)]
        if len(sides) != 2 or sides[0][1] == sides[1][1]:
            continue
        (left, a), (right, b) = sides
        body = table[i + 1:]
        if any(period_from_name(c) for r in table[max(0, i - 1):i + 2] for c in r[1:]):
            return text  # P0-922 : quarts au-dessus ou au-dessous des équipes, lus par ``team_periods`` ou pas du tout
        labels = [j for j in range(max(len(r) for r in table)) if j not in (left, right)
                  and any(j < len(r) and re.search(r'[^\W\d_]{2}', r[j]) for r in body)]
        if len(labels) != 1:
            return text
        col = labels[0]
        name = row[col] if col < len(row) else ''
        if name and (_canon_header(name) in _PERIOD_SHEET_OTHER | {'periode', 'quart'} or _column(name) in ('joueur', 'nom')):
            return text
        rows = [[r[j] if j < len(r) else '' for j in (col, left, right)] for r in body]
        if not any(goals(r[0]) for r in rows):
            return text
        out = [['Statistique', a, b]] + _fractions(rows, GOALS_SHOTS, _column, _norm)
        break
    if out is None:
        for i, row in enumerate(table[:10]):
            if len([c for c in row if c]) < 2 or not any(goals(c) for c in row):
                continue
            keys = [_canon_header(c) if c else '' for c in row]
            if set(keys) & _PERIOD_SHEET_OTHER:
                return text
            named = any(k in _TEAM_SHEET_TEAM for k in keys)
            if not named and (row[0] or {side(r[0], aliases) for r in table[i + 1:] if r[0]} != {'A', 'B'}):
                return text
            if named and not i:
                return text
            out = [row if named else ['Équipe'] + row[1:]] + table[i + 1:]
            break
    if out is None:
        return text
    buf = io.StringIO()
    csv.writer(buf, delimiter=delimiter, lineterminator='\n').writerows(out)
    return buf.getvalue()


def _fractions(rows, combined, column, norm):
    """« Tirs (buts/total) ; 9/25 ; 7/22 » -> buts et tirs ; « Penaltys ; 1/1 ; 0/1 » -> marqués et tirés. Un indicateur déjà donné
    par une autre ligne n'est pas répété. « Zone + ; 4/8 » : tirs ou occasions ? laissé tel quel (dit non lu)."""
    given = {column(r[0]) for r in rows if r[0]}
    out = []
    for label, one, two in rows:
        cells = [_FRACTION.fullmatch(one), _FRACTION.fullmatch(two)]
        names = (('Buts', 'buts'), ('Tirs', 'tirs')) if column(label) == combined or column(label) == 'tirs' and all(cells) and 'buts' in given else \
            (('Buts penalty', 'buts_pen'), ('Tirs penalty', 'tirs_pen')) if norm(label) in _PENALTY else ()
        if names and all(cells) and all(int(m.group(1)) <= int(m.group(2)) for m in cells):
            if column(label) == 'tirs':
                scored = next(r for r in rows if column(r[0]) == 'buts')
                if [m.group(1) for m in cells] != [scored[1], scored[2]]:
                    out.append([label, one, two])
                    continue
                given.discard('tirs')
            out.extend([name, cells[0].group(k), cells[1].group(k)] for k, (name, stat) in enumerate(names, start=1) if stat not in given)
        else:
            out.append([label, one, two])
    return out
