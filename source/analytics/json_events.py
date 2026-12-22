"""Lecture d'exports JSON d'événements (P2-140 : outils de codage qui exportent en JSON plutôt qu'en CSV).

Pur Python. Formes lues : une liste d'objets (``[{...}, {...}]``) ou un objet qui contient UNE liste d'objets
(clé « events », « actions », « data »…, ou la seule liste d'objets du document). Chaque objet devient une ligne
CSV dont les colonnes sont ses clés ; la ligne passe ensuite par la même lecture que les CSV (synonymes
d'en-têtes et de vocabulaire, validation, rejets listés) : rien n'est deviné ici.

- un sous-objet est aplati d'un niveau (``{"team": {"name": "Lyon"}}`` -> colonne « team name ») ;
- une liste de valeurs simples à un seul élément est lue comme cette valeur ; à plusieurs éléments, l'objet est
  rejeté et listé (deux joueuses, deux issues : jamais choisi) ;
- un objet sans aucune valeur simple est ignoré (métadonnées) ;
- P2-142 : drapeaux booléens de situation (« powerPlay: true », « isCounterAttack: true », « manDown: true ») lus
  comme la colonne situation quand l'action n'en porte pas ; deux drapeaux vrais de situations différentes, ou un
  drapeau qui contredit la situation écrite (« even » + « powerPlay: true »), rejettent l'action (jamais choisi).
  Un drapeau faux ne dit rien (la situation reste celle du fichier ou de la possession).
- P2-146 : les mêmes drapeaux rangés dans un sous-objet (« context: {powerPlay: true} », « flags: {isCounterAttack:
  true} ») sont lus de la même façon (mêmes refus en cas de contradiction).
- P2-147 : une liste d'étiquettes libres (« tags: [Shot, Goal, 6v5] ») est rangée dans les colonnes type / issue /
  situation SEULEMENT si chaque étiquette est un mot connu du vocabulaire et qu'une seule répartition est possible
  (une étiquette par colonne, colonne déjà écrite dans l'objet exclue, type obligatoire s'il manque). Sinon l'action
  reste rejetée et listée : une étiquette inconnue ou deux lectures possibles ne sont jamais tranchées.
"""
import csv
import io
import json

from analytics.csv_safe import load_json

MAX_EVENTS = 5000
_NAME_KEYS = ('name', 'nom', 'label', 'value', 'valeur')
# Drapeaux booléens -> situation du codage (forme compacte : minuscules, lettres seules, préfixe « is » retiré).
# « penalty: true » (P2-143) : repris SEULEMENT sur un tir / but (tir de penalty, prioritaire sur un drapeau d'effectif :
# un penalty tiré en supériorité est un tir de penalty) ; sur une faute ou une exclusion (penalty provoqué ou concédé ?)
# il n'est pas lu et la colonne reste listée ignorée.
PENALTY_FLAGS = ('penalty', 'penaltyshot', 'fivemeter', 'fivemeters', 'fivemetre', 'fivemetres', 'penalti', 'rigore')
FLAG_SITUATIONS = {
    **{k: 'superiorite' for k in ('powerplay', 'manup', 'extraman', 'superiority', 'superiorite', 'manadvantage')},
    **{k: 'inferiorite' for k in ('penaltykill', 'mandown', 'shorthanded', 'inferiority', 'inferiorite')},
    **{k: 'contre_attaque' for k in ('counterattack', 'fastbreak', 'contreattaque', 'counter')},
    # P1-752 : tir de la séance de tirs au but (« shootout: true ») : avant, colonne non lue et le but compté dans le score
    # du match. Prioritaire sur « penalty: true » (un tir au but est un penalty de la séance).
    **{k: 'tirs_au_but' for k in ('shootout', 'penaltyshootout', 'tirsaubut', 'seancedetirsaubut', 'shootoutshot')},
}
_EVEN_SITUATIONS = ('jeu_place', 'superiorite', 'inferiorite', 'contre_attaque', 'tirs_au_but')
TAG_KEYS = ('tags', 'tag', 'labels', 'etiquettes', 'étiquettes', 'descriptors', 'qualifiers', 'codes', 'keywords')
_TAG_GROUPS = ('type', 'issue', 'situation')
_LIST_KEYS = ('events', 'actions', 'evenements', 'événements', 'instances', 'data', 'rows', 'items', 'records')


def is_json_events(raw) -> bool:
    """Vrai pour un document qui commence (après BOM / blancs) par « [ » ou « { »."""
    head = raw[:64] if isinstance(raw, (bytes, bytearray)) else str(raw)[:64].encode('utf-8', 'ignore')
    if head[:2] in (b'\xff\xfe', b'\xfe\xff'):  # P2-436 : JSON en UTF-16 (PowerShell « Out-File », Bloc-notes)
        head = head.decode('utf-16', 'ignore').encode('utf-8', 'ignore')
    head = head.lstrip(b'\xef\xbb\xbf').lstrip()
    return head[:1] in (b'[', b'{')


def _scalar(value):
    if value is None or value != value:  # P1-821 : NaN écrit par Python (json.dumps, pandas) = donnée absente
        return ''
    if isinstance(value, bool):
        return 'oui' if value else 'non'
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _find_list(doc):
    if isinstance(doc, list):
        return doc
    if not isinstance(doc, dict):
        raise ValueError('JSON sans liste d\'actions')
    lower = {str(k).strip().lower(): v for k, v in doc.items()}
    for key in _LIST_KEYS:
        value = lower.get(key)
        if isinstance(value, list) and any(isinstance(x, dict) for x in value):
            return value
    lists = [v for v in doc.values() if isinstance(v, list) and any(isinstance(x, dict) for x in v)]
    if len(lists) == 1:
        return lists[0]
    if not lists:
        raise ValueError("JSON sans liste d'actions (attendu : une liste d'objets, ou une clé « events »)")
    raise ValueError("JSON ambigu : plusieurs listes d'objets — garder une seule liste « events » par fichier")


def _flatten(item):
    """Objet -> (colonnes, clé en conflit ou None)."""
    out = {}
    clash = None
    item = _expand_role_lists(item)
    for key, value in item.items():
        key = str(key).strip()
        if isinstance(value, list):
            # P1-230 : liste d'objets. Avant : ignorée sans le dire (« player: [{number: 7}] » -> tir sans joueuse, et
            # la colonne n'était même pas listée « non lue »). Un seul objet (et rien d'autre) = cet objet, comme une
            # liste d'une seule valeur ; plusieurs objets : jamais choisi, colonne listée non lue (« player [2 objets] »).
            objects = [v for v in value if isinstance(v, dict) and v]
            if objects and len(objects) == len([v for v in value if v not in (None, '', [], {})]):
                if len(objects) == 1:
                    value = objects[0]
                else:
                    out[f'{key} [{len(objects)} objets]'] = 'non lu'
                    continue
        if isinstance(value, dict):
            # {"team": {"name": "Lyon", "id": 3}} -> « team » = Lyon (le nom porte le sens), « team id » = 3.
            named = next((k for k in value if str(k).strip().lower() in _NAME_KEYS), None)
            pairs = [(key if k == named else f'{key} {k}'.strip(), v) for k, v in value.items()]
        else:
            pairs = [(key, value)]
        pairs = _player_second_level(key, pairs, item)
        for name, val in pairs:
            if isinstance(val, dict):
                # deuxième niveau : pas lu. P2-757 : listé non lu (avant, perdu sans le dire : « assist: {player:
                # {number: 8}} » -> passe décisive perdue, aucune mention).
                if any(v not in (None, '', [], {}) for v in val.values()):
                    out[f'{name} [objet]'] = 'non lu'
                continue
            if isinstance(val, list):
                simple = [_scalar(v) for v in val if not isinstance(v, (dict, list)) and _scalar(v)]
                simple = list(dict.fromkeys(simple))
                if len(simple) == 1 and name.strip().lower() in TAG_KEYS:
                    # P2-748 : liste d'étiquettes à UN élément (« tags: [Shot], result: goal ») : avant, lue comme une
                    # colonne « tags » non lue et l'action rejetée « type absent ». Rangée comme les listes plus longues.
                    out[(_TAG_MARK, name)] = simple
                    continue
                if len(simple) > 1:
                    if name.strip().lower() in TAG_KEYS:
                        out[(_TAG_MARK, name)] = simple   # réparti plus bas (P2-147), sinon rejeté
                    elif _player_role(name) and len(simple) == 2:
                        # P1-762 : deux joueuses dans une colonne joueuse / passeuse / gardienne (« player: [7, 8] »,
                        # « assist: ["Dupont", "Martin"] ») : avant, l'action entière rejetée (but perdu du score pour une
                        # passeuse ambiguë). Jointes « 7 / 8 » : l'import garde l'action et n'attribue la case à personne
                        # (P1-758 / P1-761), jamais tranché.
                        out[name] = ' / '.join(simple)
                    elif _stat_role(name):
                        clash = clash or (name, simple)
                    else:
                        # P1-233 : liste dans une colonne sans usage statistique (« location: [3, 4] », « ids: [..] ») :
                        # avant, l'action entière était rejetée (un but perdu pour une coordonnée) ; valeurs jointes
                        # « 3 | 4 » comme dans les timelines XML, colonne listée non lue.
                        out[name] = ' | '.join(simple)
                    continue
                val = simple[0] if simple else ''
            out[name] = _scalar(val)
    return out, clash


def _player_second_level(key, pairs, item):
    """P1-1152 : joueuse rangée un niveau plus bas (« assist: {player: {number: 8}} », « pass: {recipient: {number: 4,
    name: Durand}} », « shot: {shooter: {number: 5}} ») : avant, colonne « … [objet] » listée non lue (passe décisive, receveuse,
    tireuse perdues). L'objet est lu comme celui d'une joueuse seulement si la colonne qu'il formerait désigne une joueuse
    (joueuse, passeuse / receveuse, gardienne) et que ses valeurs sont simples ; sinon rien ne change (listé non lu)."""
    from analytics.app_bridge import _canon_header, _header_map
    out = []
    for name, val in pairs:
        if not isinstance(val, dict) or not val or any(isinstance(v, (dict, list)) for v in val.values()):
            out.append((name, val))
            continue
        inner = name[len(key):].strip() if name != key else ''
        target_name = key if inner.lower() in _PLAYER_KEYS else name
        role = _header_map([target_name]).get(target_name)
        named = next((k for k in val if str(k).strip().lower() in _NAME_KEYS), None)
        # P1-1162 : issue rangée un niveau plus bas avec son nom (StatsBomb : « shot: {outcome: {id: 97, name: Goal}} ») :
        # avant, « shot outcome [objet] » non lu et le tir REJETÉ « issue manquante ». Lue seulement par sa clé de nom.
        named_issue = role == 'issue' and named is not None and _scalar(val[named])
        from analytics.app_bridge import TAKER_HEADERS
        taker = _canon_header(target_name) in TAKER_HEADERS  # P2-1171 : « penalty: {taker: {number: 8}} »
        if role not in _PLAYER_ROLES and _canon_header(target_name) != 'receiver_number' and not named_issue and not taker:
            out.append((name, val))
            continue
        flat = [(target_name if k == named else f'{target_name} {k}'.strip(), v) for k, v in val.items()]
        taken = {n for n, _ in pairs if n != name} | {str(k).strip() for k in item if str(k).strip() != key}
        if any(n in taken for n, _ in flat):
            out.append((name, val))
            continue
        out.extend(flat)
    return out


_TAG_MARK = object()
# P1-1130 : clé qui donne le rôle d'une joueuse dans une liste d'objets (« players: [{role: shooter, number: 5}] »).
# « position » exclue : poste sur le terrain (« goalkeeper » = poste, pas le rôle dans l'action).
_ROLE_KEYS = ('role', 'rôle', 'rol', 'ruolo', 'type', 'kind', 'function', 'fonction', 'involvement')
_PLAYER_ROLES = ('joueur', 'joueur2', 'gardienne')
_PASSER_ROLES = {'passer', 'passeur', 'passeuse', 'passing_player', 'pass_from', 'passer_player', 'pasador', 'pasadora',
                 'passatore', 'passatrice'}
_PLAYER_KEYS = ('player', 'athlete', 'joueuse', 'joueur', 'person', 'jugador', 'jugadora', 'giocatore', 'giocatrice')


def _role_list(key, value, written):
    """P1-1130 : liste d'objets joueuse étiquetés par rôle -> {rôle: objet sans le rôle}, ou None (liste lue comme avant).
    Avant : « players: [{role: shooter, number: 5}, {role: assist, number: 4}] » = colonne « players [2 objets] » non lue,
    but sans tireuse et passe décisive perdue (un seul objet : colonnes « players role / number » non lues).
    Lu SEULEMENT si chaque objet porte une seule clé de rôle et qu'au moins un rôle désigne une joueuse (tireuse,
    passeuse, gardienne) ; deux objets du même rôle, ou un rôle qui nomme une colonne statistique (type, équipe…) :
    jamais choisi, liste lue comme avant. Rôle déjà écrit dans l'action (« player: 5 » + la liste) : l'objet reste une
    colonne listée non lue (« players shooter number »), jamais à la place de la valeur écrite. Rôle inconnu (« fouled »,
    « blocker ») : colonne listée non lue."""
    from analytics.app_bridge import _header_map
    from analytics.timeline_xml import STAT_COLUMNS
    entries = [v for v in value if v not in (None, '', [], {})]
    if not entries or not all(isinstance(v, dict) for v in entries):
        return None
    out, seen, any_player = {}, set(), False
    from analytics.app_bridge import RECEIVER_HEADERS, _canon_header
    roles = [_scalar(v) for obj in entries for k, v in obj.items() if str(k).strip().lower() in _ROLE_KEYS
             and not isinstance(v, (dict, list)) and _scalar(v)]
    # P1-1150 : passe écrite « [{role: passer, …}, {role: receiver, …}] » : à côté d'une receveuse, « passer / passeuse »
    # est la joueuse de la passe (avant : « passer » non lu = passe sans passeuse ; « passeuse » = 2e receveuse, liste non lue).
    with_receiver = any(_canon_header(r) in RECEIVER_HEADERS for r in roles)
    for obj in entries:
        role_keys = [k for k, v in obj.items() if str(k).strip().lower() in _ROLE_KEYS
                     and not isinstance(v, (dict, list)) and _scalar(v)]
        if len(role_keys) != 1:
            return None
        role = _scalar(obj[role_keys[0]])
        target = _header_map([role]).get(role)
        if with_receiver and _canon_header(role) in _PASSER_ROLES:
            target, role = 'joueur', 'player'
        if target in _PLAYER_ROLES:
            if target in seen:
                return None
            seen.add(target)
            any_player = True
        elif target in STAT_COLUMNS:
            return None
        rest = {k: v for k, v in obj.items() if k != role_keys[0] and v not in (None, '', [], {})}
        if len(rest) == 1:
            only_key, only = next(iter(rest.items()))
            if isinstance(only, dict):
                rest = only   # {role: shooter, player: {number: 5}} -> {number: 5}
            elif str(only_key).strip().lower() in _PLAYER_KEYS:
                rest = only   # {role: shooter, player: 5} -> 5 (bonnet ou nom : lu comme une colonne tireuse)
        name = role if target not in written else f'{key} {role}'
        if not rest or name in out:
            return None
        out[name] = rest
    return out if any_player else None


# P1-1133 : objet qui range les joueuses de l'action par rôle (« players: {shooter: 5, assist: 4} »).
_PLAYER_CONTAINERS = ('players', 'participants', 'involved', 'involved_players', 'people', 'athletes', 'actors', 'roles',
                      'joueuses', 'joueurs', 'participantes', 'player_roles')


def _role_dict(key, value, written):
    """P1-1133 : « players: {shooter: 5, assist: 4} » -> {shooter: 5, assist: 4} (une clé par rôle). Avant : colonnes
    « players shooter / players assist » non lues (but sans tireuse, passe décisive perdue). Seulement sous une clé qui
    range des joueuses (players, participants…) et si CHAQUE clé désigne un rôle de joueuse différent non déjà écrit dans
    l'action ; sinon lu comme avant (colonnes listées non lues)."""
    if key.lower() not in _PLAYER_CONTAINERS:
        return None
    from analytics.app_bridge import _header_map
    filled = {str(k).strip(): v for k, v in value.items() if v not in (None, '', [], {})}
    if not filled:
        return None
    roles = _header_map(list(filled))
    targets = [roles.get(k) for k in filled]
    if any(t not in _PLAYER_ROLES or t in written for t in targets) or len(set(targets)) != len(targets):
        return None
    return filled


# P1-1160 : clés qui donnent le type de l'action (pour vérifier qu'un objet « shot: {…} » décrit bien l'action de la ligne).
_TYPE_KEYS = ('type', 'event', 'action', 'event_type', 'action_type', 'eventtype', 'actiontype', 'evenement', 'type_action',
              'type_d_action', 'kind', 'event_name', 'action_name')


def _item_types(item):
    """Types (vocabulaire du codage) écrits dans les clés de type de l'action, scalaires seulement."""
    from analytics.app_bridge import TYPE_SYNONYMS, _canon_header, _vocab
    out = set()
    for k, v in item.items():
        if _canon_header(str(k)) not in _TYPE_KEYS:
            continue
        if isinstance(v, dict):   # « type: {id: 16, name: Shot} » : lu par sa clé de nom
            v = next((x for n, x in v.items() if str(n).strip().lower() in _NAME_KEYS), None)
        if v is not None and not isinstance(v, (dict, list)) and _scalar(v):
            out.add(_vocab(_scalar(v), TYPE_SYNONYMS))
    return out


def _action_dict(key, value, written, item):
    """P1-1160 : joueuses rangées DANS l'objet de l'action (« shot: {shooter: 5, assist: 4} », « pass: {passer: {number: 5},
    recipient: {number: 4}} », « shot: {player: {number: 5}} ») -> une clé par rôle ; les autres clés de l'objet restent
    sous l'objet (lues ou listées non lues comme avant). Avant : colonnes « shot shooter » … listées non lues (but sans
    tireuse, passe décisive perdue, passe sans passeuse). Lu SEULEMENT si la clé de l'objet nomme le MÊME type que
    l'action (« shot » sur un tir, « pass » sur une passe) et que chaque rôle désigne une joueuse différente, non déjà
    écrite dans l'action ; « player » dans l'objet = la joueuse de l'action ; « passer » dans l'objet d'une passe = la
    passeuse (joueuse de la passe). Sinon rien ne change."""
    from analytics.app_bridge import TYPE_SYNONYMS, _canon_header, _header_map, _vocab
    kind = _vocab(key, TYPE_SYNONYMS)
    if kind not in set(TYPE_SYNONYMS.values()) or _item_types(item) != {kind}:
        return None
    filled = {str(k).strip(): v for k, v in value.items() if v not in (None, '', [], {})}
    players, rest, targets = {}, {}, []
    for k, v in filled.items():
        canon = _canon_header(k)
        if canon in _PLAYER_KEYS or (kind == 'passe' and canon in _PASSER_ROLES):
            target, name = 'joueur', 'player'
        else:
            target, name = _header_map([k]).get(k), k
        if target not in _PLAYER_ROLES:
            rest[k] = v
            continue
        if isinstance(v, dict) and len(v) == 1 and _canon_header(str(next(iter(v)))) in _PLAYER_KEYS:
            v = next(iter(v.values()))   # « assist: {player: {number: 4}} » -> {number: 4}
        if isinstance(v, list) or isinstance(v, dict) and any(isinstance(x, (dict, list)) for x in v.values()):
            return None
        targets.append(target)
        players[name] = v
    if not players or len(set(targets)) != len(targets) or any(t in written for t in targets):
        return None
    if any(name in item for name in players):
        return None
    if rest:
        players[key] = rest
    return players


def _expand_role_lists(item):
    """P1-1130 : remplace chaque liste d'objets joueuse étiquetés par rôle par une clé par rôle (voir ``_role_list``)."""
    if not any(isinstance(v, (list, dict)) for v in item.values()):
        return item
    from analytics.app_bridge import _header_map
    keys = [str(k).strip() for k, v in item.items() if not isinstance(v, list) and v not in (None, '', {})]
    written = set(_header_map(keys).values())
    out = {}
    for key, value in item.items():
        if isinstance(value, dict):
            expanded = _role_dict(str(key).strip(), value, written)
            if expanded is None:
                expanded = _action_dict(str(key).strip(), value, written, item)
        else:
            expanded = _role_list(str(key).strip(), value, written) if isinstance(value, list) else None
        if expanded is None or any((name in item and name != key) or name in out for name in expanded):
            out[key] = value
            continue
        out.update(expanded)
    return out


def _player_role(name):
    """P1-762 : colonne qui désigne UNE joueuse (joueuse, passeuse / receveuse, gardienne)."""
    from analytics.app_bridge import _header_map
    return _header_map([name]).get(name) in ('joueur', 'joueur2', 'gardienne')


def _stat_role(name):
    """Vrai si la colonne est lue par les statistiques (joueuse, type, issue, période…) : deux valeurs y sont refusées."""
    from analytics.app_bridge import _header_map
    from analytics.timeline_xml import STAT_COLUMNS
    return _header_map([name]).get(name) in STAT_COLUMNS


def _unify_spelling(line, clash, spelled):
    """P1-232 : « Player » ici, « player » là (objets indépendants) : une seule colonne, 1re graphie du fichier.
    Avant : la 2e graphie était une colonne « non lue » et la joueuse / passeuse de ces actions perdue. Deux graphies
    dans le MÊME objet avec deux valeurs différentes : action rejetée (jamais choisi)."""
    from analytics.app_bridge import _norm_name
    out = {}
    for key, value in line.items():
        if isinstance(key, tuple):
            out[key] = value
            continue
        name = spelled.setdefault(_norm_name(key), key)
        if out.get(name) and value and _norm_name(value) != _norm_name(out[name]):
            clash = clash or (name, [out[name], value])
        if value or name not in out:
            out[name] = out.get(name) or value
    return out, clash


def _tag_groups(tag):
    """Colonnes possibles d'une étiquette (type / issue / situation), d'après le vocabulaire du codage."""
    from analytics.app_bridge import (COMMITTED_ISSUES, DRAWN_ISSUES, ISSUE_SYNONYMS, SITUATION_SYNONYMS,
                                      TYPE_SYNONYMS, _norm_name)
    key = _norm_name(tag).replace(' ', '_')
    compact = ''.join(ch for ch in key if ch.isalnum())
    issues = {**ISSUE_SYNONYMS, **{k: k for k in (*DRAWN_ISSUES, *COMMITTED_ISSUES)}}
    # P2-747 : natures d'exclusion lues par le codage (« Brutality », « Definitive », « EWS », « Offensive »…) : avant
    # « étiquette inconnue » et l'action rejetée, alors que les mêmes mots en colonnes type / issue sont lus.
    from analytics.app_bridge import (BRUTALITY_TYPES, EXCLUSION_DEFINITIVE_TYPES, EXCLUSION_DEFINITIVE_WORDS,
                                      EXCLUSION_EWS_WORDS, EXCLUSION_OFFENSIVE_WORDS, EXCLUSION_PLUS_PENALTY_TYPES,
                                      EXCLUSION_PLUS_PENALTY_WORDS)
    extra_types = BRUTALITY_TYPES | EXCLUSION_DEFINITIVE_TYPES | EXCLUSION_PLUS_PENALTY_TYPES
    extra_issues = (BRUTALITY_TYPES | EXCLUSION_DEFINITIVE_WORDS | EXCLUSION_EWS_WORDS | EXCLUSION_OFFENSIVE_WORDS
                    | EXCLUSION_PLUS_PENALTY_WORDS)
    groups = []
    for group, vocab in (('type', TYPE_SYNONYMS), ('issue', issues), ('situation', SITUATION_SYNONYMS)):
        if (key in vocab or key in vocab.values() or (group == 'situation' and compact in FLAG_SITUATIONS)
                or (group == 'type' and key in extra_types) or (group == 'issue' and key in extra_issues)):
            groups.append(group)
    return groups


def _split_tags(line, names=()):
    """Range les listes d'étiquettes de la ligne ; renvoie (clé, valeurs) en cas d'échec (action rejetée), sinon None."""
    from itertools import product
    from analytics.app_bridge import _header_map
    tag_keys = [k for k in line if isinstance(k, tuple) and k[0] is _TAG_MARK]
    if not tag_keys:
        return None
    lists = {k[1]: line.pop(k) for k in tag_keys}
    if len(lists) > 1:
        name = next(iter(lists))
        return name, lists[name], 'plusieurs listes d\'étiquettes'
    (name, tags), = lists.items()
    problem = _place_tags(line, names, name, tags)
    if problem and len(tags) == 1:
        written = _single_tag_against_written(line, names, tags[0])
        if written is True:
            return None  # P2-755 : étiquette qui répète la valeur écrite (« result: saved, tags: [Saved] »)
        if written:
            return name, tags, '', written
        line[name] = tags[0]  # P2-748 : étiquette seule non rangeable : colonne simple comme avant (listée non lue)
        return None
    return problem


def _single_tag_against_written(line, names, tag):
    """P2-755 : étiquette seule (« tags: [Goal] ») dont toutes les colonnes possibles sont déjà écrites : True si elle
    répète une valeur écrite, un message si elle les contredit toutes (« result: saved, tags: [Goal] » : avant, l'arrêt
    écrit gardé et l'étiquette « but » listée non lue sans que la contradiction soit signalée), None sinon."""
    from analytics.app_bridge import ISSUE_SYNONYMS, SITUATION_SYNONYMS, TYPE_SYNONYMS, _header_map, _vocab
    groups = _tag_groups(tag)
    if 'issue' not in groups:
        return None  # seule l'ISSUE contredite est refusée (une étiquette « Shot » sur une passe reste non lue)
    groups = ['issue'] + [g for g in groups if g != 'issue']
    roles = _header_map([k for k in line if not isinstance(k, tuple)])
    vocab = {'type': TYPE_SYNONYMS, 'issue': ISSUE_SYNONYMS, 'situation': SITUATION_SYNONYMS}
    seen = []
    for group in groups:
        values = [str(v) for k, v in line.items() if not isinstance(k, tuple) and v and roles.get(k) == group]
        if not values:
            if group == 'issue':
                return None
            continue
        if any(_vocab(v, vocab[group]) == _vocab(tag, vocab[group]) for v in values):
            return True
        seen.append((group, values[0]))
    group, value = seen[0]
    return (f"étiquette « {tag[:20]} » contredit l'issue « {value[:20]} » écrite dans l'action : "
            f"laquelle est juste ?")


def _place_tags(line, names, name, tags):
    from itertools import product
    from analytics.app_bridge import _header_map
    written = set(_header_map([k for k, val in line.items() if val]).values())
    unknown = [t for t in tags if not _tag_groups(t)]
    if unknown:
        return name, tags, f'étiquette inconnue « {unknown[0][:20]} »'
    candidates = [[g for g in _tag_groups(t) if g not in written] for t in tags]
    if not all(candidates) or len(tags) > len(_TAG_GROUPS):
        return name, tags, 'plus d\'une étiquette pour la même colonne'
    options = [combo for combo in product(*candidates) if len(set(combo)) == len(combo)
               and ('type' in combo or 'type' in written)]
    if len(options) != 1:
        return name, tags, ('plusieurs répartitions possibles' if options else
                            'plus d\'une étiquette pour la même colonne')
    # P1-186 : écrire dans la colonne du document qui porte déjà ce rôle (« result », « action »…) ; avant, une
    # colonne « issue » en plus de « result » était créée et une seule des deux lue -> l'issue des AUTRES actions
    # (« result: Saved ») était ignorée sans le dire et le tir compté comme but.
    roles = _header_map(list(names))
    for tag, group in zip(tags, options[0]):
        line[next((n for n in names if roles.get(n) == group), group)] = tag
    return None


def _flag_key(name, penalty=False):
    known = (*FLAG_SITUATIONS, *PENALTY_FLAGS) if penalty else FLAG_SITUATIONS
    compact = ''.join(ch for ch in str(name).lower() if ch.isalpha())
    if compact in known:
        return compact
    return compact[2:] if compact.startswith('is') and compact[2:] in known else None


def _bool_items(item, boolish=None):
    """(colonne aplatie, nom affiché, valeur) des booléens de l'objet, y compris un niveau imbriqué (P2-146 :
    « context: {powerPlay: true} » -> colonne « context powerPlay », drapeau « powerPlay »)."""
    def flag(column, value):
        # Un vrai booléen JSON, ou 1 / « true »… seulement si TOUTE la colonne du fichier est faite de telles valeurs
        # (``boolish``) : « counter: 1, 2, 3 » (numéro d'action) n'est jamais lu comme « contre-attaque ».
        if isinstance(value, bool):
            return value
        return _as_bool(value) if boolish is not None and column in boolish else None

    out = []
    for key, value in item.items():
        key = str(key).strip()
        if flag(key, value) is not None:
            out.append((key, key, flag(key, value)))
        elif isinstance(value, dict):
            named = next((k for k in value if str(k).strip().lower() in _NAME_KEYS), None)
            for k, v in value.items():
                column = f'{key} {k}'.strip()
                if flag(column, v) is not None and k != named:
                    out.append((column, str(k).strip(), flag(column, v)))
    return out


def _boolish_columns(items):
    """Colonnes (aplaties) dont toutes les valeurs non vides du fichier sont des drapeaux 1 / 0, « true » / « false »…"""
    seen, bad = set(), set()
    for item in items:
        pairs = []
        for key, value in item.items():
            key = str(key).strip()
            if isinstance(value, dict):
                pairs += [(f'{key} {k}'.strip(), v) for k, v in value.items()]
            else:
                pairs.append((key, value))
        for column, value in pairs:
            if value is None or value == '' or isinstance(value, bool):
                continue
            (seen if _as_bool(value) is not None else bad).add(column)
    return seen - bad


_TRUE = ('true', 'yes', 'oui', 'vrai', 'si', 'sí', 'y', 'o')
_FALSE = ('false', 'no', 'non', 'faux', 'n')


def _as_bool(value):
    """P1-234 : drapeau écrit 1 / 0 ou « true » / « yes » / « oui » (exports qui n'ont pas de booléens JSON) : avant,
    « powerPlay: 1 » était listé non lu et le but compté en jeu placé. True / False, ou None si ce n'est pas un drapeau."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        text = value.strip().lower()
        if text in _TRUE or text == '1':
            return True
        if text in _FALSE or text == '0':
            return False
    return None


def _is_shot(line):
    from analytics.app_bridge import HEADER_SYNONYMS, TYPE_SYNONYMS, _canon_header, _vocab
    for name, value in line.items():
        key = _canon_header(name)
        if key == 'type' or HEADER_SYNONYMS.get(key) == 'type':
            return _vocab(value, TYPE_SYNONYMS) in ('tir', 'but')
    return False


def _situation_columns(names):
    from analytics.app_bridge import HEADER_SYNONYMS, _canon_header  # import tardif (app_bridge importe ce module)
    return [n for n in names if (lambda k: k == 'situation' or HEADER_SYNONYMS.get(k) == 'situation')(_canon_header(n))]


def _situation_value(value):
    from analytics.app_bridge import SITUATION_SYNONYMS, _norm_name
    key = _norm_name(value).replace(' ', '_')
    return SITUATION_SYNONYMS.get(key, key)


def _apply_flags(item, line, sit_col, boolish=None):
    """Drapeaux booléens de l'objet -> situation ; renvoie un motif de rejet ou None. Les drapeaux lus sont retirés."""
    flags = {}
    shot = _is_shot(line)
    for column, key, value in _bool_items(item, boolish):
        flag = _flag_key(key, penalty=shot)
        if flag:
            line.pop(column, None)
            if value:
                flags.setdefault(FLAG_SITUATIONS.get(flag, 'penalty'), []).append(key)
    if not flags:
        return None
    if 'tirs_au_but' in flags:
        flags.pop('penalty', None)
    if 'penalty' in flags and len(flags) == 2:
        flags = {'penalty': flags['penalty']}
    if len(flags) > 1:
        names = ', '.join(f'{k}: true' for keys in flags.values() for k in keys)
        return f'drapeaux de situation contradictoires ({names[:60]})'
    (situation, keys), = flags.items()
    written = line.get(sit_col, '')
    if not written:
        line[sit_col] = situation
        return None
    current = _situation_value(written)
    if current != situation and current in _EVEN_SITUATIONS:
        return f'situation « {written[:20]} » contredite par « {keys[0]}: true »'
    return None


_ALIGNED_ROLES = ('type', 'issue', 'situation', 'equipe', 'periode', 'chrono')
_CAP_ROLES = ('joueur', 'gardienne')


def _align_keys(flat, names):
    """P2-149 : chaque objet JSON est indépendant. Si un objet nomme un rôle autrement que le reste du fichier
    (« action / outcome » ici, « type / result » ailleurs), sa clé est rangée dans la colonne du fichier pour ce rôle ;
    avant, la colonne « action » n'était pas lue (« type » existe) et l'action rejetée « type inconnu '' ». Seulement
    pour les rôles sans priorité spéciale (joueuse / bonnet exclus) et si l'objet n'a pas déjà cette colonne."""
    from analytics.app_bridge import _CAP_HEADERS, _canon_header, _header_map
    doc_cols = {}
    for name, role in _header_map(list(names)).items():
        if role in _ALIGNED_ROLES:
            doc_cols.setdefault(role, name)
    # P2-235 : bonnet nommé autrement selon l'objet (« player: {number: 7} » ici, « cap: 7 » ailleurs) : avant, la
    # 2e clé était « colonne non lue » et la joueuse de ces actions perdue. Rangé seulement de bonnet à bonnet (une clé
    # de NOM n'est jamais versée dans la colonne bonnet : P1-54).
    cap_cols = {}
    for name, role in _header_map(list(names)).items():
        if role in _CAP_ROLES and _canon_header(name) in _CAP_HEADERS:
            cap_cols.setdefault(role, name)
    for _n, _item, (line, _clash) in flat:
        keys = [k for k in line if not isinstance(k, tuple)]
        for key, role in _header_map(keys).items():
            target = doc_cols.get(role)
            if role in _CAP_ROLES:
                target = cap_cols.get(role) if _canon_header(key) in _CAP_HEADERS else None
            if target and target != key and target not in line and line.get(key):
                line[target] = line.pop(key)


def _canon(key):
    from analytics.app_bridge import _header_map, _norm_name
    key = str(key).strip()
    return _header_map([key]).get(key) or _norm_name(key)


def _ungroup(items, rejects=None):
    """P2-693 : actions rangées par groupe (« periods: [{period: 1, events: [...]}, ...] », « quarters », « teams: [{team:
    Lyon, actions: [...]}] »). Avant : le groupe était lu comme UNE action sans chrono ni type et tout le fichier refusé
    « colonnes obligatoires absentes ». Un objet qui porte une liste d'actions sous une clé connue (events, actions…)
    est déplié : chaque action hérite des valeurs simples du groupe (période, équipe) qu'elle n'écrit pas elle-même.
    Une action qui écrit une autre valeur que son groupe (période 2 dans le groupe « période 1 ») est rejetée et listée
    (jamais choisi) ; deux listes d'actions dans le même groupe : groupe rejeté et listé. Renvoie (objets, références)."""
    out, labels, grouped = [], [], False
    for g, item in enumerate(items, start=1):
        keys = [] if not isinstance(item, dict) else [
            k for k, v in item.items() if str(k).strip().lower() in _LIST_KEYS
            and isinstance(v, list) and any(isinstance(x, dict) for x in v)]
        if keys and any(_canon(k) == 'type' for k, v in item.items() if not isinstance(v, (list, dict))):
            keys = []  # objet qui est lui-même une action (« type: shot, data: [{x, y}] ») : jamais déplié en actions
        if not keys:
            out.append(item)
            labels.append(f'action n° {g}')
            continue
        grouped = True
        if len(keys) > 1:
            if rejects is not None:
                rejects.append(f"groupe n° {g} : plusieurs listes d'actions ({', '.join(map(str, keys))[:60]}) — "
                               f"ignoré, garder une seule liste par groupe dans l'export")
            continue
        shared = {k: v for k, v in item.items() if k != keys[0] and not isinstance(v, list)}
        canon_shared = {_canon(k): (k, v) for k, v in shared.items()}
        for n, child in enumerate(item[keys[0]], start=1):
            label = f'groupe n° {g}, action n° {n}'
            if isinstance(child, dict):
                own = {_canon(k): v for k, v in child.items()}
                merged, problem = dict(child), None
                for role, (k, v) in canon_shared.items():
                    if role not in own:
                        merged[k] = v
                    elif not isinstance(v, dict) and not isinstance(own[role], (dict, list)) and _scalar(own[role]) \
                            and _scalar(v) and _scalar(own[role]).lower() != _scalar(v).lower():
                        problem = (f"« {k} » du groupe ({_scalar(v)[:20]}) différent de celui de l'action "
                                   f"({_scalar(own[role])[:20]})")
                if problem:
                    if rejects is not None:
                        rejects.append(f"{label} : {problem} — ignorée, à corriger dans l'export")
                    continue
                child = merged
            out.append(child)
            labels.append(label)
    if not grouped:
        return items, labels
    return out, labels


def json_to_csv(raw, rejects=None, refs=None) -> str:
    """Export JSON -> texte CSV (une ligne par objet, dans l'ordre du fichier). ValueError si illisible ou vide.

    ``refs`` (liste) reçoit, pour chaque ligne CSV écrite, la référence de l'objet dans le fichier (« action n° 3 ») :
    P1-279, les rejets de l'import la citent au lieu d'un numéro de ligne interne."""
    # P2-436 : décodage partagé avec les CSV (UTF-16, UTF-8, sinon Windows-1252 / 1250 / Mac Roman… détecté) ; avant,
    # un JSON enregistré en Windows-1252 était lu avec des « � » à la place des accents (« L�a H�bert », sans alerte).
    if isinstance(raw, (bytes, bytearray)):
        from analytics.app_bridge import _decode_bytes
        text = _decode_bytes(bytes(raw)).lstrip('﻿')
    else:
        text = str(raw).lstrip('﻿')
    try:
        doc = load_json(text)
    except (ValueError, RecursionError) as exc:
        raise ValueError(f'JSON illisible ({str(exc)[:80]})') from None
    items = _find_list(doc)
    items, labels = _ungroup(items, rejects)
    if len(items) > MAX_EVENTS:
        raise ValueError(f"trop d'actions dans le fichier JSON (max {MAX_EVENTS})")
    rows, header = [], []
    if rejects is not None:
        # P1-227 : une entrée de la liste qui n'est pas un objet (« "But du 7" », 12, [..]) était ignorée sans le dire ;
        # elle est listée (jamais interprétée : texte libre). Une entrée vide (null, "", []) reste ignorée.
        for n, item in zip(labels, items):
            if isinstance(item, dict) or item is None or item == '' or item == [] or item == {}:
                continue
            shown = json.dumps(item, ensure_ascii=False)[:40]
            rejects.append(f"{n} : n'est pas un objet ({shown}) — ignorée, à corriger dans l'export")
    flat = [(n, item, _flatten(item)) for n, item in zip(labels, items) if isinstance(item, dict)]
    spelled = {}
    flat = [(n, item, _unify_spelling(line, clash, spelled)) for n, item, (line, clash) in flat]
    names = list(dict.fromkeys(k for _, _, (line, _) in flat for k in line if not isinstance(k, tuple)))
    _align_keys(flat, names)
    names = list(dict.fromkeys(k for _, _, (line, _) in flat for k in line if not isinstance(k, tuple)))
    boolish = _boolish_columns([item for _, item, _ in flat])
    flag_cols = {col for _, item, _ in flat for col, k, _v in _bool_items(item, boolish) if _flag_key(k, penalty=True)}
    has_flags = bool(flag_cols)
    sit_cols = _situation_columns([k for k in names if k not in flag_cols]) if has_flags else []
    sit_col = sit_cols[0] if sit_cols else 'situation'
    for number, item, (line, clash) in flat:
        clash = clash or _split_tags(line, names)
        if clash and len(clash) > 3:
            if rejects is not None:
                rejects.append(f"{number} : {clash[3]} — à corriger dans l'export")
            continue
        if clash:
            if rejects is not None:
                why = f" : {clash[2]}" if len(clash) > 2 else ''
                rejects.append(f"{number} : plusieurs valeurs pour « {clash[0]} » "
                               f"({', '.join(clash[1])[:60]}){why} — à corriger dans l'export")
            continue
        problem = _apply_flags(item, line, sit_col, boolish) if has_flags else None
        if problem:
            if rejects is not None:
                rejects.append(f"{number} : {problem} — à corriger dans l'export")
            continue
        if not any(line.values()):
            continue
        for key in line:
            if key not in header:
                header.append(key)
        rows.append(line)
        if refs is not None:
            refs.append(number)
    if not rows:
        raise ValueError("aucune action lisible dans ce fichier JSON")
    out = io.StringIO()
    writer = csv.writer(out, lineterminator='\n')
    writer.writerow(header)
    for line in rows:
        writer.writerow([line.get(c, '') for c in header])
    return out.getvalue()


# P1-745 : drapeaux booléens d'ISSUE (« goal: true », « isGoal », « successful: false », « won: true », « missed: 1 »…),
# en JSON ou en colonne CSV 1 / 0. Avant : colonne listée non lue et l'action comptée comme si elle était réussie (une
# perte « won: true » comptée perte de l'équipe, une interception « success: false » comptée réussie, un tir « result:
# goal, isGoal: false » compté but). Lus SEULEMENT sur les types dont l'issue change le compte, via le vocabulaire du
# codage (les refus existants s'appliquent : perte « gagnée » = sens à préciser, interception ratée non comptée…) ;
# une issue écrite qui contredit le drapeau, ou deux drapeaux contraires, rejettent l'action (jamais tranché).
GOAL_FLAGS = ('goal', 'scored', 'isgoal', 'butmarque')
# P1-752 : « ownGoal: true » : même refus que le type « but contre son camp » (P2-360 : équipe de la ligne = celle qui
# marque contre son camp ou celle qui en bénéficie ? jamais deviné) ; avant, but compté à l'équipe de la ligne.
OWN_GOAL_FLAGS = ('owngoal', 'butcontresoncamp', 'contresoncamp', 'csc', 'autogoal')
POSITIVE_FLAGS = ('success', 'successful', 'succeeded', 'won', 'win', 'reussi', 'reussie', 'reussite', 'accurate')
NEGATIVE_FLAGS = ('failed', 'fail', 'failure', 'unsuccessful', 'missed', 'miss', 'lost', 'inaccurate', 'echec',
                  'echoue')
_OUTCOME_TYPES = {  # type canonique -> (mot si réussi, mot si raté)
    'passe': ('reussie', 'ratee'), 'relance': ('reussie', 'ratee'), 'duel': ('gagne', 'perdu'),
    'perte': ('gagne', ''), 'interception': ('reussie', 'ratee'), 'contre': ('reussie', 'ratee'),
}
# P2-754 : drapeaux d'issue PROPRES AU TIR (« saved: true », « blocked », « hitPost », « offTarget », « onTarget »).
# Avant : colonne listée non lue — tir « saved: true » sans issue rejeté, « result: goal, saved: true » compté but sans
# contradiction signalée. Vrai = issue du tir (si aucune n'est écrite) ; faux ne devine jamais l'issue ; « onTarget »
# ne fait que contrôler (cadré = but ou arrêt). Lus seulement sur un tir.
SHOT_ISSUE_FLAGS = {'saved': 'arret', 'save': 'arret', 'arrete': 'arret', 'arret': 'arret', 'stopped': 'arret',
                    'blocked': 'contre', 'block': 'contre', 'bloque': 'contre',
                    'hitpost': 'poteau', 'poteau': 'poteau', 'woodwork': 'poteau', 'hitwoodwork': 'poteau',
                    'offtarget': 'hors_cadre', 'wide': 'hors_cadre', 'horscadre': 'hors_cadre'}
ON_TARGET_FLAGS = ('ontarget', 'cadre', 'shotontarget')
_ON_TARGET_ISSUES = ('but', 'arret')
_POSITIVE_ISSUES = ('reussie', 'gagne')
_NEGATIVE_ISSUES = ('ratee', 'rate', 'perdu', 'echec')


def outcome_flag_kind(name):
    """'goal' / 'pos' / 'neg' pour un nom de colonne drapeau d'issue (préfixe « is » / « was » retiré), sinon None."""
    words = str(name).split()
    if len(words) > 1:
        # P2-750 : drapeau rangé sous la colonne d'issue (« result: {goal: true} » -> colonne « result goal »).
        from analytics.app_bridge import _header_map
        prefix = ' '.join(words[:-1])
        if _header_map([prefix]).get(prefix) == 'issue':
            return outcome_flag_kind(words[-1])
    compact = ''.join(ch for ch in str(name).lower() if ch.isalpha())
    for candidate in (compact, compact[2:] if compact.startswith('is') else None,
                      compact[3:] if compact.startswith('was') else None):
        if not candidate:
            continue
        if candidate in OWN_GOAL_FLAGS:
            return 'own'
        if candidate in GOAL_FLAGS:
            return 'goal'
        if candidate in POSITIVE_FLAGS:
            return 'pos'
        if candidate in NEGATIVE_FLAGS:
            return 'neg'
        if candidate in SHOT_ISSUE_FLAGS:
            return 'shot:' + SHOT_ISSUE_FLAGS[candidate]
        if candidate in ON_TARGET_FLAGS:
            return 'cadre'
    return None


def outcome_flag_reads(type_value, column=None):
    """Vrai si le type de l'action fait lire les drapeaux d'issue (sinon la colonne reste listée non lue)."""
    from analytics.app_bridge import TYPE_SYNONYMS, _vocab
    kind = outcome_flag_kind(column) if column is not None else None
    if kind == 'own':
        return True  # lu sur toute action (vrai = refus)
    if kind and (kind == 'cadre' or kind.startswith('shot:')):
        return _is_shot({'type': type_value or ''})  # P2-754 : drapeaux propres au tir
    return _is_shot({'type': type_value or ''}) or _vocab(type_value or '', TYPE_SYNONYMS) in _OUTCOME_TYPES


def apply_outcome_flags(values, type_value, issue_value):
    """``values`` : {colonne: valeur} des drapeaux d'issue de l'action. Renvoie (issue, motif de rejet ou None)."""
    from analytics.app_bridge import ISSUE_SYNONYMS, TYPE_SYNONYMS, _vocab
    flags = []
    for name, value in values.items():
        kind, flag = outcome_flag_kind(name), _as_bool(value)
        if kind and flag is not None:
            flags.append((str(name).strip(), kind, flag))
    issue = issue_value or ''
    if any(k == 'own' and v for _n, k, v in flags):
        from analytics.app_bridge import UNCOUNTED_TYPES
        return issue, UNCOUNTED_TYPES['own_goal']
    flags = [f for f in flags if f[1] != 'own']
    if not flags:
        return issue, None
    shown = ', '.join(f'{n}: {"true" if v else "false"}' for n, _k, v in flags)[:60]
    written = _vocab(issue, ISSUE_SYNONYMS) if issue.strip() else ''
    if _is_shot({'type': type_value or ''}):
        kind_type = _vocab(type_value or '', TYPE_SYNONYMS)
        goals = {v for _n, k, v in flags if k == 'goal'}
        generic = {v if k == 'pos' else not v for _n, k, v in flags if k in ('pos', 'neg')}
        if len(goals) > 1:
            return issue, f'drapeaux d\'issue contradictoires ({shown})'
        is_goal = written == 'but' or (kind_type == 'but' and not written)
        # P2-754 : issues propres au tir (arrêt / contré / poteau / hors cadre) et contrôle « cadré ».
        implied = {k[5:] for _n, k, v in flags if k.startswith('shot:') and v} | ({'but'} if True in goals else set())
        if len(implied) > 1:
            return issue, f'drapeaux d\'issue contradictoires ({shown})'
        current = written or ('but' if kind_type == 'but' else '')
        denied = {k[5:] for _n, k, v in flags if k.startswith('shot:') and not v}
        on_target = {v for _n, k, v in flags if k == 'cadre'}
        if len(on_target) > 1:
            return issue, f'drapeaux d\'issue contradictoires ({shown})'
        target = implied and next(iter(implied))
        if implied and current and current != target or current and current in denied:
            what = f'issue « {issue[:20]} »' if written else 'type « but »'
            return issue, f'{what} contredite par « {shown} »'
        final = current or target or ''
        if on_target and final and (final in _ON_TARGET_ISSUES) != next(iter(on_target)):
            what = f'issue « {issue[:20]} »' if written else ('type « but »' if current else 'tir')
            return issue, f'{what} contredite par « {shown} »'
        if target and target != 'but' and not current:
            return target, None
        if goals:
            goal = goals.pop()
            if goal and written and written != 'but' or not goal and is_goal:
                what = f'issue « {issue[:20]} »' if written else 'type « but »'
                return issue, f'{what} contredite par « {shown} »'
            if goal and not written and kind_type != 'but':
                issue = 'but'
        elif False in generic and is_goal:
            what = f'issue « {issue[:20]} »' if written else 'type « but »'
            return issue, f'{what} contredite par « {shown} »'
        return issue, None
    words = _OUTCOME_TYPES.get(_vocab(type_value or '', TYPE_SYNONYMS))
    if not words:
        return issue, None
    success = {v if k == 'pos' else not v for _n, k, v in flags if k in ('pos', 'neg')}
    if not success:
        return issue, None
    if len(success) > 1:
        return issue, f'drapeaux d\'issue contradictoires ({shown})'
    ok = success.pop()
    kind_type = _vocab(type_value or '', TYPE_SYNONYMS)
    if kind_type == 'perte' and ok:
        return issue, (f'perte avec « {shown} » : ballon perdu par l\'équipe de la ligne ou récupéré par elle ? — coder '
                       f'« perte » sur l\'équipe qui perd le ballon (ou « interception » sur celle qui le récupère)')
    if kind_type in ('interception', 'contre') and not ok:
        return issue, (f'{kind_type} avec « {shown} » : une ligne {kind_type} compte une action réussie — tentative '
                       f'ratée non comptée : supprimer la ligne ou corriger le drapeau')
    if not written:
        return (words[0] if ok else words[1]), None
    if (ok and written in _NEGATIVE_ISSUES) or (not ok and written in _POSITIVE_ISSUES):
        return issue, f'issue « {issue[:20]} » contredite par « {shown} »'
    return issue, None


# P2-749 : timeline d'outil de découpage exportée en JSON (« instances: [{code: "Lyon Shot", start, end, labels: [{group:
# "Result", text: "Goal"}, ...]}] », même structure que l'export XML Sportscode / Nacsport). Avant : les étiquettes (liste
# d'objets) étaient « non lues » et tout le fichier refusé « colonnes obligatoires absentes ». Converti en XML timeline
# puis lu par ``timeline_xml.timeline_to_csv`` : mêmes règles (bouton = type ou équipe, groupes = colonnes, période /
# chrono jamais calculés depuis la vidéo, clips signalés, valeurs contradictoires rejetées).
_TIMELINE_LABEL_KEYS = ('labels', 'label')
_TIMELINE_FIXED = ('id', 'start', 'end', 'code')


def _lower_keys(item):
    return {str(k).strip().lower(): v for k, v in item.items()}


def _timeline_labels(item):
    """Étiquettes [(groupe, texte)] d'une instance JSON, ou None si l'objet n'a pas la forme timeline."""
    low = _lower_keys(item)
    raw = next((low[k] for k in _TIMELINE_LABEL_KEYS if k in low), None)
    if raw is None:
        return []
    if isinstance(raw, dict):
        raw = [raw]
    if not isinstance(raw, list) or not all(isinstance(x, dict) for x in raw):
        return None
    labels = []
    for label in raw:
        lab = _lower_keys(label)
        if 'text' not in lab:
            return None
        labels.append((_scalar(lab.get('group')), _scalar(lab.get('text'))))
    return labels


def json_timeline_xml(raw):
    """Texte XML timeline équivalent si le JSON est une timeline (instances avec « code » et étiquettes group / text),
    sinon None (le JSON est alors lu comme une liste d'actions ordinaire)."""
    import xml.etree.ElementTree as ET
    if isinstance(raw, (bytes, bytearray)):
        from analytics.app_bridge import _decode_bytes
        text = _decode_bytes(bytes(raw)).lstrip('\ufeff')
    else:
        text = str(raw).lstrip('\ufeff')
    try:
        items = _find_list(load_json(text))
    except (ValueError, RecursionError):
        return None
    items = [x for x in items if isinstance(x, dict)]
    if not items or not all('code' in _lower_keys(x) for x in items):
        return None
    labelled = [_timeline_labels(x) for x in items]
    if any(labels is None for labels in labelled) or not any(labelled):
        return None
    root = ET.Element('file')
    holder = ET.SubElement(root, 'ALL_INSTANCES')
    for item, labels in zip(items, labelled):
        node = ET.SubElement(holder, 'instance')
        low = _lower_keys(item)
        for key in _TIMELINE_FIXED:
            if key in low and not isinstance(low[key], (dict, list)):
                ET.SubElement(node, key if key != 'id' else 'ID').text = _scalar(low[key])
        extra = [(str(k).strip(), v) for k, v in item.items() if str(k).strip().lower() not in
                 (*_TIMELINE_FIXED, *_TIMELINE_LABEL_KEYS) and not isinstance(v, (dict, list))]
        for group, value in [*extra, *labels]:
            label = ET.SubElement(node, 'label')
            if group:
                ET.SubElement(label, 'group').text = _scalar(group)
            ET.SubElement(label, 'text').text = _scalar(value)
    return ET.tostring(root, encoding='unicode')
