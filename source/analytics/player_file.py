"""P1-925 : UN FICHIER (ou une feuille de classeur) PAR JOUEUSE, nommé « 5 Ana.csv », « Bonnet 7 - Zoé.xlsx », « n°5.csv ».

Avant : feuille de totaux sans colonne joueuse = refusée ; journal d'actions = importé, mais tous les buts « sans joueuse ».
Le bonnet n'est lu que s'il est écrit EN TÊTE du nom et suivi d'un nom de personne, ou annoncé (« bonnet », « n° », « # ») : « Match 5 »,
« Granville 2 », « 5 décembre », « 2 » ne désignent personne."""
import csv
import io
import re

_NOT_A_NAME = re.compile(
    r'\b(?:jan\w*|fev\w*|feb\w*|mars|march|avr\w*|apr\w*|mai|may|juin|june?|juil\w*|july?|aout|aug\w*|sept\w*|oct\w*|nov\w*|dec\w*|match\w*|quarts?|'
    r'q\d|p\d|periodes?|tour|journees?|contre|vs|buts?|tirs?|stats?|statistiques?|totaux|total|feuille|equipe|team|joueu(?:se|r)s|actions?|'
    r'exclusions?|arrets?|fautes?|passes?|pertes?|min|minutes?|ans|x|e|eme|er|ere|nd|rd|th|st|finale?|mi ?temps|copie|copy|version|v\d*)\b')
_CAP = re.compile(r'(?:(?P<said>bonnets?|cap|joueuse|joueur|n\s*[°ºo]|num(?:ero)?|#)[\s_.:-]*)?0?(?P<cap>\d{1,2})(?:[\s_.:–—-]+(?P<name>[^\W\d_].*))?$', re.I)


def player_in_name(label, aliases=None):
    """(bonnet, nom) écrits dans un nom de fichier ou de feuille ; (None, '') au moindre doute."""
    from analytics.app_bridge import _file_stem, _norm_name, short_team_name
    m = _CAP.match(_file_stem(label).strip())
    if not m or not 1 <= int(m.group('cap')) <= 99:
        return None, ''
    name = re.sub(r'[\s_]+', ' ', m.group('name') or '').strip(' -–')
    key = _norm_name(name)
    if not name and not m.group('said') or re.search(r'\d', name) or _NOT_A_NAME.search(key):
        return None, ''
    if name and (key in (aliases or {}) or short_team_name(name, aliases or {})):
        return None, ''  # « 5 Granville » : cinquième feuille de l'équipe ?
    return str(int(m.group('cap'))), name


def _table(text):
    from analytics.app_bridge import sniff_delimiter
    source = re.sub(r'\r\n?', '\n', str(text or '').lstrip('\ufeff'))
    first = next((ln for ln in source.split('\n')[:10] if ln.count(sniff_delimiter(ln)) >= 1), '')
    if not first or len(source) > 60_000:
        return None, ''
    try:
        table = [[c.strip() for c in r] for r in csv.reader(io.StringIO(source), delimiter=sniff_delimiter(first))]
    except csv.Error:
        return None, ''
    return [r for r in table if any(r)], sniff_delimiter(first)


def _stats_columns(table):
    """Tableau « une colonne par statistique » (tourné si les statistiques sont écrites en lignes), ou None."""
    from analytics.box_score import GOALS_SHOTS, STATS, _column
    known = set(STATS) | {GOALS_SHOTS}
    width = max(len(r) for r in table)
    for rows in (table, [list(c) for c in zip(*[r + [''] * (width - len(r)) for r in table])]):
        for i, row in enumerate(rows[:6]):
            kinds = [_column(c) if c else '' for c in row]
            if {'joueur', 'nom', 'equipe'} & set(kinds):
                return None
            if {'buts', 'tirs', 'arrets', GOALS_SHOTS} & set(kinds) and len([k for k in kinds if k in known]) >= 2:
                return rows[i:]
    return None


def as_box(label, text, aliases=None):
    """Feuille de totaux d'UNE joueuse (son nom est celui du fichier) -> même feuille avec ses colonnes bonnet et nom ; None sinon."""
    from analytics import box_score
    from analytics.app_bridge import AMBIGUOUS_TIME_HEADERS, HEADER_SYNONYMS, TEAM_TOTALS_FIRST_HEADERS, _canon_header, _period_number_label
    cap, name = player_in_name(label, aliases)
    if not cap:
        return None
    table, delimiter = _table(text)
    if not table or box_score.is_box_score(text):
        return None
    rows = _stats_columns(table)
    if not rows or len(rows) < 2:
        return None
    heads = [HEADER_SYNONYMS.get(_canon_header(c), _canon_header(c)) for c in rows[0] if c]
    if {'chrono', '_ecoule', 'type', 'video_s'} & set(heads) or set(heads) & AMBIGUOUS_TIME_HEADERS:
        return None  # journal d'actions
    body = [r for r in rows[1:] if any(r)]
    quarters = [r for r in body if _period_number_label(r[0])]
    if not rows[0][0] or quarters and _canon_header(rows[0][0]) in TEAM_TOTALS_FIRST_HEADERS:
        rows[0][0] = 'Quart'  # tableau tourné « ; Q1 ; Q2 ; Q3 ; Q4 » ou « Statistique ; Q1 ; Q2 ; Q3 ; Q4 »
        heads[0:1] = ['periode']
    if quarters and len(body) == len(quarters) + 1 and _canon_header(body[-1][0]) in ('total', 'totaux', 'match'):
        # P1-955 : colonne « Total » à côté des quarts : jamais additionnée avec eux ; différente de leur somme, rien n'est lu
        for j in range(1, len(rows[0])):
            cells = [r[j] if j < len(r) else '' for r in quarters]
            total = body[-1][j] if j < len(body[-1]) else ''
            if total and all(c.isdecimal() for c in [total, *cells]) and (
                    int(total) != sum(map(int, cells)) if len(quarters) >= 4 else int(total) < sum(map(int, cells))):
                return None
        if len(quarters) >= 4:
            body = quarters
        else:  # un quart manque : le total écrit est la seule valeur du match
            rows[0][0], body, heads = 'Remarque', [['', *body[-1][1:]]], ['remarque']
    if len(body) > 1 and 'periode' not in heads + [_canon_header(rows[0][0]).replace('quart', 'periode')]:
        return None  # plusieurs lignes sans dire lesquelles : matchs ? quarts ?
    out = io.StringIO()
    csv.writer(out, delimiter=delimiter, lineterminator='\n').writerows(
        [['Bonnet'] + ['Nom'] * bool(name) + rows[0]] + [[cap] + [name] * bool(name) + r for r in body])
    found = out.getvalue()
    return found if box_score.is_box_score(found) else None


def in_journal(text, label, aliases=None, time_kind=None):
    """Journal d'actions sans colonne joueuse, nommé comme une joueuse -> colonnes « bonnet » et « nom ». Pas si les deux équipes y figurent."""
    from analytics import journal_layout
    cap, name = player_in_name(label, aliases)
    if not cap:
        return text
    table, delimiter = journal_layout._table(text)
    head, kinds = journal_layout._header(table, time_kind) if table else (None, {})
    if head is None or {'joueur', 'nom', 'joueur2'} & set(kinds.values()) or 'type' not in kinds.values():
        return text
    team = next((j for j, k in kinds.items() if k == 'equipe'), None)
    body = [r for r in table[head + 1:] if any(c.strip() for c in r)]
    if team is not None and len({r[team].strip().lower() for r in body if team < len(r)}) != 1:
        return text
    width = max(len(r) for r in table)
    for i, row in enumerate(table):
        if i >= head and any(c.strip() for c in row):
            table[i] = row + [''] * (width - len(row)) + (['bonnet', 'nom'] if i == head else [cap, name])
    return journal_layout._csv(table, delimiter)


_STAT_WORD = {'stat', 'stats', 'statistique', 'statistiques', 'action', 'actions', 'indicateur', 'joueuses', 'joueurs'}
_NOT_A_PLAYER = re.compile(r'\b(?:nous|eux|elles|nos|adversaires?|adv|domicile|exterieur|visiteu\w*|locaux|locales?|home|away|us|them|opponents?|equipe|team|total|totaux|ecart|diff\w*|'
                           r'moy\w*|average|ratio|remarques?|notes?|commentaires?|saison|season|match|quart|periode|mi temps|ot|prolongations?)\b')


def names_in_columns(text, aliases=None):
    """P2-971 : « Statistique ; Ana ; Léa ; Zoé » puis « Buts ; 3 ; 1 ; 0 » : une colonne par joueuse désignée par son PRÉNOM (avec des bonnets, déjà lu) ->
    la 1re case devient « Nom ». None au moindre doute : moins de trois noms, un nom d'équipe, un quart, un total, un chiffre."""
    from analytics.app_bridge import _norm_name, _period_label, short_team_name
    from analytics.box_score import GOALS_SHOTS, STATS, TOTAL_LABELS, _column, _norm
    table, delimiter = _table(text)
    known = set(STATS) - {'minutes'}
    heads = [i for i, row in enumerate(table or []) if _norm(row[0]) in _STAT_WORD and len([c for c in row[1:] if c]) >= 3]
    if not heads or heads[0] > 5:
        return None
    for i, end in zip(heads, heads[1:] + [len(table)]):  # un bloc par équipe
        row = table[i]
        names = [c for c in row[1:] if c and _norm(c) not in TOTAL_LABELS]
        body = [r for r in table[i + 1:end] if len([c for c in r if c]) > 1]
        if len(names) < 3 or len({_norm_name(n) for n in names}) < len(names) or len(body) < 2 or sum(_column(r[0]) in known for r in body) < max(2, len(body) / 2):
            return None
        for n in names:
            key = _norm_name(n)
            if not re.fullmatch(r"[^\W\d_][^\d_%/]*", n) or _column(n) in {*STATS, GOALS_SHOTS} or _NOT_A_PLAYER.search(key) or str(_period_label(n) or '').isdigit() \
                    or key in (aliases or {}) or short_team_name(n, aliases or {}):
                return None
    out = io.StringIO()
    csv.writer(out, delimiter=delimiter, lineterminator='\n').writerows([['Nom'] + r[1:] if i in heads else r for i, r in enumerate(table)])
    return out.getvalue()
