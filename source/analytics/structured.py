"""P1-927 : exports JSON / XML RANGÉS (équipes > joueuses, quarts > actions, un objet par équipe, score par quart, JSON ligne à ligne).

Avant : « JSON sans liste d'actions », « JSON ambigu » ou « colonnes obligatoires absentes » : fichier entier refusé. Appelé SEULEMENT quand la lecture
habituelle ne garde aucune ligne. Rien n'est deviné : chaque valeur est recopiée avec l'équipe et le quart de l'objet qui la contient ; l'import
applique ensuite ses contrôles habituels (équipes, bonnets, buts > tirs…)."""
import csv
import io
import json
import re

_TEAM_KEYS = ('team', 'team_name', 'equipe', 'club', 'squadra', 'equipo', 'mannschaft')
_NAMES = ('name', 'nom', 'title', 'nombre', 'nome')
_CAPS = ('number', 'cap', 'cap_number', 'capnumber', 'jersey', 'jersey_number', 'shirt_number', 'bonnet', 'numero', 'num', 'player_number', 'no', 'nr', 'dorsal')
_PLAYERS = ('player', 'joueuse', 'joueur', 'athlete', 'person')
_TYPES = ('type', 'event', 'event_type', 'action', 'evenement', 'action_type')
_PERIODS = ('period', 'periods', 'quarter', 'quarters', 'periode', 'periodes', 'quart', 'quarts', 'quart_temps')
_SIDES = {'home': 'home', 'domicile': 'home', 'recevant': 'home', 'home_team': 'home', 'local': 'home',
          'away': 'away', 'exterieur': 'away', 'visiteur': 'away', 'away_team': 'away', 'visitor': 'away', 'visiting': 'away'}
_MAX_NODES = 60_000


def _key(name):
    from analytics.app_bridge import _norm_name
    name = re.sub(r'(?<=[a-z0-9])(?=[A-Z])', '_', str(name))  # shotsOnTarget -> shots_On_Target
    return re.sub(r'[\s\-.]+', '_', _norm_name(name)).strip('_')


def _scalar(v):
    return v is not None and not isinstance(v, (dict, list)) and str(v).strip() != ''


def _xml(node):
    """Élément XML -> même forme qu'un objet JSON (attributs, enfants ; enfants répétés = liste)."""
    from analytics.timeline_xml import _local
    out = {_local(k): v for k, v in node.attrib.items()}
    for child in node:
        value = _xml(child) if len(child) or child.attrib else (child.text or '').strip()
        name = _local(child.tag)
        if name in out:
            out[name] = (out[name] if isinstance(out[name], list) else [out[name]]) + [value]
        else:
            out[name] = value
    return out


def _load(raw):
    from analytics.app_bridge import _decode
    from analytics.json_events import is_json_events, load_json
    from analytics.timeline_xml import ET, _FORBIDDEN
    data = raw if isinstance(raw, (bytes, bytearray)) else str(raw or '').encode('utf-8')
    if is_json_events(data):
        text = _decode(bytes(data)).lstrip('\ufeff')
        try:
            return load_json(text)
        except (ValueError, RecursionError):
            lines = [ln for ln in text.splitlines() if ln.strip()]
            return [load_json(ln) for ln in lines] if len(lines) > 1 else None
    if data.lstrip(b'\xef\xbb\xbf \t\r\n')[:1] == b'<' and b'\x00' not in data and not _FORBIDDEN.search(data):
        root = ET.fromstring(bytes(data).lstrip(b'\xef\xbb\xbf \t\r\n'))
        return _xml(root) if re.fullmatch(r'(?i)(?!html).*', root.tag.rsplit('}', 1)[-1]) else None
    return None


def _team_word(value):
    """Nom d'équipe d'une valeur : texte, ou objet portant un nom."""
    if isinstance(value, dict):
        value = next((v for k, v in value.items() if _key(k) in _NAMES + _TEAM_KEYS and _scalar(v)), None)
    return str(value).strip() if _scalar(value) and not isinstance(value, (int, float, bool)) else ''


class _Reader:
    def __init__(self, aliases):
        self.aliases, self.events, self.players, self.teams, self.nodes, self.names = aliases or {}, [], [], [], 0, {}

    def side(self, key):
        """Équipe désignée par une CLÉ : « Granville », « home » (son nom s'il est écrit dans le fichier)."""
        from analytics.team_layout import side
        if key in _SIDES:
            return self.names.get(_SIDES[key], _SIDES[key])
        return key if key and len(key) > 1 and side(key.replace('_', ' '), self.aliases) else ''

    def walk(self, node, key='', team='', period=''):
        self.nodes += 1
        if self.nodes > _MAX_NODES:
            raise ValueError('fichier trop volumineux')
        if isinstance(node, list):
            for n, child in enumerate(node, start=1):
                self.walk(child, key, team, period)
            return
        if not isinstance(node, dict):
            return
        keys = {_key(k): v for k, v in node.items()}
        for k, v in keys.items():  # noms de « home » / « away » écrits à ce niveau
            if k in _SIDES and _team_word(v):
                self.names.setdefault(_SIDES[k], _team_word(v))
        nested = [k for k, v in node.items() if isinstance(v, (list, dict))]
        team = self.side(key) or team
        own = next((_team_word(keys[k]) for k in _TEAM_KEYS if _team_word(keys.get(k))), '')
        if key in _PERIODS or re.fullmatch(r'(?:q|p|period|quarter|quart|periode)_?\d', key):
            number = next((keys[k] for k in ('number', 'period', 'quarter', 'periode', 'quart', 'numero', 'no', 'id', 'name') if _scalar(keys.get(k))), None)
            period = str(number) if number is not None else re.sub(r'\D', '', key) or period
        kind = next((keys[k] for k in _TYPES if _scalar(keys.get(k))), None)
        person = any(_scalar(keys.get(k)) for k in _CAPS + _PLAYERS) or any(isinstance(keys.get(k), dict) for k in _PLAYERS) \
            or 'first_name' in keys or 'last_name' in keys
        stats = self.stats(node)
        if kind is not None and not any(isinstance(v, list) and any(isinstance(x, dict) for x in v) for v in keys.values()):
            item = dict(node)
            if team and not own:
                item['team'] = team
            if period and not any(_scalar(keys.get(k)) for k in _PERIODS):
                item['period'] = period
            self.events.append(item)
            return
        if person and stats:
            self.players.append({**({'periode': period} if period else {}), 'equipe': own or team, **self.identity(keys), **stats})
            return
        named = own or (next((_team_word(keys[k]) for k in _NAMES if _team_word(keys.get(k))), '')
                        if key in ('team', 'teams', 'equipe', 'equipes', 'clubs', 'club') or key in _SIDES or team else '') or team
        children = [k for k in nested if any(isinstance(x, (dict, list)) for x in (node[k] if isinstance(node[k], list) else [node[k]]))]
        if named and stats and len(stats) >= 1:
            self.teams.append({**({'periode': period} if period else {}), 'equipe': named, **stats})
        for k in children:
            if _key(k) not in ('stats', 'statistics', 'statistiques', 'totals', 'totaux'):
                self.walk(node[k], _key(k), named, period)

    @staticmethod
    def identity(keys):
        inner = next((keys[k] for k in _PLAYERS if isinstance(keys.get(k), dict)), None)
        source = {**keys, **({_key(k): v for k, v in inner.items()} if inner else {})}
        cap = next((str(source[k]).strip().lstrip('#') for k in _CAPS if _scalar(source.get(k))), '')
        name = next((str(source[k]).strip() for k in _NAMES + ('player_name', 'full_name', 'nom_complet') if _scalar(source.get(k))), '')
        if not name:
            name = ' '.join(str(source[k]).strip() for k in ('first_name', 'firstname', 'prenom', 'last_name', 'lastname') if _scalar(source.get(k)))
        plain = next((str(source[k]).strip() for k in _PLAYERS if _scalar(source.get(k))), '')
        if plain:
            cap, name = (plain, name) if plain.isdecimal() and not cap else (cap, name or (plain if not plain.isdecimal() else ''))
        return {'bonnet': cap, 'nom': name}

    @staticmethod
    def stats(node):
        """Nombres entiers dont le nom est une statistique connue (à ce niveau, ou dans « stats »)."""
        from analytics.box_score import STATS, _column
        out = {}
        for k, v in node.items():
            if isinstance(v, dict) and _key(k) in ('stats', 'statistics', 'statistiques', 'totals', 'totaux'):
                out.update(_Reader.stats(v))
            elif _scalar(v) and not isinstance(v, bool) and _column(_key(k).replace('_', ' ')) in STATS and re.fullmatch(r'\d{1,3}(?:\.0)?', str(v).strip()):
                out[_column(_key(k).replace('_', ' '))] = str(v).strip().removesuffix('.0')
        return out


def _score_by_quarter(doc, names):
    """« quarters: [{home: 2, away: 1}, …] » -> tableau « Quart ; équipe ; équipe » (lu ou refusé par ``team_periods``)."""
    if not isinstance(doc, dict):
        return ''
    for k, v in doc.items():
        if _key(k) in _PERIODS + ('scores', 'score_by_quarter', 'score_by_period') and isinstance(v, list) and len(v) >= 4 and all(isinstance(x, dict) for x in v):
            rows = [{_SIDES[_key(a)]: str(b) for a, b in x.items() if _key(a) in _SIDES and _scalar(b)} for x in v]
            if all(set(r) == {'home', 'away'} for r in rows):
                total = {_SIDES[_key(a)]: str(b) for a, b in (doc.get('total') or doc.get('final') or doc.get('score') or {}).items()
                         if _key(a) in _SIDES} if isinstance(doc.get('total') or doc.get('final') or doc.get('score'), dict) else {}
                lines = [['Quart', names.get('home', 'home'), names.get('away', 'away')]]
                lines += [[str(n), r['home'], r['away']] for n, r in enumerate(rows, start=1)]
                return _csv(lines + ([['Total', total['home'], total['away']]] if len(total) == 2 else []))
        elif isinstance(v, dict):
            found = _score_by_quarter(v, names)
            if found:
                return found
    return ''


def _csv(rows):
    out = io.StringIO()
    csv.writer(out, delimiter=';', lineterminator='\n').writerows(rows)
    return out.getvalue()


def _table(records):
    heads = list(dict.fromkeys(k for r in records for k in r))
    return _csv([heads] + [[r.get(h, '') for h in heads] for r in records])


def convert(raw, aliases=None):
    """Contenu JSON / XML rangé -> contenu plat (liste JSON d'actions, ou CSV de totaux), ou None."""
    try:
        doc = _load(raw)
        if not isinstance(doc, (dict, list)):
            return None
        reader = _Reader(aliases)
        reader.walk(doc)
    except Exception:  # fichier abîmé, trop profond ou trop gros : l'import garde son refus habituel
        return None
    if reader.events:
        return json.dumps(reader.events, ensure_ascii=False)
    if reader.players:
        return _table(reader.players)
    score = _score_by_quarter(doc, reader.names)
    if score:
        return score
    if len(reader.teams) >= 2:
        return _table(reader.teams)
    return None


def flatten_unread(files, aliases=None):
    """[(nom, contenu)] : les fichiers JSON / XML dont la lecture habituelle ne garde AUCUNE action sont remplacés par leur version à plat."""
    from analytics.app_bridge import merge_csv_files
    out = []
    for name, raw in files:
        head = bytes(raw[:64]).lstrip(b'\xef\xbb\xbf\xff\xfe\x00 \t\r\n')[:1] if isinstance(raw, (bytes, bytearray)) else b''
        if head in (b'{', b'[', b'<') and str(name).lower().endswith(('.json', '.xml')):
            try:
                kept = merge_csv_files([(name, raw)], aliases=aliases, file_team='A')[1]
            except ValueError:
                kept = []
            flat = None if kept else convert(raw, aliases)
            raw = flat.encode('utf-8') if flat else raw
        elif isinstance(raw, (bytes, bytearray)) and len(raw) < 60_000 and str(name).lower().endswith(('.txt', '.csv', '.tsv')):
            from analytics import free_text  # P2-936 : notes de téléphone, sans tableau
            from analytics.app_bridge import _decode
            try:
                flat = free_text.convert(_decode(raw), aliases)
            except (ValueError, UnicodeError):
                flat = None
            raw = flat.encode('utf-8') if flat else raw
        out.append((name, raw))
    return out
