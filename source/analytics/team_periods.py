"""P0-922 / P1-923 : tableaux de totaux PAR ÉQUIPE ET PAR QUART dans un seul fichier -> tableau du match (somme P1–P4) + score par quart.

Avant : « Granville » et « Cherbourg » au-dessus de Q1…Q4 = le 1er QUART pris pour le match entier, sans un mot ; une ligne par équipe et par
quart = buts additionnés mais tirs, exclusions… du DERNIER quart seulement ; les autres mises en page étaient refusées.
Lecture pure : None dès qu'un doute existe (période absente, case de buts vide, score peut-être cumulé), l'import garde alors son comportement."""
import csv
import io
import re

_PERIOD_HEADS = {'periode', 'periodes', 'period', 'quart', 'quarts', 'quarter', 'quart_temps', 'quarts_temps', 'periodo', 'tempo', 'cuarto'}
_NEUTRAL_HEADS = _PERIOD_HEADS | {'', 'equipe', 'equipes', 'team', 'teams', 'club', 'statistique', 'statistiques', 'indicateur', 'indicateurs', 'stat', 'stats'}
_TOTAL = re.compile(r'(?:total|totaux|match|final|score final|total match|match entier|match complet)\s*:?', re.I)
_SHOOTOUT = re.compile(r"tab|t a b|tirs? au buts?|tirs au but|seance de tirs au but|penaltys?|penalties|shoot ?-?out|shootout|so")
_OTHER_STAT = re.compile(r'\b(?:tirs?|arrets?|exclusions?|fautes?|passes?|pertes?|penalt\w*|interceptions?|occasions?|duels?|engagements?)\b')


_HALF = re.compile(r"\b(?:(1(?:re|[èe]re|er|e|st)?|premi[èe]re|first)|(?:2(?:e|[èe]me|nde?|de)?|seconde|deuxi[èe]me|second))\s*(?:mi[- ]?temps|half|mt)\b"
                   r"|\b(?:mi[- ]?temps|half|mt)\s*(?:(1)|2)\b", re.I)
_HALF_HEAD = re.compile(r"(?:mi[- ]?temps|half|halves|mt)", re.I)


def _halves_as_quarters(table):
    """P2-937 : « 1re mi-temps », « MT2 », en-tête « Mi-temps » écrits comme des quarts 1 et 2 ; None si aucune mi-temps n'est nommée."""
    seen = False
    out = []
    for row in table:
        cells = []
        for c in row:
            new = 'Quart' if _HALF_HEAD.fullmatch(c) else _HALF.sub(lambda m: 'Q1' if m.group(1) or m.group(2) else 'Q2', c)
            seen = seen or new != c
            cells.append(new)
        out.append(cells)
    return out if seen else None


def _add_up(read, need):
    """Somme des quarts (``team_sheet.sum_periods``) ; deux mi-temps : même somme, score par quart inconnu donc absent."""
    from analytics import team_sheet
    if len(need) == 4:
        return team_sheet.sum_periods(read)[0]
    if sorted(p for _, p, _s in read) != [1, 2]:
        return None
    empty = {T: {s: 0 for _, _p, sheet in read for s in sheet[T]} for T in 'AB'}
    out, _why = team_sheet.sum_periods(read + [('P3', 3, empty), ('P4', 4, empty)])
    if out is None:
        return None
    out.pop('periodes', None)

    def halves(line):
        return re.sub(r'\bP([12])\b', lambda m: '1re mi-temps' if m.group(1) == '1' else '2e mi-temps', line)
    # P2-1203 : score de chaque mi-temps gardé (avant : perdu, « Dynamique par période » disait « Aucune action codée »).
    out['mi_temps'] = {p: {T: sheet[T]['buts'] for T in 'AB'} for _, p, sheet in sorted(read, key=lambda x: x[1])}
    # P3-2412 (lacune 680) : « Non lu : totaux du match = somme des deux mi-temps » mêlait une note de méthode à ce qui n'est pas lu.
    out['non_lus'] = ['score par quart (tableau par mi-temps ; totaux du match = somme des deux mi-temps)'] + [halves(x) for x in out['non_lus']]
    out['verifier'] = [halves(x) for x in out['verifier']]
    return out


def _period(cell, bare=False):
    """1…6, 'total' ou None ; un nombre nu (« 1 ») seulement si ``bare`` (colonne ou ligne qui dit « Quart »)."""
    from analytics.app_bridge import _period_number_label
    cell = (cell or '').strip().strip(' :')
    if _TOTAL.fullmatch(cell):
        return 'total'
    found = cell if bare and cell.isdecimal() else None if cell.isdecimal() else _period_number_label(cell)
    return int(found) if found and 1 <= int(found) <= 6 else None


def _pair(cell, aliases):
    """« Granville Q1 », « Q1 - Granville », « A Total » -> (équipe, période)."""
    from analytics.team_layout import side
    words = [w for w in re.split(r'[\s_/()|:]+|(?<!\w)[-–—]+(?!\w)', (cell or '').strip()) if w]
    for k in range(1, len(words)):
        one, two = ' '.join(words[:k]), ' '.join(words[k:])
        for team, when in ((one, two), (two, one)):
            if side(team, aliases) and _period(when):
                return side(team, aliases), _period(when)
    return None


def _is_goals(label):
    from analytics.app_bridge import _TEAM_SHEET_GOALS, _canon_header
    from analytics.box_score import _column
    return bool(label) and (_column(label) == 'buts' or _canon_header(label) in _TEAM_SHEET_GOALS - {'total', 'final'})


def _filled(row):
    out, last = [], ''
    for c in row:
        last = c or last
        out.append(last)
    return out


def _columns(table, aliases, least=8):
    """(indice de la 1re ligne de chiffres, {colonne: (équipe, période)}) : en-têtes « Granville Q1 », ou équipes et quarts sur deux lignes."""
    from analytics.app_bridge import _canon_header
    from analytics.team_layout import side
    for i, row in enumerate(table[:10]):
        pairs = {j: _pair(c, aliases) for j, c in enumerate(row) if j and c}
        found = {j: p for j, p in pairs.items() if p}
        if len(found) >= least:
            return i + 1, found
        if i + 1 >= len(table) or _canon_header(row[0]) not in _NEUTRAL_HEADS or _canon_header(table[i + 1][0]) not in _NEUTRAL_HEADS:
            continue
        for teams, periods in ((row, table[i + 1]), (table[i + 1], row)):
            sides = _filled(teams[1:]) if teams is row else teams[1:]
            quarts = _filled(periods[1:]) if periods is row else periods[1:]
            found = {j: (side(t, aliases), _period(q, bare=True)) for j, (t, q) in enumerate(zip(sides, quarts), start=1) if t and q}
            if len(found) >= least and all(t and q for t, q in found.values()):
                return i + 2, found
    return None, {}


def _from_columns(table, aliases, need=(1, 2, 3, 4)):
    start, cols = _columns(table, aliases, 2 * len(need))
    if start is None or len(set(cols.values())) != len(cols):
        return None
    stats, notes = {}, []
    for row in table[start:]:
        label = row[0]
        if not label or not any(row[j] for j in cols):
            continue
        cells = {key: row[j] for j, key in cols.items()}
        for name, values in _split(label, cells):
            if name is None:
                notes.append(f"« {label[:30]} » non lu")
            elif name in stats:
                notes.append(f"« {label[:30]} » : deux fois le même indicateur, seul le premier est lu" if stats[name] == values else
                             f"« {label[:30]} » : deux lignes différentes, non lu")
                if stats[name] != values:
                    stats[name] = {}
            else:
                stats[name] = values
    return _sheet(stats, notes, need)


def _split(label, cells):
    """[(indicateur, {(équipe, période): texte})] ; « Tirs (buts/total) ; 2/6 » donne deux indicateurs."""
    from analytics.box_score import GOALS_SHOTS, _column
    from analytics.team_layout import _FRACTION, _PENALTY
    from analytics.box_score import _norm
    from analytics.team_sheet import TEAM_STATS
    stat = 'buts' if _is_goals(label) else _column(label)
    names = ('buts', 'tirs') if stat == GOALS_SHOTS else ('buts_pen', 'tirs_pen') if _norm(label) in _PENALTY else None
    if names:
        found = {k: _FRACTION.fullmatch(v) for k, v in cells.items()}
        if all(found.values()) and all(int(m.group(1)) <= int(m.group(2)) for m in found.values()):
            return [(name, {k: m.group(g) for k, m in found.items()}) for g, name in enumerate(names, start=1)]
        return [(None, {})]
    return [(stat if stat == 'buts' or stat in TEAM_STATS else None, cells)]


def _sheet(stats, notes, need=(1, 2, 3, 4)):
    """{indicateur: {(équipe, période): texte}} -> tableau du match, ou None (buts absents, période absente)."""
    from analytics import box_score
    goals = stats.get('buts')
    if not goals or not all(re.fullmatch(r'\d{1,2}', goals.get((T, p), '')) for T in 'AB' for p in need):
        return None
    periods = [p for p in range(1, 7) if all(re.fullmatch(r'\d{1,2}', goals.get((T, p), '')) for T in 'AB')]
    sheets = [(f'P{p}', p, {T: {s: int(v[T, p]) for s, v in stats.items() if re.fullmatch(r'\d{1,3}', v.get((T, p), ''))} for T in 'AB'})
              for p in periods]
    out = _add_up(sheets, need)
    if out is None:
        return None
    for stat, values in stats.items():
        for T in 'AB':
            total = values.get((T, 'total'), '')
            if total.isdecimal() and stat in out[T] and int(total) != out[T][stat]:
                out['verifier'].append(f"équipe {T} : {box_score.LABELS.get(stat, stat)} : total écrit {total}, somme des quarts {out[T][stat]} (somme gardée)")
    out['non_lus'] = notes + out['non_lus']
    return out


def _score_by_quarter(table, aliases, need=(1, 2, 3, 4)):
    """« Quart ; Granville ; Cherbourg » puis une ligne par quart. Score CUMULÉ (1-0, 3-2, 6-4…) ou par quart : décidé par la ligne de total,
    ou par un score qui baisse ; sinon indécidable, donc non lu."""
    from analytics.app_bridge import _canon_header, _norm_name
    from analytics.team_layout import side
    for i, row in enumerate(table[:10]):
        cols = {side(c, aliases): j for j, c in enumerate(row) if j and c}
        if len([c for c in row if c]) - bool(row[0]) != 2 or set(cols) != {'A', 'B'} or _canon_header(row[0]) not in _NEUTRAL_HEADS:
            continue
        titles = _norm_name(' '.join(c for r in table[:i] for c in r if c))
        if _OTHER_STAT.search(titles):
            return None
        bare = _canon_header(row[0]) in _PERIOD_HEADS
        cells, shootout = {}, None
        for r in table[i + 1:]:
            if _SHOOTOUT.fullmatch(_norm_name(r[0])) and all(re.fullmatch(r'\d{1,2}', r[j]) for j in cols.values()):
                shootout = {T: int(r[j]) for T, j in cols.items()}
                continue
            p = _period(r[0], bare)
            if not p or p in cells:
                return None
            cells[p] = {T: r[j] for T, j in cols.items()}
        if not all(re.fullmatch(r'\d{1,2}', v) for c in cells.values() for v in c.values()) or not set(need) <= set(cells):
            return None
        order = sorted(p for p in cells if p != 'total')
        lines = [{T: int(cells[p][T]) for T in 'AB'} for p in order]
        total = {T: int(v) for T, v in cells['total'].items()} if 'total' in cells else None
        summed = {T: sum(x[T] for x in lines) for T in 'AB'}
        if shootout and total and total == {T: summed[T] + shootout[T] for T in 'AB'}:
            total = None  # total écrit tirs au but compris
        falls = any(b[T] < a[T] for a, b in zip(lines, lines[1:]) for T in 'AB')
        note = [f"tirs au but ({shootout['A']} – {shootout['B']}) : jamais comptés dans le score du match"] if shootout else []
        cumulated = False
        if not falls and total != summed:
            if not (total == lines[-1] or 'cumul' in titles):
                return None
            lines = [lines[0]] + [{T: b[T] - a[T] for T in 'AB'} for a, b in zip(lines, lines[1:])]
            note.append('score par quart écrit en cumulé (1-0, 3-2…) : ramené à chaque quart')
            cumulated = True
        stats = {'buts': {(T, p): str(x[T]) for p, x in zip(order, lines) for T in 'AB'}}
        if total and not cumulated:
            stats['buts'].update({(T, 'total'): str(total[T]) for T in 'AB'})
        return _sheet(stats, note, need)
    return None


def _blocks(table, aliases, need=(1, 2, 3, 4)):
    """Un petit tableau par quart, l'un sous l'autre, sous « Quart 1 », « Quart 2 »… (ou « Quart 1 ; Granville ; Cherbourg »)."""
    from analytics import team_sheet
    from analytics.team_layout import side
    blocks, current = {}, None
    for row in table:
        cells = [c for c in row if c]
        p = _period(cells[0]) if cells else None
        header = len(cells) == 3 and {side(c, aliases) for c in cells[1:]} == {'A', 'B'}
        if p and (len(cells) == 1 or header):
            if p in blocks:
                return None
            current = blocks[p] = [['Statistique'] + row[1:]] if header else []
        elif current is not None:
            current.append(row)
    if not set(need) <= set(blocks):
        return None
    read = []
    for p, rows in blocks.items():
        sheet = team_sheet.read_team_sheet(_text(rows), aliases) if p != 'total' else None
        if p != 'total' and (sheet is None or sheet.get('periodes')):
            return None
        if sheet:
            read.append((f'P{p}', p, sheet))
    return _add_up(read, need)


def _text(rows):
    out = io.StringIO()
    csv.writer(out, delimiter=';', lineterminator='\n').writerows(rows)
    return out.getvalue()


def read(text, aliases=None):
    """Tableau d'équipes du match (même forme que ``team_sheet.read_team_sheet``), ou None si ce n'est pas un tableau par quart sûr."""
    from analytics.app_bridge import _PERIOD_SHEET_OTHER, _canon_header, sniff_delimiter
    source = re.sub(r'\r\n?', '\n', str(text or '').lstrip('\ufeff'))
    first = next((ln for ln in source.split('\n')[:12] if ln.count(sniff_delimiter(ln)) >= 1), '')
    if not first or len(source) > 60_000:
        return None
    try:
        table = [[c.strip() for c in row] for row in csv.reader(io.StringIO(source), delimiter=sniff_delimiter(first))]
    except csv.Error:
        return None
    table = [r for r in table if any(r)]
    width = max((len(r) for r in table), default=0)
    if not 5 <= len(table) + width or len(table) > 80 or width > 60:
        return None
    table = [r + [''] * (width - len(r)) for r in table]
    if any({_canon_header(c) for c in r if c} & _PERIOD_SHEET_OTHER for r in table[:10]):
        return None  # joueuses ou actions : lu ailleurs
    for rows, need in ((table, (1, 2, 3, 4)), (_halves_as_quarters(table), (1, 2))):
        turned = [list(c) for c in zip(*rows)] if rows else []
        for reader, source in ((_from_columns, rows), (_from_columns, turned), (_score_by_quarter, rows), (_blocks, rows)):
            found = reader(source, aliases, need) if source else None
            if found:
                return found
    return None
