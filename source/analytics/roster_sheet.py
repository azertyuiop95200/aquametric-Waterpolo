"""P1-952 : feuille d'EFFECTIF (bonnet + nom, sans aucune statistique) importée à côté des statistiques : fichier « effectif.csv » ou onglet « Effectif ».

Avant : « feuille ignorée » (ou fichier rejeté), et un rapport limité à « #5 » alors que l'utilisateur avait donné les noms. Les noms servent seulement
à nommer des joueuses déjà présentes dans les statistiques : aucune joueuse n'est ajoutée, aucun chiffre n'est créé. L'équipe doit être dite (colonne, titre,
nom du fichier ou de l'onglet, équipe déclarée), jamais devinée."""
import csv
import io
import re

MAX_CAP = 99
UNNAMED = 'la feuille ne dit pas de quelle statistique il s\'agit'


def _cap(cell):
    m = re.fullmatch(r'#?\s*0*(\d{1,2})(?:\.0+)?', str(cell or '').strip())
    return str(int(m.group(1))) if m and 1 <= int(m.group(1)) <= MAX_CAP else ''


_FILLERS = re.compile(r"\b(?:effectifs?|compositions?|compos?|rosters?|squad|line ?up|liste|feuille|joueu(?:se|r)s|equipe|bonnets|noms|de|du|des|la|le|les|d|l)\b")


def _team(value, aliases):
    """Équipe d'un titre, d'un fichier ou d'un onglet : « Granville », « Effectif Granville », « Liste des joueuses de Cherbourg » ; None sinon."""
    from analytics.app_bridge import _norm_name
    from analytics.box_score import _cells_team
    plain = ' '.join(_FILLERS.sub(' ', re.sub(r"[_'’:\-–—]+", ' ', _norm_name(value))).split())
    return _cells_team([value], aliases) or (_cells_team([plain], aliases) if plain else None)


def _name(cell):
    text = ' '.join(re.sub(r'\((?:c|cap|capitaine|g|gb|gk|gardienne?)\.?\)', ' ', str(cell or ''), flags=re.I).split())[:60]
    return text if len(text) > 1 and any(c.isalpha() for c in text) and not re.search(r'\d', text) else ''


def _roles(cells):
    """{'cap', 'nom', 'prenom', 'equipe': indice} d'un en-tête d'effectif, None sinon (statistique, action ou temps présents : ce n'en est pas un)."""
    from analytics.app_bridge import _header_map, first_last_name_columns
    from analytics.box_score import ROW_STATS, _box_header, _norm
    if sum(bool(c.strip()) for c in cells) < 2:
        return None
    header = _box_header(cells)
    if set(header) & (set(ROW_STATS) | {'buts_tirs'}) or {'type', 'periode', 'chrono', 'video_s', '_ecoule', 'issue'} & set(
            _header_map([c for c in cells if c.strip()]).values()):
        return None
    if header.count('joueur') != 1:
        return None
    found = {'cap': header.index('joueur')}
    pair = first_last_name_columns({i: _norm(c) for i, c in enumerate(cells) if c.strip()})
    if pair:
        found['prenom'], found['nom'] = pair
    elif header.count('nom') == 1:
        found['nom'] = header.index('nom')
    else:
        return None
    if header.count('equipe') == 1:
        found['equipe'] = header.index('equipe')
    return found


def _tables(rows):
    """[(1re colonne, dernière colonne + 1)] : deux effectifs côte à côte (même en-tête répété) ou un seul."""
    first = next((i for i, c in enumerate(rows) if c.strip()), 0)
    again = [i for i, c in enumerate(rows) if c.strip() and c.strip().lower() == rows[first].strip().lower()]
    return [(a, b) for a, b in zip(again, again[1:] + [len(rows)])]


def read(label, text, aliases=None, file_team=None):
    """{(équipe, bonnet): nom} et [points à dire] ; ``None`` si la feuille n'est pas un effectif."""
    from analytics.app_bridge import _file_stem, join_first_last, sniff_delimiter, team_for, team_from_name, type_from_name
    from analytics.box_score import _label_team, _name_team, is_box_score
    text = (text or '').lstrip('\ufeff')
    plain = [re.sub(r'^\s*#?(\d{1,2})\s*(?:[.):\-–]\s*|\s)(?=[^\W\d])', r'\1;', ln) if not re.search(r'[;,\t|\d].*[;,\t|\d]', ln[2:]) else ln
             for ln in text.splitlines()]
    if sum(bool(ln.strip()) for ln in plain) > 1 and not re.search(r'[;,\t|]', text):  # note de téléphone : « 5 Ana Martin »
        text = '\n'.join(plain)
    line = next((ln for ln in text.splitlines() if len(ln.split(sniff_delimiter(ln))) > 1), '')
    if not line or is_box_score(text) or type_from_name(label):  # « buts.csv » (bonnet, nom) : la liste des buteuses, pas un effectif
        return None
    from analytics import quarter_columns
    text = quarter_columns.tidy(text)
    if is_box_score(text) or quarter_columns.split(label, text, aliases):  # P0-969 : « Exclusions » au-dessus de « Bonnet ; Nom ; Q1 ; … » : une statistique
        return None
    try:
        table = list(csv.reader(io.StringIO(text), delimiter=sniff_delimiter(line)))
    except csv.Error:
        return None
    sheet_team = team_from_name(label, aliases) or _name_team(label, aliases) or _team(_file_stem(label), aliases)
    names, clash, no_team, blocks, seen_header = {}, set(), 0, [], False
    listed = set()
    titles = {}  # colonne -> équipe du dernier titre
    for row in table:
        cells = [c.strip() for c in row]
        filled = [i for i, c in enumerate(cells) if c]
        if not filled:
            continue
        spans = _tables(cells)
        roles = [_roles([c if a <= i < b else '' for i, c in enumerate(cells)][:b]) for a, b in spans]
        if roles and all(roles):
            blocks = [(a, b, r, next((t for col, t in sorted(titles.items(), reverse=True) if a <= col < b), None)
                       or (next(iter(titles.values())) if len(spans) == 1 and len(titles) == 1 else None)) for (a, b), r in zip(spans, roles)]
            titles, seen_header = {}, True
            continue
        found = {i: _team(cells[i], aliases) for i in filled}
        if all(found.values()) and len(filled) <= 2:
            titles = found
            if len(filled) == 1 and len(blocks) == 1:
                blocks = [(*blocks[0][:3], found[filled[0]])]
            continue
        if not blocks:
            if not seen_header and len(filled) == 2 and _cap(cells[filled[0]]) and _name(cells[filled[1]]):
                # sans en-tête : « 5 ; Ana Martin » sous le nom de l'équipe, ou dans l'onglet de l'équipe
                team = next(iter(titles.values())) if len(titles) == 1 else sheet_team or team_for(file_team, label)
                if team is None:
                    return None
                entries = [(team, _cap(cells[filled[0]]), _name(cells[filled[1]]))]
            elif seen_header or len(filled) > 1:
                return None  # autre chose qu'un effectif : l'import l'explique comme avant
            else:
                continue
        else:
            entries = []
            for a, b, role, title in blocks:
                def cell(key):
                    return cells[role[key]] if key in role and role[key] < len(cells) else ''
                cap, name = _cap(cell('cap')), _name(join_first_last(cell('prenom'), cell('nom')) if 'prenom' in role else cell('nom'))
                if cap and name:
                    team = _label_team(cell('equipe'), aliases) if 'equipe' in role else title or (sheet_team or team_for(file_team, label) if len(blocks) == 1 else None)
                    entries.append((team, cap, name))
        for team, cap, name in entries:
            if (team, cap, name) in listed:
                return None  # la même joueuse deux fois : une liste d'actions (buteuses…), pas un effectif
            listed.add((team, cap, name))
            if team not in ('A', 'B'):
                no_team += 1
            elif names.setdefault((team, cap), name) != name:
                clash.add((team, cap))
    if not names and not no_team:
        return None
    for key in clash:
        names.pop(key, None)
    said = []
    numbers = quarter_columns.unnamed(text)
    missing = quarter_columns.missing_quarters(label, text, aliases) if numbers else []
    if missing:  # P1-977 : la statistique EST dite (nom du fichier, de l'onglet ou titre) : la vraie raison
        said.append(f"colonnes {', '.join(f'« {c} »' for c in numbers[:7])} : nombres par quart-temps non lus : quart {', '.join(map(str, missing))} absent et "
                    "aucune colonne « Total » — ajouter la colonne du quart (vide si non noté) ou « Total »")
    elif numbers and quarter_columns.unreadable(label, text, aliases):
        said.append(f"colonnes {', '.join(f'« {c} »' for c in numbers[:7])} : nombres par quart-temps non lus : une case n'est ni un nombre ni un temps "
                    "(7, 7,5 ou 7:30) — la corriger ou la laisser vide")
    elif numbers and quarter_columns.playing_time(label, text, aliases):
        said.append(f"colonnes {', '.join(f'« {c} »' for c in numbers[:7])} : temps de jeu par quart-temps seul, non lu — l'écrire dans la feuille des "
                    "statistiques, en colonnes « Temps de jeu Q1 » … « Temps de jeu Q4 » (additionnées) ou « Temps de jeu »")
    elif numbers:
        said.append(f"colonnes {', '.join(f'« {c} »' for c in numbers[:7])} : nombres non lus, {UNNAMED} — écrire « Buts », « Tirs » ou « Exclusions »… "
                    "au-dessus du tableau, ou nommer ainsi le fichier ou l'onglet")
    if clash:
        said.append('bonnets portés par deux noms, non lus : ' + ', '.join(f'{c} (équipe {t})' for t, c in sorted(clash)[:8]))
    if no_team:
        said.append(f"{no_team} nom{'s' if no_team > 1 else ''} sans équipe connue, non utilisé{'s' if no_team > 1 else ''} : ajouter une colonne "
                    "équipe, un titre avec le nom de l'équipe, ou nommer le fichier ou l'onglet comme elle")
    return names, said


def collect(files, aliases=None, said=None, file_team=None):
    """(fichiers restants, {(équipe, bonnet): nom}, nombre d'effectifs lus). Un fichier d'effectif seul est retiré ; un onglet d'effectif reste dans son
    classeur (il y est reconnu par ``read``)."""
    from analytics.app_bridge import _decode
    from analytics.xlsx_import import is_workbook, xlsx_sheets
    out, names, count = [], {}, 0
    for name, raw in files:
        if not isinstance(raw, (bytes, bytearray)) or raw.lstrip()[:1] in (b'{', b'[', b'<'):
            out.append((name, raw))
            continue
        book = is_workbook(raw)
        try:
            sheets = xlsx_sheets(raw) if book else [(None, _decode(raw))]
        except ValueError:
            out.append((name, raw))
            continue
        found = [(f'{name} › {n}' if n and len(sheets) > 1 else name, read(f'{name} › {n}' if n else name, t, aliases, file_team))
                 for n, t in sheets if t.replace(',', '').strip()]
        for label, result in found:
            if result is None:
                continue
            count += 1
            for key, value in result[0].items():
                known = names.setdefault(key, value)
                if known != value and said is not None:
                    said.append(f'{label} : bonnet {key[1]} (équipe {key[0]}) nommé « {known} » puis « {value} » — premier nom gardé, à vérifier')
            if said is not None:
                said += [f'{label} : effectif, {len(result[0])} nom{"s" if len(result[0]) > 1 else ""} lu{"s" if len(result[0]) > 1 else ""}, utilisé'
                         f'{"s" if len(result[0]) > 1 else ""} seulement pour nommer les joueuses des statistiques'] if result[0] else []
                said += [f'{label} : {line}' for line in result[1]]
        if not found or any(result is None for _, result in found):
            out.append((name, raw))
    return out, names, count


def name_rows(rows, names):
    """Nom ajouté aux lignes (feuille par joueuse) désignées par leur seul bonnet ; un nom déjà écrit n'est jamais remplacé."""
    for row in rows:
        if not str(row.get('nom') or '').strip() and (row.get('equipe'), str(row.get('joueur') or '')) in names:
            row['nom'] = names[row['equipe'], str(row['joueur'])]
    return rows


def names_of_box_rows(rows):
    """P2-1081 : {(équipe, bonnet): nom} écrits dans une feuille de totaux par joueuse (lignes nommées par bonnet seulement)."""
    out = {}
    for row in rows or ():
        team, cap, name = str(row.get('equipe') or '').upper(), str(row.get('joueur') or '').strip(), ' '.join(str(row.get('nom') or '').split())
        if team in ('A', 'B') and cap.isdecimal() and name:
            out.setdefault((team, cap), name)
    return out


def name_coding_csv(text, names):
    """P2-1081 : noms de l'effectif ajoutés aux lignes d'un codage enregistré (format de ``app_bridge.rows_to_csv``) : tireuse / auteure,
    gardienne adverse d'un tir, 2e joueuse (même équipe pour une passe ou un tir, équipe adverse pour une exclusion ou un penalty provoqués).
    Un nom déjà écrit n'est jamais remplacé. Renvoie le texte (inchangé si rien à nommer)."""
    if not text or not names:
        return text
    rows = list(csv.DictReader(io.StringIO(text)))
    if not rows:
        return text
    fields = list(rows[0].keys())
    changed = False
    other = {'A': 'B', 'B': 'A'}
    for row in rows:
        team = str(row.get('equipe') or '').upper()
        if team not in other:
            continue
        kind = row.get('type')
        mate = team if kind in ('tir', 'passe') else other[team] if kind in ('exclusion', 'penalty_concede') else None
        for field, name_field, side in (('joueur', 'nom', team), ('gardienne', 'nom_gardienne', other[team] if kind == 'tir' else None),
                                        ('joueur2', 'nom_joueur2', mate)):
            cap = str(row.get(field) or '').strip()
            if side and cap and not str(row.get(name_field) or '').strip() and (side, cap) in names:
                row[name_field] = names[side, cap]
                if name_field not in fields:
                    fields.append(name_field)
                changed = True
    if not changed:
        return text
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=fields, extrasaction='ignore', lineterminator='\n')
    w.writeheader()
    for row in rows:
        w.writerow({f: row.get(f) or '' for f in fields})
    return buf.getvalue()
