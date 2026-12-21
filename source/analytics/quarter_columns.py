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


def _stat(words, aliases=None):
    """Statistique (clé de ``box_score.STATS``) qu'un titre ou un nom désigne EN ENTIER, sinon ''."""
    from analytics.app_bridge import _norm_name
    from analytics.box_score import STATS, _column, _norm
    text = _norm_name(words)
    for team in sorted((a for a in (aliases or {}) if len(a) > 2), key=len, reverse=True):
        text = re.sub(rf'(?<!\w){re.escape(team)}(?!\w)', ' ', text)
    key = re.sub('_+', '_', _FILLERS.sub('', _norm(re.sub(r"[-–—_:.'’\s]+", ' ', text)))).strip('_')
    found = _column(key) if key else ''
    return found if found in STATS and found != 'minutes' else ''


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


def _find(text):
    """(tableau, séparateur, ligne d'en-tête, {période: colonne}, colonne du total) d'une feuille par joueuse sans statistique nommée, sinon None."""
    from analytics.app_bridge import _header_map, _period_label
    from analytics.box_score import _BARE_PERIOD, ROW_STATS, _box_header, _norm
    from analytics.player_file import _table
    table, delimiter = _table(text)
    for i, row in enumerate((table or [])[:10]):
        names = [c for c in row if c]
        kinds = _box_header(row)
        if len(names) < 2 or not {'joueur', 'nom'} & set(kinds):
            continue
        if len({_norm(c) for c in names}) < len(names) or set(kinds) & {*ROW_STATS, 'buts_tirs'} \
                or set(_header_map(names).values()) & {'type', 'periode', 'chrono', 'video_s', '_ecoule', 'issue'}:
            return None
        periods = {int(m.group(1)): j for j, m in ((j, _BARE_PERIOD.fullmatch(_norm(c))) for j, c in enumerate(row)) if m}
        if periods:
            periods.update({int(p): j for j, c in enumerate(row) if j not in periods.values() and (p := _period_label(c)) in ('5', '6') and int(p) not in periods})
        total = next((j for j, c in enumerate(row) if _norm(c) in (('total', 'totaux', 'match') if periods else ('total', 'totaux'))), None)
        return (table, delimiter, i, periods, total) if periods or total is not None else None
    return None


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
    if not found or not found[3] or found[4] is not None or not _named(label, found[0][:found[2]], aliases)[0]:
        return []
    return sorted({1, 2, 3, 4} - set(found[3]))


def convert(label, text, aliases=None):
    """(même feuille avec une colonne nommée comme la statistique, [points à dire]) ; None si la feuille n'est pas de cette forme."""
    from analytics.app_bridge import _norm_name
    from analytics.box_score import LABELS, TOTAL_LABELS, _box_header, _cells_team, _norm
    found = _find(text)
    if not found:
        return None
    table, delimiter, i, periods, total = found
    stat, place = _named(label, table[:i], aliases)
    if not stat or total is None and not {1, 2, 3, 4} <= set(periods):
        return None
    head, drop = table[i], {*periods.values(), total}
    out, said = [r for r in table[:i]], []
    sides = {side for a, side in (aliases or {}).items() if len(a) > 2 and re.search(rf'(?<!\w){re.escape(a)}(?!\w)', _norm_name(place))}
    if 'equipe' not in _box_header(head) and not any(_cells_team([c for c in r if c], aliases) for r in table) and len(sides) == 1:
        out.append([sides.pop()])  # « Buts Granville.csv »
        i_head = len(out)
    else:
        i_head = i
    out.append([c for j, c in enumerate(head) if j not in drop] + [stat])
    for row in table[i + 1:]:
        row = row + [''] * (len(head) - len(row))
        if [_norm(c) for c in row[:len(head)]] == [_norm(c) for c in head]:
            out.append(out[i_head])
            continue
        if len([c for c in row if c]) < 2:
            out.append(row)  # titre d'un bloc
            continue
        try:
            cells = [_count(row[j]) for j in periods.values()]
            written = _count(row[total]) if total is not None else None
        except ValueError:
            return None
        known = [c for c in cells if c is not None]
        value = written if written is not None else sum(known) if known and {1, 2, 3, 4} <= set(periods) else None
        kept = [c for j, c in enumerate(row[:len(head)]) if j not in drop]
        who = ' '.join(c for c in kept if c)[:40]
        if written is not None and known and {1, 2, 3, 4} <= set(periods) and sum(known) != written and not any(_norm(c) in TOTAL_LABELS for c in kept):
            said.append(f"{label} : {who} : {LABELS[stat].lower()} « Total » {written}, mais {sum(known)} en additionnant les quarts : total écrit gardé, à vérifier")
        out.append(kept + ['' if value is None else str(value)])
    if len(out) == i_head + 1:
        return None
    buf = io.StringIO()
    csv.writer(buf, delimiter=delimiter, lineterminator='\n').writerows(out)
    return buf.getvalue(), said


def unnamed_quarters(text):
    """« Q1 ; Q2 ; Q3 » sans « Total » ni « Q4 » : une ligne n'est pas UNE action, elle ne doit pas être comptée comme telle."""
    found = _find(text)
    return bool(found and found[3] and found[4] is None)
