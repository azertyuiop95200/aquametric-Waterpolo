"""Lecture d'exports JSON d'événements (P2-140 : outils de codage qui exportent en JSON plutôt qu'en CSV).

Pur Python. Formes lues : une liste d'objets (``[{...}, {...}]``) ou un objet qui contient UNE liste d'objets
(clé « events », « actions », « data »…, ou la seule liste d'objets du document). Chaque objet devient une ligne
CSV dont les colonnes sont ses clés ; la ligne passe ensuite par la même lecture que les CSV (synonymes
d'en-têtes et de vocabulaire, validation, rejets listés) : rien n'est deviné ici.

- un sous-objet est aplati d'un niveau (``{"team": {"name": "Lyon"}}`` -> colonne « team name ») ;
- une liste de valeurs simples à un seul élément est lue comme cette valeur ; à plusieurs éléments, l'objet est
  rejeté et listé (deux joueuses, deux issues : jamais choisi) ;
- un objet sans aucune valeur simple est ignoré (métadonnées).
"""
import csv
import io
import json

MAX_EVENTS = 5000
_NAME_KEYS = ('name', 'nom', 'label', 'value', 'valeur')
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
    for number, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            continue
        line, clash = _flatten(item)
        if clash:
            if rejects is not None:
                rejects.append(f"action n° {number} : plusieurs valeurs pour « {clash[0]} » "
                               f"({', '.join(clash[1])[:60]}) — à corriger dans l'export")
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
