"""P0-969 : « Équipe ; Bonnet ; Nom ; Q1 ; Q2 ; Q3 ; Q4 [; Total] » dont la statistique est dite HORS du tableau : nom du fichier ou de l'onglet
(« buts.csv », onglet « Exclusions ») ou titre au-dessus (« Exclusions par quart-temps »).

Avant : sans colonne « Total », chaque joueuse comptée pour UN but quel que soit son nombre (score 2 – 1 au lieu de 4 – 2) ; sous un titre autre que
« Buts », la feuille prise pour un effectif. Jamais deviné : sans statistique dite, rien n'est compté et la raison est donnée."""
import csv
import io
import re

_FILLERS = re.compile(r"(?:^|(?<=_))(?:par|quarts?|temps|periodes?|joueu(?:se|r)s?|match|du|de|des|la|le|les|l|d|feuille|stats?|statistiques?|total|totaux|nombre|by|per|quarters?|periods?"
                      r"|players?)(?=_|$)")
_MARKS = re.compile(r'[xX✓✔×]{1,9}')


def _club_words():
    from analytics.app_bridge import _GENERIC_TEAM_WORDS
    return frozenset(w for w in _GENERIC_TEAM_WORDS if len(w) > 1 and w not in {'de', 'du', 'des', 'la', 'le', 'les', 'et', 'en', 'sur'})


def _stat(words, aliases=None):
    """Statistique (clé de ``box_score.STATS``) qu'un titre ou un nom désigne EN ENTIER, sinon ''."""
    from analytics.app_bridge import _norm_name, acronym_sides
    from analytics.box_score import GOALS_SHOTS, STATS, _column, _norm
    text = _norm_name(words)
    for word in acronym_sides(words, aliases):  # P2-1316 : « Buts LUC.csv » (sigle du nom complet saisi)
        text = re.sub(rf'(?<!\w){re.escape(word)}(?!\w)', ' ', text)
    club = '|'.join(sorted((re.escape(w) for w in _club_words()), key=len, reverse=True))
    for team in sorted((a for a in (aliases or {}) if len(a) > 2), key=len, reverse=True):
        # P2-1295 : « Buts Granville WP.csv », « buts_LILLE_UC » : les mots de club collés au nom de l'équipe partent avec lui (avant :
        # statistique non reconnue, feuille par quart non lue).
        # Jamais quand ce nom est contenu dans celui de l'autre équipe (« Lille UC » pour « Lille – Lille Métropole », garde-fou P2-1267).
        side, words = aliases[team], set(team.split())
        shared = any(s2 in ('A', 'B') and s2 != side and words <= set(a2.split()) for a2, s2 in aliases.items())
        pad = '' if shared else rf'(?:[\s_.\-]+(?:{club})(?!\w))*'
        lead = '' if shared else rf'(?:(?:{club})[\s_.\-]+)*'
        text = re.sub(rf'(?<!\w){lead}{re.escape(team)}{pad}(?!\w)', ' ', text)
    key = _norm(re.sub(r"[-–—_:.'’\s]+", ' ', text))
    key = _PLAYING_TIME.sub(r'\1minutes\2', key)  # P1-977 : « temps » est aussi un mot de « quart-temps », retiré plus bas
    key = re.sub('_+', '_', _FILLERS.sub('', key)).strip('_')
    found = _column(key) if key else ''
    return found if found in {*STATS, GOALS_SHOTS} else ''


_PLAYING_TIME = re.compile(r'(^|_)(?:temps_de_jeu|temps_joues?|tps_de_jeu|tps_jeu|temps_jeu|minutes_jouees|playing_time|time_played|minutes_played)(_|$)')
_QUARTER = re.compile(r'(?:^|_)(?:(?:q|qt|p|t|quart|periode|quart_temps)_?([1-6])|([1-4])(?:er|ere|e|eme|nd|rd|st|th)?_(?:quart_temps|quart|periode|qt|q))(?=_|$)')
_HALF = re.compile(r'(?:^|_)(?:(?:mt|mi_temps|half)_?([12])|([12])(?:er|re|ere|e|eme|nd|nde|st)?_(?:mt|mi_temps|half))(?=_|$)')
_FRACTIONS = [(re.compile(r'passes?_\(?(?:reussies|ok|r|bonnes)/(?:tentees|total|totales|t|passes)\)?'), ('passes_reussies', 'passes_tot')),
              (re.compile(r'duels?_\(?(?:gagnes|g)/(?:joues|total|totaux|disputes|j|t|duels)\)?'), ('duels_gagnes', 'duels')),
              (re.compile(r'relances?_\(?(?:reussies|ok|r)/(?:tentees|total|totales|t|relances)\)?'), ('relances_reussies', 'relances'))]
_SAVES = re.compile(r'(?:arrets?|saves?)/(?:tirs?|t|shots?)(?:_(?:subis|recus|cadres|contre|total))?')


def _plain(cell):
    from analytics.box_score import _norm
    return re.sub('_*/_*', '/', re.sub('_+', '_', re.sub(r'[()\[\]:]', '_', _norm(cell))).strip('_'))


def _when(cell):
    """(« Q3 » ou « MT1 », reste de l'en-tête) : « Buts 3e quart » -> ('Q3', 'buts'), « MT1 » -> ('MT1', '') ; (None, texte) sinon."""
    key = _plain(cell)
    for prefix, pattern in (('MT', _HALF), ('Q', _QUARTER)):
        found = list(pattern.finditer(key))
        if len(found) == 1:
            m = found[0]
            rest = re.sub(r'^(?:du|de|la|au|en|d)_|_(?:du|de|de_la|au|en)$', '', re.sub('_+', '_', key[:m.start()] + '_' + key[m.end():]).strip('_'))
            return prefix + (m.group(1) or m.group(2)), rest
    return None, key


def _added(cells, fractions=False):
    """Somme écrite (« 3 » ou « 3/5 ») des cases renseignées ; '' si aucune ne l'est ; ValueError si l'une est illisible."""
    from analytics.box_score import _empty_cell
    if not fractions:
        known = [n for n in map(_count, cells) if n is not None]
        return str(sum(known)) if known else ''
    pairs = [re.fullmatch(r'(\d{1,3})\s*/\s*(\d{1,3})', c) for c in cells if not _empty_cell(c)]
    if not all(pairs) or any(int(m.group(1)) > int(m.group(2)) for m in pairs):
        raise ValueError
    return '/'.join(str(sum(int(m.group(g)) for m in pairs)) for g in (1, 2)) if pairs else ''


def _add_named(table, i):
    """« Buts MT1 ; Buts MT2 » et « Buts/Tirs Q1 … Q4 » (2/3) -> une colonne pour le match. Les « Buts Q1 … Q4 » simples sont additionnés par ``box_score``."""
    from analytics.box_score import GOALS_SHOTS, STATS, _column
    groups = {}
    for j, c in enumerate(table[i]):
        m = re.fullmatch(r'(.+) (Q|MT)(\d)', c)
        stat = _column(m.group(1)) if m else ''
        if stat in {*STATS, GOALS_SHOTS} and (m.group(2) == 'MT' or stat == GOALS_SHOTS):
            groups.setdefault((stat, m.group(2)), {})[int(m.group(3))] = j
    used = set()
    present = {_column(c) for c in table[i] if c}
    for (stat, kind), columns in groups.items():
        if stat in present or not ({1, 2} if kind == 'MT' else {1, 2, 3, 4}) <= set(columns):
            continue
        width = max(len(r) for r in table[i:])
        try:
            sums = [_added([r[j] for j in columns.values() if j < len(r)], stat == GOALS_SHOTS) if len([c for c in r if c]) > 1 and r != table[i] else
                    '' if r != table[i] else ('Buts/Tirs' if stat == GOALS_SHOTS else stat) for r in table[i:]]
        except ValueError:
            continue
        table[i:] = [r + [''] * (width - len(r)) + [v] if v else r for r, v in zip(table[i:], sums)]
        used |= set(columns.values())
    table[i:] = [[c for j, c in enumerate(r) if j not in used] if len([c for c in r if c]) > 1 else r for r in table[i:]] if used else table[i:]
    return bool(used)


def tidy(text):
    """P1-973 : en-têtes de feuilles par joueuse ramenés à « Buts Q1 » : « Q1 Buts », « Buts 1er quart », « Buts (Q1) », « Q1 B ; Q1 T », en-tête sur deux
    lignes dont la 1re porte les quarts ; colonnes « Passes réussies/tentées » (« 7/12 ») séparées en deux. Texte rendu tel quel si rien n'est reconnu."""
    from analytics.app_bridge import _header_map
    from analytics.box_score import GOALS_SHOTS, LABELS, ROW_STATS, STATS, _box_header, _column, _empty_cell
    from analytics.player_file import _table
    table, delimiter = _table(text)
    changed, i = False, 0
    while table and i < len(table):
        row = table[i]
        kinds = _box_header(row)
        if not {'joueur', 'nom'} & set(kinds) or len([c for c in row if c]) < 2 or set(_header_map([c for c in row if c]).values()) & {'type', 'chrono', 'video_s', '_ecoule', 'issue'}:
            i += 1
            continue
        above = table[i - 1] + [''] * (len(row) - len(table[i - 1])) if i else []
        if len([c for c in above if c]) > 1 and all(_when(c)[0] or _column(c) in STATS for c in above if c) \
                and not any(above[j] for j, k in enumerate(kinds) if k in ('equipe', 'joueur', 'nom')):
            top, merged = '', []
            for j, c in enumerate(row):
                top = above[j] or (top if c else '')
                merged.append(f'{top} {c}'.strip() if kinds[j] not in ('equipe', 'joueur', 'nom') and c else c)
            row, changed = merged, True
            table[i - 1:i + 1] = [row]
            i -= 1
        parsed = [_when(c) if c and _column(c) not in ROW_STATS else (None, '') for c in row]
        for j, c in enumerate(row):  # « Buts ; dont pen. » -> « Buts ; Buts pen. »
            if j and re.match(r'dont\s', c, re.I) and kinds[j - 1] in ('buts', 'tirs') and _column(f'{kinds[j - 1]} {c[5:]}') in set(STATS) - set(kinds):
                row = row[:j] + [_column(f'{kinds[j - 1]} {c[5:]}')] + row[j + 1:]
        # P2-979 : « E » / « Ex » (exclusions), lettre des feuilles de match, seulement à côté de « B » et « T »
        letters = {'b': 'Buts', 't': 'Tirs', 'g': 'Buts', 'e': 'Exclusions', 'ex': 'Exclusions'} if {'b', 't'} <= {rest for when, rest in parsed if when} else {}
        new = list(row)
        for j, (when, rest) in enumerate(parsed):
            stat = _column(letters.get(rest, rest)) if when and rest else ''
            if when and (not rest or stat in {*STATS, GOALS_SHOTS}):  # P1-976 : « Q1 Temps de jeu » aussi
                new[j] = f"{'Buts/Tirs' if stat == GOALS_SHOTS else LABELS[stat] if stat in ('buts', 'tirs') else 'Temps de jeu' if stat == 'minutes' else stat} {when}" if rest else when
            elif _SAVES.fullmatch(_plain(row[j])):
                new[j] = 'Arrêts'
        if len({c for c in new if c}) < len([c for c in new if c]):
            new = row  # deux colonnes deviendraient la même : rien n'est choisi
        split = [(j, names) for j, c in enumerate(new) for pattern, names in _FRACTIONS if pattern.fullmatch(_plain(c)) and not set(names) & {_column(x) for x in new}]
        for j, names in reversed(split):
            cells = [(r, re.fullmatch(r'(\d{1,3})\s*/\s*(\d{1,3})', r[j] if j < len(r) else '')) for r in table[i + 1:]]
            if any(not m and j < len(r) and not _empty_cell(r[j]) or m and int(m.group(1)) > int(m.group(2)) for r, m in cells) or not any(m for _, m in cells):
                continue
            new[j:j + 1] = names
            for r, m in cells:
                if j < len(r):
                    r[j:j + 1] = m.groups() if m else ['', '']
        changed = changed or new != table[i]
        table[i] = new
        changed = _add_named(table, i) or changed
        i += 1
    if not changed:
        return text
    buf = io.StringIO()
    csv.writer(buf, delimiter=delimiter, lineterminator='\n').writerows(table)
    return buf.getvalue()


def _count(cell):
    """Nombre écrit (« 2 ») ou en croix (« xx ») ; None si la case est vide ; ValueError pour tout autre texte."""
    from analytics.box_score import _empty_cell
    if _empty_cell(cell):
        return None
    if _MARKS.fullmatch(cell):
        return len(cell)
    if not re.fullmatch(r'\d{1,3}(?:[.,]0+)?', cell):
        raise ValueError(cell)
    return int(re.split('[.,]', cell)[0])


def _whole(periods):
    """Vrai si les quarts 1 à 4, ou les deux mi-temps, y sont."""
    return {1, 2, 3, 4} <= set(periods) or {-1, -2} <= set(periods)


def _find(text):
    """(tableau, séparateur, ligne d'en-tête, {période: colonne}, colonne du total) d'une feuille par joueuse sans statistique nommée, sinon None."""
    from analytics.app_bridge import _header_map, _period_label
    from analytics.box_score import _BARE_PERIOD, GOALS_SHOTS, ROW_STATS, _box_header, _norm
    from analytics.player_file import _table
    table, delimiter = _table(text)
    for i, row in enumerate((table or [])[:10]):
        names = [c for c in row if c]
        kinds = _box_header(row)
        if len(names) < 2 or not {'joueur', 'nom'} & set(kinds):
            continue
        if len({_norm(c) for c in names}) < len(names) or set(kinds) & {*ROW_STATS, GOALS_SHOTS} \
                or set(_header_map(names).values()) & {'type', 'periode', 'chrono', 'video_s', '_ecoule', 'issue'}:
            return None
        periods = {int(m.group(1)): j for j, m in ((j, _BARE_PERIOD.fullmatch(_norm(c))) for j, c in enumerate(row)) if m}
        if periods:
            periods.update({int(p): j for j, c in enumerate(row) if j not in periods.values() and (p := _period_label(c)) in ('5', '6') and int(p) not in periods})
        if not periods:  # « MT1 ; MT2 » : clés négatives
            halves = {-int(m.group(1)): j for j, m in ((j, re.fullmatch(r'mt_?([12])', _norm(c))) for j, c in enumerate(row)) if m}
            periods = halves
        total = next((j for j, c in enumerate(row) if _norm(c) in (('total', 'totaux', 'match') if periods else ('total', 'totaux'))), None)
        return (table, delimiter, i, periods, total) if periods or total is not None else None
    return None


def playing_time(label, text, aliases=None):
    """P1-977 : vrai si la feuille sans statistique en colonne est dite « Temps de jeu » (nom ou titre) : temps de jeu seul, non lu (une feuille de totaux
    porte au moins une statistique comptée) ; sert à dire comment l'écrire au lieu de « la feuille ne dit pas de quelle statistique il s'agit »."""
    found = _find(text)
    return bool(found) and _named(label, found[0][:found[2]], aliases)[0] == 'minutes'


def unnamed(text):
    """En-têtes « Q1 », …, « Total » d'une feuille par joueuse qui portent des nombres sans dire lesquels ; [] sinon."""
    found = _find(text)
    if not found:
        return []
    table, _delimiter, i, periods, total = found
    columns = [*periods.values()] + ([total] if total is not None else [])
    return [table[i][j] for j in columns if any(j < len(r) and re.fullmatch(r'\d{1,3}', r[j]) for r in table[i + 1:])]


def _named(label, above, aliases):
    """(statistique dite par le titre, sinon par le nom de l'onglet ou du fichier ; ce nom)."""
    from analytics.app_bridge import _file_stem
    book, _, sheet = str(label or '').rpartition(' › ')
    place = sheet if book else _file_stem(str(label or ''))
    titles = {s for s in (_stat(c, aliases) for r in above for c in r if c) if s}
    return ('' if len(titles) > 1 else next(iter(titles), '') or _stat(place, aliases)), place


def missing_quarters(label, text, aliases=None):
    """Quarts absents (« Q1 ; Q2 ; Q3 » sans « Total ») d'une feuille dont la statistique est dite ; [] sinon."""
    found = _find(text)
    if not found or not found[3] or found[4] is not None or _named(label, found[0][:found[2]], aliases)[0] in ('', 'minutes'):
        return []
    return [] if min(found[3]) < 0 else sorted({1, 2, 3, 4} - set(found[3]))


def unreadable(label, text, aliases=None):
    """P1-977 : statistique dite et quarts complets (ou « Total »), mais une case n'est pas un nombre (« x », « 7h ») : la feuille n'est pas lue ;
    vrai pour le dire (avant : « la feuille ne dit pas de quelle statistique il s'agit », faux)."""
    found = _find(text)
    if not found or _named(label, found[0][:found[2]], aliases)[0] in ('', 'minutes') or found[4] is None and not _whole(found[3]):
        return False
    return convert(label, text, aliases) is None


def convert(label, text, aliases=None):
    """(même feuille avec une colonne nommée comme la statistique, [points à dire]) ; None si la feuille n'est pas de cette forme."""
    from analytics.app_bridge import _norm_name
    from analytics.box_score import GOALS_SHOTS, LABELS, TOTAL_LABELS, _box_header, _cells_team, _norm
    found = _find(text)
    if not found:
        return None
    table, delimiter, i, periods, total = found
    stat, place = _named(label, table[:i], aliases)
    if not stat or stat == 'minutes' or total is None and not _whole(periods):  # temps de jeu seul : jamais une feuille de totaux (dit par l'effectif)
        return None
    def sides_in(words):
        # P2-1295 : nom le plus long d'abord, retiré une fois lu (« Buts Lille Métropole » pour « Lille – Lille Métropole » = B, pas A et B).
        text, found = _norm_name(words), set()
        for a in sorted((a for a in (aliases or {}) if len(a) > 2), key=len, reverse=True):
            pattern = rf'(?<!\w){re.escape(a)}(?!\w)'
            if re.search(pattern, text):
                found.add(aliases[a])
                text = re.sub(pattern, ' ', text)
        from analytics.app_bridge import acronym_sides
        found.update(acronym_sides(words, aliases).values())  # P2-1316 : « Buts LUC », sigle du nom complet saisi
        return found

    def titled(row):
        """« Buts Granville » au-dessus d'un tableau : le titre de l'équipe."""
        cells = [c for c in row if c]
        return [min(sides_in(cells[0]))] if len(cells) == 1 and _stat(cells[0], aliases) == stat and len(sides_in(cells[0])) == 1 else row
    head, drop = table[i], {*periods.values(), total}
    table = [titled(r) for r in table]
    out, said = [r for r in table[:i]], []
    sides = sides_in(place)
    if 'equipe' not in _box_header(head) and not any(_cells_team([c for c in r if c], aliases) for r in table) and len(sides) == 1:
        out.append([sides.pop()])  # « Buts Granville.csv »
        i_head = len(out)
    else:
        i_head = i
    out.append([c for j, c in enumerate(head) if j not in drop] + ['Buts/Tirs' if stat == GOALS_SHOTS else stat])
    for row in table[i + 1:]:
        row = row + [''] * (len(head) - len(row))
        if [_norm(c) for c in row[:len(head)]] == [_norm(c) for c in head]:
            out.append(out[i_head])
            continue
        if len([c for c in row if c]) < 2:
            out.append(row)  # titre d'un bloc
            continue
        try:
            quarters = _added([row[j] for j in periods.values()], stat == GOALS_SHOTS) if _whole(periods) else ''
            written = _added([row[total]], stat == GOALS_SHOTS) if total is not None else ''
        except ValueError:
            return None
        kept = [c for j, c in enumerate(row[:len(head)]) if j not in drop]
        who = ' '.join(c for c in kept if c)[:40]
        if written and quarters and quarters != written and not any(_norm(c) in TOTAL_LABELS for c in kept):
            said.append(f"{label} : {who} : {LABELS.get(stat, 'buts/tirs').lower()} « Total » {written}, mais {quarters} en additionnant les {'mi-temps' if min(periods) < 0 else 'quarts'} : total écrit gardé, à vérifier")
        out.append(kept + [written or quarters])
    if len(out) == i_head + 1:
        return None
    buf = io.StringIO()
    csv.writer(buf, delimiter=delimiter, lineterminator='\n').writerows(out)
    return buf.getvalue(), said


def _write(table, delimiter):
    buf = io.StringIO()
    csv.writer(buf, delimiter=delimiter, lineterminator='\n').writerows(table)
    return buf.getvalue()


def _stacked(table):
    """Deux tableaux côte à côte au même en-tête sans statistique (« Bonnet ; Nom ; Q1… ;; Bonnet ; Nom ; Q1… ») -> l'un sous l'autre, titres compris."""
    from analytics.box_score import _norm
    for i, row in enumerate(table[:10]):
        names = [_norm(c) for c in row]
        again = [j for j, c in enumerate(names) if c and c == next((x for x in names if x), '')]
        if len(again) != 2:
            continue
        cut, blocks = again[1], []
        left, right = [c for c in names[:cut] if c], [c for c in names[cut:] if c]
        if left != right or len(left) < 3 or not any(c in ('q1', 'mt1', 'total') for c in left):
            return None
        for a, b in ((again[0], cut), (cut, None)):
            for r in table:
                part = r[a:b]
                blocks.append(part if any(part) else [])
        return [r for r in blocks if r]
    return None


def split(label, text, aliases=None):
    """[(nom, feuille à une colonne par statistique, [points à dire])] : une feuille par statistique quand plusieurs tableaux sont empilés sous des titres
    différents (« Buts », puis « Exclusions ») — avant, les exclusions du second étaient lues comme des buts. [] si la feuille n'est pas de cette forme."""
    from analytics.box_score import LABELS
    from analytics.player_file import _table
    table, delimiter = _table(text)
    if not table:
        return []
    stacked = _stacked(table)
    if stacked:
        table, text = stacked, _write(stacked, delimiter)
    starts = [(i, _stat(next(c for c in r if c), aliases)) for i, r in enumerate(table) if sum(map(bool, r)) == 1]
    starts = [(i, s) for i, s in starts if s]
    if len({s for _, s in starts}) < 2:
        found = convert(label, text, aliases)
        return [(label, *found)] if found else []
    out, skipped = [], []
    for (i, stat), (end, _next) in zip(starts, starts[1:] + [(len(table), '')]):
        if stat == 'minutes':  # P1-977 : temps de jeu seul, jamais une feuille de totaux : dit, les autres tableaux lus
            skipped.append(f"{label} : tableau « {next(c for c in table[i] if c)[:40]} » : temps de jeu par quart-temps seul, non lu — l'écrire en colonnes "
                           "« Temps de jeu Q1 » … « Temps de jeu Q4 » (additionnées) ou « Temps de jeu » dans la feuille des statistiques")
            continue
        name = f"{label} › {LABELS.get(stat, 'Buts/Tirs')}"
        found = convert(name, _write(table[i:end], delimiter), aliases)
        if not found:
            return []  # un des tableaux n'est pas lisible ainsi : rien n'est choisi
        out.append((name if stat not in [s for _, s in starts[:starts.index((i, stat))]] else f'{name} {i + 1}', *found))
    if out and skipped:
        out[0] = (out[0][0], out[0][1], out[0][2] + skipped)
    return out


def unnamed_quarters(text):
    """« Q1 ; Q2 ; Q3 » sans « Total » ni « Q4 » : une ligne n'est pas UNE action, elle ne doit pas être comptée comme telle."""
    found = _find(text)
    return bool(found and found[3] and found[4] is None)
