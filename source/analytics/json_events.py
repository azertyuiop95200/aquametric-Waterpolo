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
"""
import csv
import io
import json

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
}
_EVEN_SITUATIONS = ('jeu_place', 'superiorite', 'inferiorite', 'contre_attaque')
_LIST_KEYS = ('events', 'actions', 'evenements', 'événements', 'instances', 'data', 'rows', 'items', 'records')


def is_json_events(raw) -> bool:
    """Vrai pour un document qui commence (après BOM / blancs) par « [ » ou « { »."""
    head = raw[:64] if isinstance(raw, (bytes, bytearray)) else str(raw)[:64].encode('utf-8', 'ignore')
    head = head.lstrip(b'\xef\xbb\xbf').lstrip()
    return head[:1] in (b'[', b'{')


def _scalar(value):
    if value is None:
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
    for key, value in item.items():
        key = str(key).strip()
        if isinstance(value, dict):
            # {"team": {"name": "Lyon", "id": 3}} -> « team » = Lyon (le nom porte le sens), « team id » = 3.
            named = next((k for k in value if str(k).strip().lower() in _NAME_KEYS), None)
            pairs = [(key if k == named else f'{key} {k}'.strip(), v) for k, v in value.items()]
        else:
            pairs = [(key, value)]
        for name, val in pairs:
            if isinstance(val, dict):
                continue  # deuxième niveau : métadonnées, pas lu
            if isinstance(val, list):
                simple = [_scalar(v) for v in val if not isinstance(v, (dict, list)) and _scalar(v)]
                simple = list(dict.fromkeys(simple))
                if len(simple) > 1:
                    clash = clash or (name, simple)
                    continue
                val = simple[0] if simple else ''
            out[name] = _scalar(val)
    return out, clash


def _flag_key(name, penalty=False):
    known = (*FLAG_SITUATIONS, *PENALTY_FLAGS) if penalty else FLAG_SITUATIONS
    compact = ''.join(ch for ch in str(name).lower() if ch.isalpha())
    if compact in known:
        return compact
    return compact[2:] if compact.startswith('is') and compact[2:] in known else None


def _bool_items(item):
    """(colonne aplatie, nom affiché, valeur) des booléens de l'objet, y compris un niveau imbriqué (P2-146 :
    « context: {powerPlay: true} » -> colonne « context powerPlay », drapeau « powerPlay »)."""
    out = []
    for key, value in item.items():
        key = str(key).strip()
        if isinstance(value, bool):
            out.append((key, key, value))
        elif isinstance(value, dict):
            named = next((k for k in value if str(k).strip().lower() in _NAME_KEYS), None)
            for k, v in value.items():
                if isinstance(v, bool) and k != named:
                    out.append((f'{key} {k}'.strip(), str(k).strip(), v))
    return out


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


def _apply_flags(item, line, sit_col):
    """Drapeaux booléens de l'objet -> situation ; renvoie un motif de rejet ou None. Les drapeaux lus sont retirés."""
    flags = {}
    shot = _is_shot(line)
    for column, key, value in _bool_items(item):
        flag = _flag_key(key, penalty=shot)
        if flag:
            line.pop(column, None)
            if value:
                flags.setdefault(FLAG_SITUATIONS.get(flag, 'penalty'), []).append(key)
    if not flags:
        return None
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


def json_to_csv(raw, rejects=None) -> str:
    """Export JSON -> texte CSV (une ligne par objet, dans l'ordre du fichier). ValueError si illisible ou vide."""
    text = raw.decode('utf-8-sig', 'replace') if isinstance(raw, (bytes, bytearray)) else str(raw).lstrip('﻿')
    try:
        doc = json.loads(text)
    except (ValueError, RecursionError) as exc:
        raise ValueError(f'JSON illisible ({str(exc)[:80]})') from None
    items = _find_list(doc)
    if len(items) > MAX_EVENTS:
        raise ValueError(f"trop d'actions dans le fichier JSON (max {MAX_EVENTS})")
    rows, header = [], []
    flat = [(n, item, _flatten(item)) for n, item in enumerate(items, start=1) if isinstance(item, dict)]
    names = list(dict.fromkeys(k for _, _, (line, _) in flat for k in line))
    flag_cols = {col for _, item, _ in flat for col, k, _v in _bool_items(item) if _flag_key(k, penalty=True)}
    has_flags = bool(flag_cols)
    sit_cols = _situation_columns([k for k in names if k not in flag_cols]) if has_flags else []
    sit_col = sit_cols[0] if sit_cols else 'situation'
    for number, item, (line, clash) in flat:
        if clash:
            if rejects is not None:
                rejects.append(f"action n° {number} : plusieurs valeurs pour « {clash[0]} » "
                               f"({', '.join(clash[1])[:60]}) — à corriger dans l'export")
            continue
        problem = _apply_flags(item, line, sit_col) if has_flags else None
        if problem:
            if rejects is not None:
                rejects.append(f"action n° {number} : {problem} — à corriger dans l'export")
            continue
        if not any(line.values()):
            continue
        for key in line:
            if key not in header:
                header.append(key)
        rows.append(line)
    if not rows:
        raise ValueError("aucune action lisible dans ce fichier JSON")
    out = io.StringIO()
    writer = csv.writer(out, lineterminator='\n')
    writer.writerow(header)
    for line in rows:
        writer.writerow([line.get(c, '') for c in header])
    return out.getvalue()
