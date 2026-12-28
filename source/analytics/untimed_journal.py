"""P0-926 : JOURNAL D'ACTIONS SANS AUCUN TEMPS (« Quart ; Équipe ; Bonnet ; Action »), la feuille la plus simple tenue au bord du bassin.

Avant : fichier entier refusé (« colonnes obligatoires absentes : chrono »), buts compris. Les actions sont maintenant COMPTÉES : totaux par joueuse
et par équipe, score par quart. Rien n'est daté : aucune chronologie, aucune supériorité déduite, aucune possession. Le vocabulaire est lu par la fusion
habituelle (``merge_csv_files``) grâce à un repère provisoire, une valeur par ligne, qui n'est jamais enregistré."""
import csv
import io
import re

_TIME_KEYS = {'chrono', '_ecoule', 'video_s', 'minute', 'minutes', 'min', 'mins', 'sec', 'secs', 'seconde', 'secondes', 'heure', 'horaire', 'timestamp', 'debut',
              'fin', 'start', 'end', 'instant'}
_MAX_ROWS = 480
_COUNTS = {'nombre', 'nb', 'nbre', 'quantite', 'qte', 'count', 'fois', 'combien', 'occurrences', 'nombre_de_fois', 'total'}


class _SeveralMatches(Exception):
    pass


def _parts(name, raw, loose=(), aliases=None, rejects=None):
    from analytics.app_bridge import is_json_events, is_timeline_xml, json_timeline_xml, json_to_csv, timeline_to_csv, workbook_parts
    if 'video' in loose:  # P1-941 : export de découpage vidéo sans quart ni chrono
        xml = raw if is_timeline_xml(raw) else json_timeline_xml(raw) if is_json_events(raw) else None
        if xml is not None:
            left = []
            text = timeline_to_csv(xml, left, aliases, [])
            if rejects is not None:
                rejects += [f'{name}, {r}' for r in left]
            return [(name, text)]
    if is_timeline_xml(raw) or is_json_events(raw) and json_timeline_xml(raw) is not None:
        return None
    return [(name, json_to_csv(raw))] if is_json_events(raw) else workbook_parts(name, raw)


def _coarse_time(table, head, kinds, loose, said):
    """Colonnes de temps que rien ne permet de placer dans un quart, à laisser de côté si l'import le permet (``loose``) : P1-940 « Minute » en minutes
    entières ; P1-941 temps vidéo seul, sans quart ni chrono et sans lecture du tableau. Toute autre colonne de temps : rien n'est laissé de côté."""
    from analytics.app_bridge import AMBIGUOUS_TIME_HEADERS, _canon_header
    columns = {j: _canon_header(table[head][j]) for j in kinds}
    timed = [j for j, k in kinds.items() if k in _TIME_KEYS or columns[j] in _TIME_KEYS | AMBIGUOUS_TIME_HEADERS]
    if not timed:
        return []
    if 'minute' in loose and len(timed) == 1 and columns[timed[0]] in ('minute', 'minutes', 'min', 'mins', 'mn'):
        cells = [r[timed[0]] for r in table[head + 1:] if timed[0] < len(r) and r[timed[0]] and r != table[head]]
        if cells and all(re.fullmatch(r"\d{1,2}\s*(?:'|’|e|min)?", c) for c in cells):
            said.add('minute')
            return timed
    if 'video' in loose and 'video_s' in kinds.values() and all(kinds[j] == 'video_s' or columns[j] in ('debut', 'fin', 'start', 'end') for j in timed):
        said.add('video')
        return timed
    if 'video' in loose and all(columns[j] in ('debut', 'fin', 'start', 'end') for j in timed):
        cells = [r[j] for r in table[head + 1:] if r != table[head] for j in timed if j < len(r) and r[j]]
        seconds = [_seconds(c) for c in cells]
        if cells and None not in seconds and max(seconds) > 600:  # au-delà d'une période : jamais un chrono du tableau
            said.add('video')
            return timed
    return []


def _seconds(cell):
    if re.fullmatch(r'\d{1,5}(?:[.,]\d+)?', cell):
        return float(cell.replace(',', '.'))
    m = re.fullmatch(r'(\d{1,2}):(\d{2}):(\d{2})(?:[.,]\d+)?', cell)
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3)) if m else None


def _clocked(label, text, counters, aliases=None, loose=(), said=None):
    """Texte avec une colonne « chrono » provisoire (et « periode » si rien ne la donne) -> (texte, quart connu), ou None si ce n'est pas un
    journal sans temps."""
    from analytics import journal_layout
    from analytics import quarter_columns
    from analytics.app_bridge import (AMBIGUOUS_TIME_HEADERS, ASSIST_TYPES, ISSUE_SYNONYMS, TYPE_SYNONYMS, _canon_header, _header_map,
                                      _period_number_label, _two_team_columns, _type_with_issue, _vocab, period_from_name, sniff_delimiter, type_from_name)
    from analytics.box_score import STATS
    from analytics.player_file import player_in_name
    text = _two_team_columns(journal_layout.scorers(journal_layout.side_by_side(str(text or '').lstrip('\ufeff'), aliases)), aliases, timeless=True)
    if journal_layout.split_period_clock(text) != text:
        return None
    lines = str(text or '').lstrip('\ufeff').replace('\r\n', '\n').replace('\r', '\n').split('\n')
    first = next((ln for ln in lines[:12] if ln.count(sniff_delimiter(ln)) >= 1), '')
    if not first:
        return None
    delimiter = sniff_delimiter(first)
    table = [[c.strip() for c in r] for r in csv.reader(io.StringIO('\n'.join(lines)), delimiter=delimiter)]
    head = kinds = None
    for i, row in enumerate(table[:12]):
        names = [c for c in row if c]
        if len(names) < 2 or len(set(names)) < len(names):
            continue
        found = _header_map(names)
        if 'type' in found.values():
            head, kinds = i, {j: found.get(c, '') for j, c in enumerate(row) if c}
            break
    if head is None and type_from_name(label) and not quarter_columns.unnamed_quarters(text):  # P1-959 : « buts.csv », onglet « Exclusions » (un fichier par action), sans colonne action ni temps
        for i, row in enumerate(table[:12]):
            names = [c for c in row if c]
            found = _header_map(names) if len(names) >= 2 and len(set(names)) == len(names) else {}
            if {'equipe', 'periode'} & set(found.values()) and {'joueur', 'nom'} & set(found.values()) and not set(found.values()) & {'issue', *STATS}:
                width = max(len(r) for r in table)
                table = [r + [''] * (width - len(r)) + ['Action' if r == row else type_from_name(label)] if j >= i and any(r) else r
                         for j, r in enumerate(table)]
                row = table[i]
                found = _header_map([c for c in row if c])
                head, kinds = i, {j: found.get(c, '') for j, c in enumerate(row) if c}
                break
    if head is None:
        return None
    raw_keys = {_canon_header(c) for c in table[head] if c}
    dropped = _coarse_time(table, head, kinds, loose, said)
    if dropped:
        for j in dropped:
            for r in table[head:]:
                if j < len(r):
                    r[j] = ''
            kinds.pop(j)
        raw_keys = {_canon_header(c) for c in table[head] if c}
    if set(kinds.values()) & _TIME_KEYS or raw_keys & (_TIME_KEYS | AMBIGUOUS_TIME_HEADERS):
        return None  # un temps existe : son sens est à dire, il n'est pas jeté
    if not {'equipe', 'joueur', 'nom'} & set(kinds.values()) and not player_in_name(label)[0]:
        return None

    body = [r for r in table[head + 1:] if len([c for c in r if c]) > 1]
    several = journal_layout.several_matches(table, head, kinds)
    if several:
        raise _SeveralMatches(f'{label} : {several}')
    times = next((j for j, c in enumerate(table[head]) if _canon_header(c) in _COUNTS and kinds.get(j) != 'periode'
                  and all(re.fullmatch(r'\d{1,2}', r[j]) for r in body if j < len(r) and r != table[head])), None)
    ranks = [r[times] for r in body if r != table[head]] if times is not None else []
    if len(ranks) > 2 and ranks[0].isdecimal() and ranks == [str(int(ranks[0]) + k) for k in range(len(ranks))]:
        for r in table[head + 1:]:  # « Nb ; 1, 2, 3… » : numéro de ligne, pas un nombre d'actions
            if times < len(r):
                r[times] = ''
    heads = [c for c in table[head] if c]
    repeated = []  # « But ; 3 » : trois actions ; les copies vont en fin de texte pour garder les numéros de ligne

    def period_line(row):
        cells = [c.strip(' :') for c in row if c]
        return _period_number_label(cells[0]) if len(cells) == 1 else None
    column = next((j for j, k in kinds.items() if k == 'periode'), None)
    titled = column is None and any(period_line(r) for r in table)
    known = column is not None or titled or bool(period_from_name(label))
    action = next(j for j, k in kinds.items() if k == 'type')
    width, current, last, scored, out = max(len(r) for r in table), None, None, None, []
    for when in counters:
        counters[when] += 2  # jamais deux actions voisines d'un fichier à l'autre
    for i, row in enumerate(table):
        if titled and period_line(row):
            current = period_line(row)
        if len([c for c in row if c]) < 2 or i < head:
            out.append(row if not (titled and period_line(row)) else [])
            continue
        row = row + [''] * (width - len(row))
        if [c for c in row if c] == heads:
            if times is not None:
                row[times] = ''
            out.append(row + ['chrono'] + (['periode'] if titled or not known else []))
            continue
        if column is not None:
            last = row[column] = row[column] or last or ''  # quart écrit (ou fusionné) sur sa seule 1re action
        when = row[column] if column is not None else current if titled else period_from_name(label) or '1'
        if when is None:
            return None  # actions avant la 1re ligne « Quart 1 »
        copies = int(row[times] or 1) if times is not None else 1
        if times is not None:
            row[times] = ''
        if copies == 0:
            out.append([])
            continue
        word = row[action]
        kind, issue, _sit = _type_with_issue(word, '', '')
        follows = _vocab(kind, TYPE_SYNONYMS) in ASSIST_TYPES and scored == when  # « But » puis « Passe décisive » : la même action
        counters[when] = n = counters.get(when, 0) + (not follows)
        scored = when if follows or _vocab(issue or word, ISSUE_SYNONYMS) == 'but' else None
        if n > _MAX_ROWS:
            return None
        out.append(row + [f'{(_MAX_ROWS - n) // 60}:{(_MAX_ROWS - n) % 60:02d}'] + ([when] if titled or not known else []))
        repeated += [(row, when)] * (copies - 1)
    for row, when in repeated:
        counters[when] = n = counters[when] + 2
        if n > _MAX_ROWS:
            return None
        out.append(row + [f'{(_MAX_ROWS - n) // 60}:{(_MAX_ROWS - n) % 60:02d}'] + ([when] if titled or not known else []))
    buf = io.StringIO()
    csv.writer(buf, delimiter=delimiter, lineterminator='\n').writerows(out)
    return buf.getvalue(), known


def with_clock(files, aliases=None, strict=False, loose=(), said=None, rejects=None):
    """[(nom, contenu)] -> ([(nom, texte à repère provisoire)], quarts connus) si TOUS les fichiers sont des journaux sans temps, sinon None."""
    out, counters, known = [], {}, True
    try:
        for name, raw in files:
            parts = None if raw is None else _parts(str(name or 'fichier'), raw, loose, aliases, rejects)
            if not parts:
                return None
            for label, text in parts:
                done = _clocked(label, text, counters, aliases, loose, said)
                if done is None:
                    return None
                out.append((label, done[0]))
                known = known and done[1]
    except (ValueError, csv.Error):
        return None
    except _SeveralMatches:
        if strict:
            raise
        return None
    return (out, known) if out else None


# Colonnes de l'export joueuses qui dépendent du TEMPS, ou que la feuille de totaux ne porte pas : jamais écrites ici.
_TIMED = ('minutes', 'plus_moins', 'pertes_30s', '_inferiorite', '_jeu_place', '_centre', '_coup_franc', 'cadres_subis')


def _join_mirrors(rows):
    """La même action écrite sur deux lignes qui se suivent (« Tir arrêté » de la tireuse puis « Arrêt » de la gardienne ; exclusion commise puis
    provoquée ; sprint gagné puis perdu) -> une seule. Renvoie (actions, notes) : une paire possible mais non voisine est dite, jamais réunie."""
    def mirror(e):
        return not e.get('joueur') and not e.get('nom') and next(
            (k for k in ('gardienne', 'joueur2') if e.get(k)), 'note' if e['type'] == 'sprint' and 'perdu' in (e.get('note') or '') else None)

    def pair(m, e):
        field = mirror(m)
        return (field and (e.get('joueur') or e.get('nom')) and (field == 'note' or not e.get(field)) and m['type'] == e['type']
                and m['equipe'] == e['equipe'] and m.get('issue') == e.get('issue') and m['periode'] == e['periode'])
    rows = sorted((dict(e) for e in rows), key=lambda e: (e['periode'], -e['chrono']))
    out = []
    for e in rows:
        near = out[-1] if out and out[-1]['periode'] == e['periode'] and abs(out[-1]['chrono'] - e['chrono']) <= 1 and not out[-1].get('_paire') else None
        if near is not None and (pair(e, near) or pair(near, e)):
            m, main = (e, near) if pair(e, near) else (near, e)
            out[-1] = {**main, mirror(m): m[mirror(m)], '_paire': True}
        else:
            out.append(e)
    left = [m for m in out if mirror(m)]
    doubt = sum(any(pair(m, e) for e in out) for m in left)
    for e in out:
        e.pop('_paire', None)
    return out, [f"{doubt} ligne{'s' if doubt > 1 else ''} de gardienne ou de joueuse adverse (arrêt, exclusion provoquée…) qui répète{'nt' if doubt > 1 else ''} "
                 "peut-être une action déjà écrite ailleurs dans la liste : comptée à part, à vérifier"] if doubt else []


def _same_actions(sources, aliases, file_team):
    """P1-947 : deux fichiers sans temps qui notent en grande partie les mêmes actions (deux observatrices) : comptées deux fois, dit. Un fichier par quart, par
    mi-temps ou par équipe n'est pas concerné."""
    from collections import Counter
    from analytics.app_bridge import merge_csv_files, period_from_name
    from analytics.bundle import half_of
    seen, out = [], []
    for label, text in sources:
        if period_from_name(label) or half_of(label)[0]:
            continue
        rows = merge_csv_files([(label, text)], aliases=aliases, file_team=file_team, period_s=_MAX_ROWS)[1]
        keys = Counter((e['periode'], e['equipe'], e.get('joueur') or e.get('nom') or '', e['type'], e.get('issue') or '') for e in rows)
        for other, found in seen:
            common = sum((keys & found).values())
            if common >= 2 and 2 * common >= min(sum(keys.values()), sum(found.values())):
                out.append(f"« {other[:40]} » et « {label[:40]} » notent {common} actions identiques (quart, équipe, joueuse, action) : comptées deux fois — si c'est le "
                           "même match noté par deux personnes, n'importer qu'un des deux fichiers")
        seen.append((label, keys))
    return out


def read(files, aliases=None, file_team=None, loose=()):
    """-> None (pas un journal sans temps) ou {'joueuses': feuille CSV ou '', 'equipes': tableau d'équipes ou None, 'actions': n,
    'erreurs': [...], 'notes': [...]}. Mêmes refus de ligne que l'import habituel."""
    from analytics import box_score
    from analytics import events as ev
    from analytics.app_bridge import IGNORED_PREFIX, merge_csv_files
    from analytics.stats_export import players_csv, teams_csv
    from analytics.team_sheet import TEAM_STATS
    left_out, rejects = set(), []
    try:
        found = with_clock(files, aliases, strict=True, loose=loose, said=left_out, rejects=rejects)
    except _SeveralMatches as exc:
        return {'joueuses': '', 'equipes': None, 'actions': 0, 'erreurs': [str(exc)], 'notes': [], 'colonnes': []}
    if not found:
        return None
    sources, known = found
    said = []
    _text, rows, errors, _dup = merge_csv_files(sources, conflicts=said, aliases=aliases, file_team=file_team, period_s=_MAX_ROWS)
    out = {'joueuses': '', 'equipes': None, 'actions': len(rows),
           'erreurs': rejects + [re.sub(r' au même instant \(.*?\)', ' juste à côté dans la liste', e) for e in errors],
           'notes': [], 'colonnes': [c for c in said if c.startswith(IGNORED_PREFIX)]}
    if not rows:
        return out
    rows, doubts = _join_mirrors(rows)
    out['actions'] = len(rows)
    stats = ev.compute(rows, None, {'A': 'A', 'B': 'B'})
    table = list(csv.reader(io.StringIO(players_csv(stats))))
    timed = _TIMED + (() if all(e.get('gardienne') for e in rows if e['type'] == 'tir' and e['issue'] == 'but') else ('buts_encaisses',))
    keep = [j for j, h in enumerate(table[0]) if not any(t in h for t in timed) and (known or not h.startswith('fautes_perso_p')) and (j < 2 or any(r[j] for r in table[1:]))]
    if len(table) > 1:
        buf = io.StringIO()
        csv.writer(buf, lineterminator='\n').writerows([r[j] for j in keep] for r in table)
        out['joueuses'] = buf.getvalue()
    played, _shootout = ev.split_shootout(rows)
    goals = [e for e in played if e['type'] == 'tir' and e['issue'] == 'but']
    if {e['equipe'] for e in played if e.get('equipe')} == {'A', 'B'}:
        score = {T: sum(e['equipe'] == T for e in goals) for T in 'AB'}
        sheet = {T: {'buts': score[T]} for T in 'AB'}
        for label, *cells in list(csv.reader(io.StringIO(teams_csv(stats))))[1:]:
            stat = box_score._column(label)
            if stat in TEAM_STATS and stat not in ('buts_sup', 'buts_ca'):  # ceux-là se déduisent aussi du temps
                for T, cell in zip('AB', cells):
                    if cell.isdecimal():
                        sheet[T][stat] = int(cell)
        periods = sorted({e['periode'] for e in played})
        if known and {1, 2, 3, 4} <= set(periods):
            sheet['periodes'] = {p: {T: sum(e['equipe'] == T and e['periode'] == p for e in goals) for T in 'AB'} for p in periods}
        out['equipes'] = {**sheet, 'non_lus': [], 'verifier': []}
    n = len(rows)
    why, how = "journal sans temps", "ajouter"
    if 'video' in left_out:
        # P3-1578 : timeline avec la période (étiquette « Period », colonne « quart ») : ne pas dire « sans quart ».
        why = "temps vidéo seul, avec la période mais sans chrono" if known else "temps vidéo seul, sans quart ni chrono"
        how = "lancer l'analyse vidéo du match (lecture du tableau) puis réimporter ce fichier, ou ajouter"
    elif 'minute' in left_out:
        why, how = "colonne « Minute » en minutes entières, trop peu précise pour placer une action", "ajouter"
    out['notes'].append(f"{why} : {n} action{'s' if n > 1 else ''} comptée{'s' if n > 1 else ''} par joueuse et par équipe, aucune datée — {how} une colonne « chrono » (temps restant au tableau) pour la chronologie, les supériorités et les séquences")
    out['notes'] += (_same_actions(sources, aliases, file_team) if 1 < len(sources) <= 12 else []) + doubts
    unnamed = sum(not e.get('joueur') and not e.get('nom') for e in goals)
    if unnamed:
        out['notes'].append(f"{unnamed} but{'s' if unnamed > 1 else ''} sans joueuse : dans le score de l'équipe, dans aucune ligne de joueuse")
    return out
