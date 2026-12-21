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


_MATCH_COLUMNS = {'match', 'date', 'adversaire', 'journee', 'rencontre', 'opponent', 'game', 'matchday', 'match_id', 'game_id', 'match_date', 'date_match'}


def several_matches(table, head, kinds):
    """P0-932 : raison du refus d'un journal qui contient PLUSIEURS MATCHS (colonne « Adversaire », « Match », « Date »), sinon ''. Avant : les actions de
    tous les matchs réunies en un seul, sans un mot. Exigé : chaque valeur sur des lignes qui se suivent, et le quart qui recommence à chaque changement
    (une colonne « Adversaire » qui nomme la joueuse adverse, ou une heure de saisie, n'est pas un match)."""
    from analytics.app_bridge import _canon_header, _period_label
    period = next((j for j, k in kinds.items() if k == 'periode'), None)
    body = [r for r in table[head + 1:] if len([c for c in r if c.strip()]) > 1 and r != table[head]]
    for j, name in enumerate(table[head]):
        if _canon_header(name) not in _MATCH_COLUMNS or kinds.get(j) in ('periode', 'equipe', 'type', 'joueur', 'joueur2'):
            continue
        runs = []
        for r in body:
            value = r[j].strip() if j < len(r) else ''
            quarter = _period_label(r[period].strip()) if period is not None and period < len(r) and r[period].strip() else ''
            if value and (not runs or runs[-1][0] != value):
                runs.append((value, quarter, quarter))
            elif runs:
                runs[-1] = (runs[-1][0], runs[-1][1], quarter or runs[-1][2])
        values = [v for v, _, _ in runs]
        if len(runs) > 1 and len(set(values)) == len(values) and all(b[1] <= a[2] for a, b in zip(runs, runs[1:])) \
                and not any(re.search(r'\d[:h]\d', v) for v in values) and (period is not None or len(body) > len(runs)):
            return (f"plusieurs matchs dans le même fichier (« {name.strip()[:30]} » : {', '.join(values[:3])[:80]}) : importer un fichier par match")
    return ''


def side_by_side(text, aliases=None):
    """P1-960 : DEUX JOURNAUX CÔTE À CÔTE, un par équipe (« Granville » au-dessus de « Quart ; Chrono ; Bonnet ; Action », « Cherbourg » au-dessus du même en-tête)
    -> un seul journal avec sa colonne équipe (2e bloc à la suite). Avant : fichier refusé. Les deux titres doivent nommer les deux équipes du match."""
    from analytics.app_bridge import _header_map
    from analytics.box_score import _cells_team
    table, delimiter = _table(text)
    if not table:
        return text
    for i, row in enumerate(table[1:12], start=1):
        cells = [c.strip() for c in row]
        starts = [j for j, c in enumerate(cells) if c and c.lower() == next(x for x in cells if x).lower()] if any(cells) else []
        if len(starts) != 2:
            continue
        spans = [(starts[0], starts[1]), (starts[1], len(cells))]
        heads = [[c for c in cells[a:b] if c] for a, b in spans]
        kinds = set(_header_map(heads[0]).values())
        if [h.lower() for h in heads[0]] != [h.lower() for h in heads[1]] or 'type' not in kinds or 'equipe' in kinds or len(set(heads[0])) != len(heads[0]):
            return text
        above = next((r for r in reversed(table[:i]) if any(c.strip() for c in r)), [])
        teams = [_cells_team(above[a:b], aliases) for a, b in spans]
        if set(teams) != {'A', 'B'}:
            return text
        width = max(b - a for a, b in spans)
        out = [[] for _ in range(i)] + [cells[spans[0][0]:spans[0][1]] + [''] * (width - spans[0][1] + spans[0][0]) + ['equipe']]
        for (a, b), team in zip(spans, teams):
            for r in table[i + 1:]:
                part = [c.strip() for c in r[a:b]]
                out.append(part + [''] * (width - len(part)) + [team] if any(part) else [])
        return _csv(out, delimiter)
    return text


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


_SCORERS = {'buteuse', 'buteuses', 'buteur', 'buteurs', 'scorer', 'goal_scorer', 'goalscorer', 'marqueuse', 'marqueur', 'marcatore', 'marcatrice', 'goleadora',
            'goleador', 'torschutze', 'torschutzin'}


def scorers(text, time_kind=None):
    """P1-928 : liste de buts (« Quart ; Chrono ; Équipe ; Buteuse ») sans colonne d'action : chaque ligne qui nomme une buteuse est un but.
    Avant : « colonnes obligatoires absentes : type »."""
    from analytics.app_bridge import _canon_header, _header_map
    from analytics.box_score import STATS, _column
    table, delimiter = _table(text)
    for i, row in enumerate((table or [])[:12]):
        names = [c for c in row if c.strip()]
        who = next((j for j, c in enumerate(row) if _canon_header(c) in _SCORERS), None)
        if len(names) < 2 or who is None:
            continue
        if {'type', 'issue'} & set(_header_map(names, time_kind).values()) or any(_column(c) in STATS and _column(c) != 'minutes' for c in names):
            return text  # une action est écrite, ou des nombres de buts par joueuse
        width = max(len(r) for r in table)
        for n, r in enumerate(table):
            if n >= i and any(c.strip() for c in r):
                table[n] = r + [''] * (width - len(r)) + ['type' if n == i or r == row else 'but' if who < len(r) and r[who].strip() else '']
        return _csv(table, delimiter)
    return text


_QUARTER_CLOCK = re.compile(r"((?:q|p|qt|quart|p[ée]riode|period|quarter)\s*\.?\s*[1-6]|[1-6]\s*(?:e|er|[èe]re|[èe]me|st|nd|rd|th)?(?:\s*(?:quart(?:-temps)?|qt|p[ée]riode|quarter|period))?)"
                            r"\s*[-–/|,: ]\s*(\d{1,2}[:'’]\d{2})", re.I)


def split_period_clock(text):
    """P1-930 : quart et chrono dans la MÊME case (« Q1 7:30 », « 1 - 7:30 », « 2e quart 5:00 ») -> deux colonnes. Toutes les cases de la colonne doivent
    s'écrire ainsi. Un en-tête qui ne dit pas le sens du temps devient « Temps » (sens à déclarer, jamais deviné)."""
    from analytics.app_bridge import _canon_header, _header_map, AMBIGUOUS_TIME_HEADERS
    table, delimiter = _table(text)
    for i, row in enumerate((table or [])[:12]):
        names = [c for c in row if c.strip()]
        if len(names) < 3 or len(set(names)) < len(names):
            continue
        body = [r for r in table[i + 1:] if len([c for c in r if c.strip()]) > 1]
        for j, name in enumerate(row):
            cells = [r[j].strip() for r in body if j < len(r) and r[j].strip()]
            found = [_QUARTER_CLOCK.fullmatch(c) for c in cells]
            if not cells or not all(found):
                continue
            kinds = _header_map(names)
            if 'periode' in [k for c, k in kinds.items() if c != name] or not {'type', 'equipe'} & set(kinds.values()):
                return text
            timed = kinds.get(name) in ('chrono', '_ecoule', 'video_s') or _canon_header(name) in AMBIGUOUS_TIME_HEADERS
            width = max(len(r) for r in table)
            for n, r in enumerate(table):
                m = _QUARTER_CLOCK.fullmatch(r[j].strip()) if n > i and j < len(r) else None
                if n == i or m:
                    r = r + [''] * (width - len(r))
                    r[j] = (name if timed else 'Temps') if n == i else re.sub("['’]", ':', m.group(2))
                    table[n] = r + ['periode' if n == i else re.search(r'[1-6]', m.group(1)).group()]
            return _csv(table, delimiter)
        break
    return text


def marks_to_actions(text):
    """P1-931 : grille SANS temps, une colonne par action, des croix dans les cases (« Quart ; Équipe ; Bonnet ; But ; Tir raté ; Perte ») -> une ligne par
    croix, colonne « Action ». None si une seule case contient autre chose (nombres = feuille de totaux)."""
    from analytics.app_bridge import AMBIGUOUS_TIME_HEADERS, ISSUE_SYNONYMS, TYPE_SYNONYMS, _canon_header, _header_map, _known_type_word, _type_with_issue, _vocab
    from analytics.events import TYPES
    table, delimiter = _table(text)
    for i, row in enumerate((table or [])[:12]):
        names = [c for c in row if c.strip()]
        kinds = _header_map(names) if len(names) >= 3 and len(set(names)) == len(names) else {}
        if not {'joueur', 'nom', 'equipe'} & set(kinds.values()):
            continue
        if {'type', 'chrono', '_ecoule', 'video_s'} & set(kinds.values()) or {_canon_header(c) for c in names} & AMBIGUOUS_TIME_HEADERS:
            return None

        def action(name):
            kind, _issue, _sit = _type_with_issue(name, '', '')
            return _vocab(kind, TYPE_SYNONYMS) in TYPES or _known_type_word(_vocab(name, TYPE_SYNONYMS)) or _vocab(name, ISSUE_SYNONYMS) == 'but'
        cols = [j for j, c in enumerate(row) if c.strip() and kinds.get(c) not in ('periode', 'equipe', 'joueur', 'nom', 'note') and action(c.strip())]
        cells = [r[j].strip().lower() for r in table[i + 1:] for j in cols if j < len(r) and r[j].strip()]
        if len(cols) < 2 or not cells or not set(cells) <= _MARKS - {'1'} or 'tir' in [row[j].strip().lower() for j in cols]:
            return None  # « Tir » + « But » cochés : un tir ou deux ? jamais deviné ici
        out = table[:i] + [['' if j in cols else c for j, c in enumerate(row)] + ['Action']]
        for r in table[i + 1:]:
            r = r + [''] * (len(row) - len(r))
            marked = [row[j].strip() for j in cols if r[j].strip()]
            rest = ['' if j in cols else c for j, c in enumerate(r)]
            out += [rest + [word] for word in marked] or [r if len([c for c in r if c.strip()]) == 1 else []]
        return _csv(out, delimiter)
    return None


def normalize(text, period_known=False, time_kind=None):
    text = scorers(action_columns(text, time_kind), time_kind)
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


_COUNT_HEADS = {'nombre', 'nb', 'nbre', 'quantite', 'qte', 'count', 'fois', 'combien', 'occurrences', 'nombre_de_fois'}


def counted(text, time_kind=None, said=None):
    """P2-935 : journal AVEC temps et colonne « Nombre » (« Perte ; 2 ») -> une ligne par action (copies en fin de texte : numéros de ligne gardés).
    Avant : comptée une fois, et « 2 » lu comme un nom de joueuse. Une suite 1, 2, 3… est un numéro de ligne, pas un nombre d'actions."""
    from analytics.app_bridge import _canon_header
    table, delimiter = _table(text)
    head, kinds = _header(table, time_kind) if table else (None, {})
    if head is None or 'type' not in kinds.values():
        return text
    col = next((j for j, c in enumerate(table[head]) if _canon_header(c) in _COUNT_HEADS), None)
    body = [r for r in table[head + 1:] if len([c for c in r if c.strip()]) > 1 and r != table[head]]
    values = [r[col].strip() if col is not None and col < len(r) else '' for r in body]
    if col is None or not any(values) or not all(re.fullmatch(r'\d{1,2}|', v) for v in values):
        return text
    ranks = len(values) > 2 and values == [str(int(values[0] or 0) + k) for k in range(len(values))]
    copies, extra, zero = [], 0, 0
    for i, r in enumerate(table):
        if i < head or col >= len(r):
            continue
        times, r[col] = r[col].strip(), ''
        if i == head or r not in body and len([c for c in r if c.strip()]) < 2 or ranks or not times.isdecimal():
            continue
        if times == '0':
            table[i], zero = [], zero + 1
        copies += [list(r)] * (int(times) - 1)
    if said is not None and copies:
        said.append(f"colonne « Nombre » : {len(copies)} action{'s' if len(copies) > 1 else ''} de plus que de lignes (« Perte ; 2 » = deux actions au même instant)")
    return _csv(table + copies, delimiter)


def match_elapsed(text, time_kind=None, period_s=None, said=None):
    """P1-939 : temps écoulé DEPUIS LE DÉBUT DU MATCH (« 17:00 » = 3e quart) -> temps écoulé dans la période. Avant : toutes les actions après le 1er quart
    refusées (« hors de la période »), ou le fichier entier sans colonne période. Exigé : colonne de temps écoulé (nommée ou déclarée), aucun temps hors du
    quart écrit sur sa ligne ; sans colonne période, temps qui ne baisse jamais et va jusqu'au 4e quart."""
    from analytics.app_bridge import _period_label
    table, delimiter = _table(text)
    head, kinds = _header(table, time_kind) if table else (None, {})
    if head is None or '_ecoule' not in kinds.values() or 'chrono' in kinds.values():
        return text
    length = int(period_s or 480)
    clock = next(j for j, k in kinds.items() if k == '_ecoule')
    col = next((j for j, k in kinds.items() if k == 'periode'), None)
    rows = [(i, r) for i, r in enumerate(table) if i > head and len([c for c in r if c.strip()]) > 1 and r != table[head]]
    times = [_seconds(r[clock]) if clock < len(r) and ':' in r[clock] else None for _, r in rows]
    if not rows or None in times or max(times) > 4 * length:
        return text
    if col is not None:
        quarters = [_period_label(r[col].strip()) if col < len(r) else '' for _, r in rows]
        if not all(q in ('1', '2', '3', '4') for q in quarters):
            return text
        quarters = [int(q) for q in quarters]
        if not all((q - 1) * length <= t <= q * length for q, t in zip(quarters, times)) or not any(t > length for t in times):
            return text
    else:
        if any(b < a for a, b in zip(times, times[1:])) or max(times) <= 3 * length:
            return text
        quarters = [max(1, -(-t // length)) for t in times]
    width = max(len(r) for r in table)
    for (i, r), q, t in zip(rows, quarters, times):
        left = t - (q - 1) * length
        r = r + [''] * (width - len(r))
        r[clock] = f'{left // 60}:{left % 60:02d}'
        table[i] = r + ([str(q)] if col is None else [])
    if col is None:
        for i, r in enumerate(table):
            if i == head or i > head and r == table[head]:
                table[i] = r + [''] * (width - len(r)) + ['periode']
    if said is not None:
        said.append(f"temps écoulé depuis le début du match (jusqu'à {max(times) // 60}:{max(times) % 60:02d}) : ramené à chaque quart de {length // 60}:{length % 60:02d}"
                    + ('' if col is not None else ', quart déduit de ce temps — à vérifier'))
    return _csv(table, delimiter)


def score_pair(text, time_kind=None, aliases=None):
    """P2-950 : score courant en DEUX colonnes (« Score A ; Score B », « Score Granville ; Score Cherbourg ») -> une colonne « score », contrôlée contre les
    buts codés. Avant : « colonnes non lues », un but manquant n'était pas signalé."""
    from analytics.app_bridge import SCORE_COLUMNS, _canon_header, _norm_name
    from analytics.team_layout import side
    table, delimiter = _table(text)
    head, kinds = _header(table, time_kind) if table else (None, {})
    if head is None or {_canon_header(c) for c in table[head]} & set(SCORE_COLUMNS):
        return text
    found = {}
    for j, name in enumerate(table[head]):
        words = re.split(r'[\s_\-]+', _norm_name(name))
        if kinds.get(j) in ('periode', 'chrono', 'equipe', 'type', 'joueur') or not {'score', 'marque'} & set(words):
            continue
        rest = ' '.join(w for w in words if w not in ('score', 'marque', 'equipe', 'team', 'de', 'du', 'courant'))
        order = side(rest, aliases) or {'home': 'A', 'domicile': 'A', 'local': 'A', 'away': 'B', 'exterieur': 'B', 'visiteur': 'B', '1': 'A', '2': 'B'}.get(rest)
        if not order or order in found:
            return text
        found[order] = j
    if set(found) != {'A', 'B'}:
        return text
    a, b = found['A'], found['B']
    body = [r for r in table[head + 1:] if r != table[head] and max(a, b) < len(r)]
    if not body or not all(re.fullmatch(r'\d{1,2}|', r[j].strip()) for r in body for j in (a, b)):
        return text
    title = list(table[head])
    for i, r in enumerate(table):
        if i >= head and max(a, b) < len(r):
            r[a] = 'score' if r == title or i == head else f'{r[a].strip()}-{r[b].strip()}' if r[a].strip() and r[b].strip() else ''
            r[b] = ''
    return _csv(table, delimiter)
