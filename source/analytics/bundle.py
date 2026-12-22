"""Import de PLUSIEURS feuilles qui forment un seul match : onglets d'un classeur et fichiers par mi-temps.

P1-945 : classeur « Joueuses » + « Bilan » ou « Infos » sans onglet d'actions datées : refusé en entier (« Aucun événement valide »).
P0-944 : « MT1.csv » + « MT2.csv » : la 1re mi-temps prise pour le match, ou les quarts 1 et 2 de la 2e mi-temps confondus avec ceux de la 1re (buts
identiques jetés comme doublons)."""
import csv
import io
import re


def half_of(label):
    """('1' ou '2', nom sans la mi-temps) si le nom du fichier ou de l'onglet dit UNE mi-temps, sinon (None, '')."""
    from analytics.app_bridge import _file_stem
    from analytics.team_periods import _HALF
    book, _, sheet = str(label or '').rpartition(' › ')
    stem = re.sub(r'[\s_.\-–—]+', ' ', sheet if book else _file_stem(str(label or '')))
    found = list(_HALF.finditer(stem))
    if len(found) != 1:
        return None, ''
    rest = ' '.join((stem[:found[0].start()] + ' ' + stem[found[0].end():]).split()).lower()
    return ('1' if found[0].group(1) or found[0].group(2) else '2'), f'{book}|{rest}'


def half_pairs(labels):
    """{nom: 1 ou 2} des seules paires complètes (même nom à la mi-temps près, une 1re et une 2e)."""
    groups = {}
    for label in labels:
        half, rest = half_of(label)
        if half:
            groups.setdefault(rest, []).append((half, label))
    return {label: int(half) for items in groups.values() if sorted(h for h, _ in items) == ['1', '2'] for half, label in items}


def _kind(label, text, aliases):
    """'joueuses', 'equipes', 'compte' (actions sans temps), 'actions' (temps présent, ou à déclarer) ou 'annexe'."""
    from analytics import box_score, team_sheet, untimed_journal
    from analytics.app_bridge import _header_map
    from analytics.journal_layout import _header, _table
    if box_score.is_box_score(text):
        return 'joueuses'
    if team_sheet.read_team_sheet(text, aliases) is not None:
        return 'equipes'
    if untimed_journal.with_clock([(label, text)], aliases):
        return 'compte'
    table, _delimiter = _table(text)
    if table and (_header(table)[0] is not None or any({'type', 'issue'} & set(_header_map([c for c in r if c.strip()]).values()) for r in table[:12])):
        return 'actions'
    return 'annexe'


_EXCEL_TEXT = re.compile(r'(?:^|[;,\t])(?:="[^"\n]{0,40}"|"=""[^"\n]{0,40}"""|\'\d)', re.M)


def excel_text_cells(text):
    """P1-983 : cases écrites « ="2" » (export qui force le texte dans Excel) ou « '2 » (apostrophe de saisie Excel) : avant, « doit être un entier »,
    la ligne refusée (buts compris), ou le journal entier (« periode illisible « ="1" » »). Ramenées à leur valeur ; rien d'autre ne change."""
    from analytics.app_bridge import sniff_delimiter
    if not _EXCEL_TEXT.search(text or ''):
        return text
    source = re.sub(r'\r\n?', '\n', text.lstrip('\ufeff'))
    first = next((ln for ln in source.split('\n')[:10] if ln.strip()), '')
    delimiter = sniff_delimiter(first)
    try:
        table = list(csv.reader(io.StringIO(source), delimiter=delimiter))
    except csv.Error:
        return text
    changed = False
    for row in table:
        for j, cell in enumerate(row):
            m = re.fullmatch(r'\s*="([^"]{0,40})"\s*', cell) or re.fullmatch(r"\s*'(\d[\d:.,]{0,12})\s*", cell)
            if m:
                row[j], changed = m.group(1), True
    if not changed:
        return text
    out = io.StringIO()
    csv.writer(out, delimiter=delimiter, lineterminator='\n').writerows(table)
    return out.getvalue()


def unpack(files, aliases=None, said=None, time_kind=None):
    """Classeur à plusieurs onglets SANS onglet d'actions datées -> un fichier par onglet lisible ; les onglets annexes sont dits. Tout autre fichier : inchangé."""
    from analytics.app_bridge import _decode
    from analytics.player_file import names_in_columns, player_in_name
    from analytics.quarter_columns import missing_quarters, split, tidy, unreadable  # P0-969
    from analytics.xlsx_import import is_workbook, xlsx_sheets
    out = []

    def relayed(label, raw_text):
        """[(nom, texte, points à dire)] d'une feuille remise en forme ; [] si elle n'en a pas besoin."""
        original, raw_text = raw_text, excel_text_cells(raw_text)
        text = names_in_columns(raw_text, aliases) or tidy(raw_text)
        found = split(label, text, aliases) or ([(label, text, [])] if text != original else [])
        if not found and said is not None and missing_quarters(label, text, aliases):
            said.append(f"{label} : nombres par quart-temps non lus : quart {', '.join(map(str, missing_quarters(label, text, aliases)))} absent et aucune colonne "
                        "« Total » — ajouter la colonne du quart (vide si non noté) ou « Total »")
        elif not found and said is not None and unreadable(label, text, aliases):
            said.append(f"{label} : nombres par quart-temps non lus : une case n'est ni un nombre ni un temps (7, 7,5 ou 7:30) — la corriger ou la laisser vide")
        return found
    for name, raw in files:
        if not isinstance(raw, (bytes, bytearray)) or not is_workbook(raw):
            parts = relayed(name, _decode(raw)) if isinstance(raw, (bytes, bytearray)) and raw.lstrip()[:1] not in (b'{', b'[', b'<') else []
            out += [(label, text.encode('utf-8')) for label, text, _lines in parts] or [(name, raw)]
            if said is not None:
                said += [line for *_, lines in parts for line in lines]
            continue
        try:
            sheets = [(f'{name} › {n}'[:120], t) for n, t in xlsx_sheets(raw, time_kind) if t.replace(',', '').strip()]
        except ValueError:
            sheets = []
        parts = {label: found for label, t in sheets[:20] if (found := relayed(label, t))}
        named = {label: lines for found in parts.values() for label, _text, lines in found}
        if named:
            sheets = [x for label, t in sheets for x in ([(n, text) for n, text, _lines in parts[label]] if label in parts else [(label, t)])]
        if len(sheets) == 1 and not named and player_in_name(sheets[0][0].split(' › ', 1)[-1], aliases)[0] and not player_in_name(name, aliases)[0]:
            out.append((sheets[0][0], sheets[0][1].encode('utf-8')))  # P2-970 : « stats.xlsx » à un seul onglet « 5 Ana »
            continue
        if len(sheets) == 1 and not named and not re.search(r'[;\t]', sheets[0][1]):  # notes tapées dans une seule colonne : lues comme un texte (P2-936)
            from analytics import free_text
            rows = list(csv.reader(io.StringIO(sheets[0][1])))
            flat = free_text.convert('\n'.join(next(iter(c for c in r if c.strip()), '') for r in rows), aliases) if all(
                sum(bool(c.strip()) for c in r) < 2 for r in rows) else None
            if flat:
                out.append((name, flat.encode('utf-8')))
                continue
        kinds = {label: _kind(label, t, aliases) for label, t in sheets} if named or 1 < len(sheets) <= 20 else {}
        found = set(kinds.values())
        pairs = half_pairs([label for label, k in kinds.items() if k == 'actions'])
        restarts = bool(pairs) and all(set((_quarters(t) or (0, 0, 0, {0: '9'}))[3].values()) <= {'1', '2'} for label, t in sheets if label in pairs)
        if 'actions' in found and not restarts and not any(kinds.get(label) == 'joueuses' for label in named) or not named and (len(kinds) < 2 or found in ({'annexe'}, {'joueuses'}, {'compte'})):
            out.append((name, raw))
            continue
        if said is not None:
            said += [line for lines in named.values() for line in lines]
        out += [(label, t.encode('utf-8')) for label, t in sheets if kinds[label] != 'annexe']
        from analytics.roster_sheet import read as read_roster  # P1-952 : lu à part
        left = [label.split(' › ')[-1] for label, t in sheets if kinds[label] == 'annexe' and read_roster(label, t, aliases) is None]
        if left and said is not None:
            said.append(f"{name} : onglet{'s' if len(left) > 1 else ''} sans statistique lisible, non lu{'s' if len(left) > 1 else ''} : "
                        + ', '.join(f'« {n[:30]} »' for n in left[:8]))
    return out


def _quarters(text):
    """(table, séparateur, colonne du quart, {quarts}) d'un journal à colonne période, sinon None."""
    from analytics.app_bridge import _header_map, _period_label
    from analytics.journal_layout import _table
    table, delimiter = _table(text)
    for i, row in enumerate((table or [])[:12]):
        names = [c for c in row if c.strip()]
        kinds = _header_map(names) if len(names) >= 3 and len(set(names)) == len(names) else {}
        if not {'periode', 'type'} <= set(kinds.values()):
            continue
        col = next(j for j, c in enumerate(row) if kinds.get(c) == 'periode')
        cells = {n: _period_label(r[col].strip()) for n, r in enumerate(table) if n > i and col < len(r) and r[col].strip() and r != row}
        return table, delimiter, col, cells
    return None


def _shift_quarters(found):
    """Texte d'un journal (``_quarters``) dont les quarts 1 et 2 deviennent 3 et 4."""
    table, delimiter, col, cells = found
    for n, quarter in cells.items():
        table[n][col] = str(int(quarter) + 2)
    buf = io.StringIO()
    csv.writer(buf, delimiter=delimiter, lineterminator='\n').writerows(table)
    return buf.getvalue().encode('utf-8')


def join_halves(files, aliases=None, said=None):
    """« MT1 » + « MT2 » : tableaux d'équipes réunis en un seul (somme) ; journaux où la 2e mi-temps recompte ses quarts 1 et 2 : quarts 3 et 4.
    Les feuilles par joueuse sont additionnées par l'import (``box_score.sum_halves``)."""
    from analytics import box_score, team_sheet
    from analytics.app_bridge import _decode
    from analytics.xlsx_import import is_workbook
    texts = {}
    for name, raw in files:
        if isinstance(raw, (bytes, bytearray)) and not is_workbook(raw) and raw.lstrip()[:1] not in (b'{', b'[', b'<'):
            texts[name] = _decode(raw)
    halves = half_pairs(list(texts))
    out, done = [], set()
    for name, raw in files:
        if name in done:
            continue
        if halves.get(name) is None and name in texts and half_of(name)[0] == '2' and not box_score.is_box_score(texts[name]) \
                and team_sheet.read_team_sheet(texts[name], aliases) is None:
            # P1-1082 : 2e mi-temps importée SEULE (« Ajouter » à un codage de la 1re, ou un envoi après l'autre) dont les quarts recommencent à 1 :
            # avant, ses actions étaient fondues dans les quarts 1 et 2 du codage existant (seul un « doublon à 5 s » était parfois signalé). Une
            # 2e mi-temps ne contient jamais le quart 1 : renumérotée comme dans une paire. Quart 2 seul : ambigu (mi-temps numérotées 1 et 2 ?), rien changé.
            two = _quarters(texts[name])
            if two and '1' in set(two[3].values()) and set(two[3].values()) <= {'1', '2'}:
                raw = _shift_quarters(two)
                if said is not None:
                    said.append(f"{name} : 2e mi-temps importée seule dont les quarts commencent à 1 : quarts 1 et 2 lus comme les quarts 3 et 4 du match")
            out.append((name, raw))
            continue
        if halves.get(name) is None or box_score.is_box_score(texts[name]):
            out.append((name, raw))
            continue
        key = half_of(name)[1]
        first, second = sorted((n for n in halves if half_of(n)[1] == key), key=halves.get)
        if all(team_sheet.read_team_sheet(texts[n], aliases) is not None for n in (first, second)):
            joined = f'1re mi-temps\n{texts[first].strip()}\n2e mi-temps\n{texts[second].strip()}\n'
            if team_sheet.read_team_sheet(joined, aliases) is not None:
                out.append((f'{first} + {second}'[:120], joined.encode('utf-8')))
                done |= {first, second}
                continue
        if name == second:
            one, two = _quarters(texts[first]), _quarters(texts[second])
            if one and two and set(two[3].values()) and set(one[3].values()) | set(two[3].values()) <= {'1', '2'}:
                raw = _shift_quarters(two)
                if said is not None:
                    said.append(f"{second} : 2e mi-temps dont les quarts recommencent à 1 : quarts 1 et 2 lus comme les quarts 3 et 4 du match")
        out.append((name, raw))
    return out


def quarters_by_name(labels):
    """{nom: quart} si au moins deux noms (« Q1.csv », onglets « Q1 », « Q2 »…) donnent des quarts tous différents ; sinon {}."""
    from analytics.app_bridge import period_from_name
    found = {label: int(period_from_name(label)) for label in labels if period_from_name(label)}
    return found if len(set(found.values())) == len(found) >= 2 else {}


def missing_results(files):
    """P1-954 : une phrase par onglet dont des formules n'ont pas de résultat enregistré."""
    from analytics.xlsx_import import formulas_without_value
    return [f"{name} › {sheet} : {len(cells)} formule{'s' if len(cells) > 1 else ''} sans résultat enregistré ({', '.join(cells[:6])}{'…' if len(cells) > 6 else ''}) : "
            "cases lues comme vides, jamais comme 0 — ouvrir le classeur dans un tableur, l'enregistrer, puis réimporter"
            for name, raw in files if isinstance(raw, (bytes, bytearray)) for sheet, cells in formulas_without_value(raw)]


def prepare(files, aliases=None, said=None, time_kind=None):
    return join_halves(unpack(files, aliases, said, time_kind), aliases, said)
