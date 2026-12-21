"""Mises en page de JOURNAUX d'actions tenus dans un tableur, ramenées à « une ligne par action, une colonne par information ».

Texte -> texte, mêmes numéros de ligne ; rendu tel quel dès qu'un doute existe (l'import explique alors son refus comme avant).
"""
import csv
import io
import re

_MARKS = {'x', '1', 'oui', 'o', 'v', 'ok', 'yes', 'true', 'vrai', '✓', '✔', '✗', '✘', '●', '•', '☑', '☒'}
_NO_MARKS = {'0', 'non', 'no', 'false', 'faux', 'n'}


def _table(text):
    """(lignes, séparateur) ou (None, '') si une case s'étend sur plusieurs lignes (numéros de ligne perdus)."""
    from analytics.app_bridge import sniff_delimiter
    lines = text.splitlines()
    first = next((ln for ln in lines[:12] if len(ln.split(sniff_delimiter(ln))) >= 3), '')
    if not first:
        return None, ''
    delimiter = sniff_delimiter(first)
    try:
        table = list(csv.reader(io.StringIO('\n'.join(lines)), delimiter=delimiter))
    except csv.Error:
        return None, ''
    return (table, delimiter) if len(table) == len(lines) else (None, '')


def _csv(table, delimiter):
    out = io.StringIO()
    csv.writer(out, delimiter=delimiter, lineterminator='\n').writerows(table)
    return out.getvalue()


def _header(table, time_kind=None):
    """(indice, {colonne: rôle}) de la 1re ligne d'en-tête ayant une colonne de temps ; (None, {}) sinon."""
    from analytics.app_bridge import AMBIGUOUS_TIME_HEADERS, _canon_header, _header_map
    for i, row in enumerate(table[:12]):
        names = [c for c in row if c.strip()]
        if len(names) < 3 or len(set(names)) < len(names):
            continue
        found = _header_map(names, time_kind)
        kinds = {j: found.get(c, '') for j, c in enumerate(row) if c.strip()}
        if {'chrono', '_ecoule', 'video_s'} & set(kinds.values()) or {_canon_header(c) for c in names} & AMBIGUOUS_TIME_HEADERS:
            return i, kinds
    return None, {}


def _seconds(cell):
    m = re.fullmatch(r'(?:0?0:)?(\d{1,2}):(\d{2})(?:[.,]\d+)?', cell.strip())
    if m:
        return int(m.group(1)) * 60 + int(m.group(2))
    return int(cell) if cell.strip().isdecimal() else None


def period_lines(text, time_kind=None):
    """P0-910 : lignes « Quart 1 », « Quart 2 »… entre les actions (une seule case), sans colonne période -> colonne « periode ».
    Avant : fichier entier refusé (« colonnes obligatoires absentes : periode »)."""
    from analytics.app_bridge import _period_number_label
    table, delimiter = _table(text)
    if not table:
        return text
    head, kinds = _header(table, time_kind)
    if head is None or 'periode' in kinds.values() or 'type' not in kinds.values():
        return text

    def label(row):
        cells = [c.strip(' :') for c in row if c.strip()]
        return _period_number_label(cells[0]) if len(cells) == 1 else None
    if not any(label(r) for r in table):
        return text
    names = [c.strip() for c in table[head]]
    width, current, out = max(len(r) for r in table), None, []
    for i, row in enumerate(table):
        found = label(row)
        if found:
            current = found
            out.append([])
        elif [c.strip() for c in row][:len(names)] == names:
            out.append(row + [''] * (width - len(row)) + ['periode'])
        elif i > head and any(c.strip() for c in row):
            if current is None:
                return text  # actions avant la 1re ligne de période : rien n'est deviné
            out.append(row + [''] * (width - len(row)) + [current])
        else:
            out.append(row)
    return _csv(out, delimiter)


def merged_periods(text, time_kind=None):
    """P0-911 : période écrite seulement sur la 1re action de chaque période (cases fusionnées enregistrées en CSV) : reprise sur
    les lignes suivantes. Exigé : chaque période écrite UNE seule fois, dans l'ordre, et le temps qui avance toujours dans le même
    sens à l'intérieur ; sinon (une case oubliée ici ou là) rien n'est repris. Avant : toutes ces actions rejetées."""
    from analytics.app_bridge import _period_label
    table, delimiter = _table(text)
    if not table:
        return text
    head, kinds = _header(table, time_kind)
    col = next((j for j, k in kinds.items() if k == 'periode'), None)
    clock = next((j for k in ('chrono', '_ecoule', 'video_s', '') for j, v in kinds.items() if v == k), None)
    if col is None or clock is None:
        return text
    groups, blanks = [], 0
    for i, row in enumerate(table[head + 1:], start=head + 1):
        if len([c for c in row if c.strip()]) < 2:
            continue
        cell = row[col].strip() if col < len(row) else ''
        if cell:
            groups.append((_period_label(cell), []))
        elif not groups:
            return text
        else:
            blanks += 1
        groups[-1][1].append((i, _seconds(row[clock]) if clock < len(row) else None))
    numbers = [p for p, _ in groups]
    if not blanks or not all(p.isdecimal() for p in numbers) or sorted(set(map(int, numbers))) != list(map(int, numbers)):
        return text
    ways = set()
    for _p, rows in groups:
        times = [t for _, t in rows]
        if None in times:
            return text
        ways |= {(b > a) - (b < a) for a, b in zip(times, times[1:]) if a != b}
    if len(ways) > 1:
        return text
    for number, rows in groups:
        for i, _t in rows:
            table[i][col] = table[i][col].strip() or number
    return _csv(table, delimiter)


def action_columns(text, time_kind=None):
    """P1-912 : grille à une COLONNE PAR ACTION (« But ; Tir arrêté ; Exclusion ; Perte », une croix ou le bonnet dans la case) ->
    colonne « type » (et « bonnet »). Deux croix sur une ligne : les deux mots sont laissés ensemble, la ligne est refusée et listée
    (sauf « Tir » + « But » = but)."""
    from analytics.app_bridge import ISSUE_SYNONYMS, TYPE_SYNONYMS, _known_type_word, _norm_name, _type_with_issue, _vocab
    from analytics.events import TYPES
    table, delimiter = _table(text)
    if not table:
        return text
    head, kinds = _header(table, time_kind)
    if head is None or 'type' in kinds.values():
        return text

    def action(name):
        kind, issue, _sit = _type_with_issue(name, '', '')
        word = _vocab(kind, TYPE_SYNONYMS)
        return word in TYPES and (word != 'tir' or bool(issue) or _norm_name(name) in ('tir', 'tirs', 'shot')) \
            or _known_type_word(_vocab(name, TYPE_SYNONYMS)) or _vocab(name, ISSUE_SYNONYMS) == 'but'
    cols = [j for j, c in enumerate(table[head]) if c.strip() and kinds.get(j) not in (
        'periode', 'chrono', '_ecoule', 'video_s', 'equipe', 'joueur', 'nom', 'note', 'joueur2', 'gardienne') and action(c.strip())]
    if len(cols) < 2:
        return text
    body = [(i, r) for i, r in enumerate(table) if i > head and len([c for c in r if c.strip()]) > 1]
    values = [r[j].strip() for _, r in body for j in cols if j < len(r) and r[j].strip()]
    named = 'joueur' in kinds.values() or 'nom' in kinds.values()
    caps = not named and any(v.lstrip('#').isdecimal() and 1 < int(v.lstrip('#')) <= 15 for v in values)
    if not values or any(v.lower() not in _MARKS | _NO_MARKS and not (caps and v.lstrip('#').isdecimal()) and v not in '-–—' for v in values):
        return text
    names = [c.strip() for c in table[head]]
    width = max(len(r) for r in table)
    for i, row in enumerate(table):
        if i < head or not any(c.strip() for c in row):
            continue
        row += [''] * (width - len(row))
        if [c.strip() for c in row][:len(names)] == names:
            table[i] = ['' if j in cols else c for j, c in enumerate(row)] + ['type'] + (['bonnet'] if caps else [])
            continue
        marked = [(names[j], row[j].strip()) for j in cols if row[j].strip() and row[j].strip() not in '-–—'
                  and (caps or row[j].strip().lower() not in _NO_MARKS)]
        words = [w for w, _ in marked]
        if len(words) == 2 and {_norm_name(w) for w in words} & {'but', 'buts', 'goal'} and {_norm_name(w) for w in words} & {
                'tir', 'tirs', 'shot'}:
            marked = [m for m in marked if _norm_name(m[0]) in ('but', 'buts', 'goal')]
        cap = marked[0][1].lstrip('#') if caps and len(marked) == 1 and marked[0][1].lstrip('#').isdecimal() else ''
        table[i] = ['' if j in cols else c for j, c in enumerate(row)] + [' + '.join(w for w, _ in marked)] + ([cap] if caps else [])
    return _csv(table, delimiter)


def normalize(text, period_known=False, time_kind=None):
    text = action_columns(text, time_kind)
    return merged_periods(text if period_known else period_lines(text, time_kind), time_kind)


def named_action(text, word, time_kind=None):
    """P1-920 : fichier « buts.csv » sans colonne d'action -> colonne « type » remplie du nom du fichier."""
    table, delimiter = _table(text)
    head, kinds = _header(table, time_kind) if table else (None, {})
    if head is None or {'type', 'issue'} & set(kinds.values()):
        return text
    width = max(len(r) for r in table)
    for i, row in enumerate(table):
        if i >= head and any(c.strip() for c in row):
            table[i] = row + [''] * (width - len(row)) + ['type' if i == head else word]
    return _csv(table, delimiter)
