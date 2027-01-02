"""Pont entre l'appli AquaMetric (Event, EventContext, Player) et le moteur statistique.

Pur Python (aucun import FastAPI/SQLAlchemy) pour rester testable isolément.
"""
import collections
import csv
import math
import re

from .translit import fold_ascii
import io
from pathlib import PurePath
from contextvars import ContextVar

# P2-689 : lignes brutes des lignes rejetées, pour proposer de les coder à la main (page de codage pré-remplie).
# L'appelant pose un dict ; `_merge_rows` y range {« fichier, ligne N : » : champs bruts}. Aucun effet sinon.
REJECTED_ROW_FIELDS = ('periode', 'chrono', 'equipe', 'joueur', 'type', 'issue')
REJECTED_ROWS: ContextVar = ContextVar('aquametric_rejected_rows', default=None)
# P2-1400 : l'appelant pose une liste ; `_merge_rows` y range les instants vidéo relatifs retirés faute de calage de
# leur partie (P1-317) : {partie, video_rel, periode, chrono, equipe, joueur, type, issue}. Aucun effet sinon.
PENDING_KEY_FIELDS = ('periode', 'chrono', 'equipe', 'joueur', 'type', 'issue')
PENDING_PART_INSTANTS: ContextVar = ContextVar('aquametric_pending_part_instants', default=None)
# P1-1462 : l'appelant pose un lecteur à la demande (``services.scoreboard_on_demand.BoardReader``) : appelé avec
# l'instant vidéo d'une ligne datée par le seul temps vidéo quand aucune lecture du tableau ne l'encadre ; il rend des
# lectures RÉELLES [(seconde, période, chrono)] relues sur la vidéo, ajoutées aux lectures. Aucun effet sinon.
BOARD_READER: ContextVar = ContextVar('aquametric_board_reader', default=None)


def rejected_row_for(error: str, sink: dict | None):
    """Champs bruts de la ligne d'un message de rejet « fichier, ligne N : … » (None si inconnue)."""
    if not sink or not isinstance(error, str):
        return None
    head, sep, _ = error.partition(' : ')
    return sink.get(head + ' :') if sep else None

from analytics.events import period_length, NOT_CODED, cap_ref, ISSUE_LABEL, PERIOD_S, SITUATION_LABEL, TYPE_LABEL, coded_label, SHOT_ISSUES, POSSESSION_ISSUES, SHOOTOUT, SITUATIONS, OPPONENT_LOGGED_TYPES, TYPES, load_events, missing_regular_periods, period_label, shootout_summary, split_shootout, drop_outside_positions
from analytics.xlsx_import import is_workbook, is_xlsx, xlsx_sheets, xlsx_to_csv
from analytics.timeline_xml import UNUSED_MARKERS, is_empty_timeline_xml, is_timeline_xml, timeline_to_csv
from analytics.json_events import is_json_events, json_timeline_xml, json_to_csv

COLS = ['periode', 'chrono', 'equipe', 'joueur', 'type', 'issue', 'situation', 'x', 'y', 'joueur2', 'video_s', 'note',
        'gardienne', 'nom', 'zone', 'nom_gardienne', 'nom_joueur2']
MAX_EVENTS = 3000
MAX_TIMELINE = 600

# Événements vérifiés de l'appli -> (type, issue, équipe relative à la perspective)
APP_MAP = {
    'goal': ('tir', 'but', 'same'), 'shot_on_target': ('tir', 'arret', 'same'),
    'shot_off_target': ('tir', 'hors_cadre', 'same'), 'shot_blocked': ('tir', 'contre', 'same'),
    'block': ('contre', '', 'same'), 'interception': ('interception', '', 'same'),
    'turnover': ('perte', '', 'same'), 'bad_pass': ('perte', '', 'same'),
    'exclusion_committed': ('exclusion', '', 'same'), 'exclusion': ('exclusion', '', 'same'),
    'exclusion_earned': ('exclusion', '', 'other'),
    'penalty_committed': ('penalty_concede', '', 'same'), 'penalty_earned': ('penalty_concede', '', 'other'),
    'pass_complete': ('passe', 'reussie', 'same'), 'duel_won': ('duel', 'gagne', 'same'),
    'duel_lost': ('duel', 'perdu', 'same'), 'foul': ('faute', '', 'same'),
}
PHASE_MAP = {'power_play': 'superiorite', 'penalty_kill': 'inferiorite', 'counterattack': 'contre_attaque',
             'centre_play': 'centre'}


_REJECTED_GOAL_ISSUES = {'but', 'buts', 'goal', 'goals', 'gol'}


_ACTION_KEY = ('periode', 'chrono', 'equipe', 'joueur', 'type', 'issue', 'situation')


def same_rejected_action(error, fields, seen):
    """P2-2673 (sonde 707 `sonde_un_fichier_pause.py --pause 60 --pause-board blank --q3-codage --reimport-after-parts
    --duree 7`) : la même action rejetée deux fois dans un import, par deux SOURCES différentes (ligne du codage existant
    et même ligne du fichier réimporté, « codage existant, ligne 3 » et « Match.xml, ligne 3 ») : vrai pour la seconde
    (comptée une fois : « Dont 3 buts (Lille 2) » pour un seul but de Lille rejeté). Deux lignes identiques d'un MÊME
    fichier restent comptées (doublon du fichier, pas du rejet). ``seen`` : dict tenu par l'appelant."""
    if not isinstance(fields, dict) or not isinstance(error, str):
        return False
    key = tuple(str(fields.get(k) or '').strip().lower() for k in _ACTION_KEY)
    if not any(key):
        return False
    source = error.partition(' : ')[0].partition(', ligne')[0].strip()
    first = seen.get(key)
    if first is None:
        seen[key] = source
        return False
    return first != source


def rejected_shots(errors, sink):
    """P1-716 : tirs parmi les lignes rejetées d'un import, par équipe ({'A': {'tirs', 'non_marques'}, ...}).

    Un tir rejeté (issue ambiguë « raté », « tir cadré » sans issue, chrono illisible…) manque au nombre de tirs, à la
    réussite et au cadrage de son équipe. Les rejets ne touchant que des tirs NON marqués (« raté », « manqué »…),
    la réussite au tir affichée est alors SURESTIMÉE : le rapport doit le dire, pas seulement « N lignes rejetées »."""
    shot_types = {'tir'} | FAILED_SHOT_TYPES | FAILED_PENALTY_TYPES | ON_TARGET_TYPES | set(SITUATION_SHOT_TYPES)
    out = {}
    seen = {}
    for err in errors or []:
        fields = rejected_row_for(err, sink)
        if not fields or fields.get('type') not in shot_types or same_rejected_action(err, fields, seen):  # P2-2673
            continue
        team = fields.get('equipe') if fields.get('equipe') in ('A', 'B') else '?'
        missed = (fields['type'] in (FAILED_SHOT_TYPES | FAILED_PENALTY_TYPES) or fields.get('issue') in _FAILED_SHOT_WORDS
                  or AMBIGUOUS_SHOT_ISSUES.get(fields.get('issue')) == _DISALLOWED  # P2-774 : but refusé = non marqué
                  or (fields['type'] == 'tir' and fields.get('issue') in _BINARY_NO | {'m'}))  # P2-776 / P2-781
        d = out.setdefault(team, {'tirs': 0, 'non_marques': 0})
        d['tirs'] += 1
        d['non_marques'] += bool(missed)
        # P3-2171 : but rejeté (issue « but » connue) : le SCORE codé de l'équipe est calculé sans lui (clé posée
        # seulement s'il y en a un)
        if not missed and str(fields.get('issue') or '').strip().lower() in _REJECTED_GOAL_ISSUES:
            d['buts'] = d.get('buts', 0) + 1
        cap = str(fields.get('joueur') or '').strip()[:12]
        if missed and cap and len(d.setdefault('bonnets_non_marques', [])) < 14:
            d['bonnets_non_marques'].append(cap)  # P1-716 (c) : réussite individuelle de ces tireuses surestimée
    return out


def rows_to_csv(rows):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLS, extrasaction='ignore', lineterminator='\n')
    w.writeheader()
    for r in rows:
        w.writerow({c: '' if r.get(c) is None else str(r.get(c))[:300] for c in COLS})
    return buf.getvalue()


def validate_payload(payload, period_s=None, overtime_s=None):
    """Données envoyées par la page de codage -> (lignes nettoyées, erreurs). Lève ValueError si structure invalide.

    Durées de période : celles envoyées avec le codage (duree_periode / duree_prolongation), sinon celles réglées
    pour le match (``period_s`` / ``overtime_s``), sinon 8 min — un chrono valide d'une période longue n'est pas refusé.
    """
    if not isinstance(payload, dict) or not isinstance(payload.get('events'), list):
        raise ValueError('Format attendu : {"events": [...], "equipes": [A, B]}')
    events = payload['events']
    if len(events) > MAX_EVENTS:
        raise ValueError(f'Trop d\'événements (max {MAX_EVENTS}).')
    if not all(isinstance(e, dict) for e in events):
        raise ValueError('Chaque événement doit être un objet.')
    from analytics.events import parse_period_length
    period_s = parse_period_length(payload.get('duree_periode')) or period_s or PERIOD_S
    if 'duree_prolongation' in payload:
        overtime_s = parse_period_length(payload.get('duree_prolongation'))
    text = rows_to_csv(events)
    parsed, errors = load_events(text, period_s=period_s, overtime_s=overtime_s)
    names = payload.get('equipes') or []
    names = [str(n).strip()[:80] for n in names][:2] if isinstance(names, list) else []
    return text, parsed, errors, names


def _clock_from_second(second, period_s=480):
    s = max(0.0, float(second or 0))
    periode = min(4, int(s // period_s) + 1)
    rem = period_s - (s - (periode - 1) * period_s)
    rem = max(0.0, min(float(period_s), rem))
    return periode, f'{int(rem // 60)}:{int(rem % 60):02d}'


def even_period_bounds(events, period_s=480):
    """P1-156 : sans fenêtres détectées au tableau, vidéo plus longue que 4 périodes de jeu effectif (arrêts de jeu,
    pauses) -> 4 fenêtres égales de 0 au dernier événement, au lieu de tranches fixes de la durée d'une période qui
    entassaient tout ce qui suit la 32e minute de vidéo en P4 à 0:00 (instants identiques, « doublons probables »,
    périodes faussées). Approximation, dite dans le bandeau. Vidéo courte (≤ 4 périodes) : [] = tranches fixes."""
    seconds = []
    for e in events or []:
        try:
            seconds.append(float(getattr(e, 'second', 0) or 0))
        except (TypeError, ValueError):
            continue
    last = max(seconds, default=0.0)
    if last <= 4 * float(period_s or 480):
        return []
    q = last / 4
    return [(i * q, (i + 1) * q) for i in range(4)]


def complete_period_bounds(bounds, events):
    """P1-157 : 2 ou 3 fenêtres de périodes détectées au tableau, mais des événements bien après la dernière (au moins la
    moitié d'une fenêtre moyenne) : avant, ils étaient tous mis dans la dernière période détectée à 0:00. Les périodes
    manquantes (jusqu'à 4) se partagent à parts égales le temps restant jusqu'au dernier événement (approximation, dite
    dans le bandeau). Renvoie (bornes, nombre de fenêtres ajoutées)."""
    read_numbers = getattr(bounds, 'numbers', None)
    bounds = bounds if isinstance(bounds, PeriodBounds) else list(bounds or [])
    if not 2 <= len(bounds) < 4:
        return bounds, 0
    seconds = []
    for e in events or []:
        try:
            seconds.append(float(getattr(e, 'second', 0) or 0))
        except (TypeError, ValueError):
            continue
    last_end = bounds[-1][1]
    mean = sum(b - a for a, b in bounds) / len(bounds)
    tail = max(seconds, default=0.0) - last_end
    if tail < 0.5 * mean:
        return bounds, 0
    numbers = list(read_numbers or range(1, len(bounds) + 1))
    # P1-336 : périodes numérotées au tableau (ex. P3, P4) : seules les périodes APRÈS la dernière lue manquent.
    missing = 4 - numbers[-1]
    if missing <= 0:
        return bounds, 0
    q = tail / missing
    out = PeriodBounds(list(bounds) + [(last_end + i * q, last_end + (i + 1) * q) for i in range(missing)])
    out.numbers = numbers + [numbers[-1] + i + 1 for i in range(missing)]
    return out, missing


class PeriodBounds(list):
    """Fenêtres vidéo [(début, fin)] des périodes détectées ; ``numbers`` = numéro de période de chaque fenêtre
    (lu au tableau), ou None (alors la 1re fenêtre est P1, la 2e P2…)."""
    numbers = None


def _period_number(value):
    """Numéro de période 1–4 d'une fenêtre détectée (« 3 », « P3 », « Q3 », « Période 3 ») ; None sinon."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if 1 <= value <= 4 else None
    m = re.fullmatch(r'\s*(?:p|q|période|periode|period)?\s*([1-4])\s*', str(value or ''), re.I)
    return int(m.group(1)) if m else None


def usable_period_bounds(periods):
    """Bornes vidéo [(début, fin)] des périodes détectées, si elles sont complètes et ordonnées ; sinon [].

    P1-336 : quand chaque fenêtre porte son numéro lu au tableau (ex. vidéo de la 2e mi-temps : P3, P4), le
    résultat (``PeriodBounds``) garde ces numéros dans ``numbers`` : avant, la 1re fenêtre devenait toujours P1."""
    out = PeriodBounds()
    numbers = []
    for p in periods or []:
        try:
            start, end = float(p.get('start')), float(p.get('end'))
        except (TypeError, ValueError, AttributeError):
            return []
        if end <= start or (out and start < out[-1][1]):
            return []
        out.append((start, end))
        numbers.append(_period_number(p.get('number', p.get('label'))))
    if len(out) < 2:
        return []
    out = PeriodBounds(out[:4])
    numbers = numbers[:4]
    if all(n is not None for n in numbers) and all(b > a for a, b in zip(numbers, numbers[1:])):
        out.numbers = numbers
    return out


def _clock_from_bounds(second, bounds, period_s=480):
    """Période = fenêtre vidéo détectée qui contient l'instant (ou la plus proche avant lui) ;
    chrono réparti proportionnellement dans la fenêtre (ordre conservé, valeur approximative)."""
    s = max(0.0, float(second or 0))
    index = 0
    for i, (start, _end) in enumerate(bounds):
        if s >= start:
            index = i
    start, end = bounds[index]
    frac = min(1.0, max(0.0, (s - start) / (end - start)))
    rem = float(period_s) * (1 - frac)
    numbers = getattr(bounds, 'numbers', None)
    periode = numbers[index] if numbers and len(numbers) == len(bounds) else index + 1
    return periode, f'{int(rem // 60)}:{int(rem % 60):02d}'


def app_events_to_rows(events, period_bounds=None, period_s=480, readings=None):
    """Événements vérifiés de l'appli -> lignes du moteur. Équipe A = perspective 'for'.

    Le temps vidéo est converti en période/chrono par tranches de 8 min : c'est une
    approximation signalée dans le rapport (le chrono réel s'arrête à chaque coup de sifflet).
    ``period_bounds`` (voir ``usable_period_bounds``) : fenêtres vidéo des périodes détectées au tableau ;
    la période vient alors de ces fenêtres plutôt que du découpage fixe de 8 min.
    ``period_s`` : durée d'une période (jeunes 4 x 7 / 4 x 6), chrono jamais au-delà.
    ``readings`` (``scoreboard_clock.usable_readings``) : quand des lectures du tableau encadrent l'instant, la période
    et le chrono y sont LUS (P1-63) ; chaque ligne porte ``_horloge`` = 'tableau' ou 'approx'.
    """
    from analytics.scoreboard_clock import clock_at, clock_label
    rows = []
    for e in events:
        m = APP_MAP.get(getattr(e, 'event_type', ''))
        ctx = getattr(e, 'context_meta', None)
        persp = getattr(ctx, 'perspective', 'for') if ctx else 'for'
        if not m or persp not in ('for', 'against'):
            continue
        typ, issue, rel = m
        team = 'A' if persp == 'for' else 'B'
        if rel == 'other':
            team = 'B' if team == 'A' else 'A'
        player = getattr(e, 'player', None)
        cap = getattr(player, 'cap_number', None) if player is not None else None
        joueur = str(cap) if cap is not None else (getattr(player, 'name', '') if player is not None and rel == 'same' else '')
        board_period, board_clock, _why = clock_at(getattr(e, 'second', 0), readings) if readings else (None, None, '')
        if board_period is not None and board_clock <= period_s:
            periode, chrono, horloge = board_period, clock_label(board_clock), 'tableau'
        else:
            periode, chrono = (_clock_from_bounds(getattr(e, 'second', 0), period_bounds, period_s) if period_bounds
                               else _clock_from_second(getattr(e, 'second', 0), period_s))
            horloge = 'approx'
        phase = getattr(ctx, 'phase_tag', 'auto') if ctx else 'auto'
        rows.append(dict(periode=periode, chrono=chrono, equipe=team, joueur=joueur if rel == 'same' else '',
                         type=typ, issue=issue, situation=PHASE_MAP.get(phase, 'jeu_place') if typ == 'tir' else '',
                         joueur2=joueur if rel == 'other' else '', video_s=getattr(e, 'second', ''),
                         note=(getattr(e, 'note', '') or '')[:200], _horloge=horloge))
    return rows


MAX_IMPORT_FILES = 12
MAX_IMPORT_BYTES = 2_000_000


def sniff_delimiter(text):
    """Séparateur d'un fichier tabulaire lu sur sa première ligne : ';', ',' ou tabulation (P2-48).

    Excel « Texte Unicode (*.txt) » et le copier-coller d'un tableur produisent des tabulations ; avant,
    le fichier était lu comme une seule colonne et refusé (« colonnes obligatoires absentes »).
    Égalité = ',' (comportement historique).

    P3-96 : barre verticale « | » (exports de bases de données, tableaux copiés depuis un wiki / Markdown) — avant,
    fichier lu comme une seule colonne et refusé « colonnes obligatoires absentes ». Retenue seulement si elle
    sépare au moins 3 colonnes et domine strictement les autres séparateurs (un « | » dans un libellé ne change rien).
    """
    head = (text or '').lstrip('\ufeff').split('\n', 1)[0]
    counts = {',': head.count(','), ';': head.count(';'), '\t': head.count('\t')}
    best = max(counts.values())
    if head.count('|') >= 2 and head.count('|') > best:
        return '|'
    if not best:
        return ','
    for sep in (',', ';', '\t'):
        if counts[sep] == best:
            return sep
    return ','


_LONE_CR = re.compile(r'\r(?!\n)')


def _decode(raw):
    """Octets d'un fichier de stats -> texte ; fins de ligne « CR » seules (Excel pour Mac « CSV Macintosh »,
    P2-416) ramenées à « LF », sinon le lecteur CSV refusait tout le fichier (« new-line character seen… »)."""
    text = _decode_bytes(raw)
    return _LONE_CR.sub('\n', text) if '\r' in text else text


def _decode_bytes(raw):
    if isinstance(raw, str):
        return raw
    # Excel « Texte Unicode » = UTF-16 (avec BOM). Sans ce cas, cp1252 « réussissait » et donnait un texte
    # truffé de caractères nuls, refusé sans explication utile (P2-48).
    if raw[:2] in (b'\xff\xfe', b'\xfe\xff'):
        try:
            return raw.decode('utf-16')
        except UnicodeDecodeError:
            pass
    elif len(raw) >= 4 and raw[1:2] == b'\x00' and raw[3:4] == b'\x00' and raw[0:1] != b'\x00':
        try:
            return raw.decode('utf-16-le')
        except UnicodeDecodeError:
            pass
    try:
        return raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        pass
    # P2-416 : hors UTF-8, le fichier est en Windows-1252 (Excel Windows « CSV ») OU en Mac Roman (Excel pour Mac
    # « Valeurs séparées par des virgules ») ; les deux décodent sans erreur (ou presque), mais le mauvais choix
    # transforme « arrêt » en « arrt » / « à côté » en « ct » (ligne rejetée) et « Léa Hébert » en « La Hbert ».
    # Choix par plausibilité : lettres accentuées de la bonne casse au milieu des mots ; égalité = Windows-1252.
    try:
        win = raw.decode('cp1252')
    except UnicodeDecodeError:
        win = raw.decode('latin-1')
    # P2-418 : Excel en russe / serbe cyrillique / bulgare (Windows-1251) ou en grec (Windows-1253) : en-têtes lus
    # depuis P2-328 en UTF-8 seulement ; lus en Windows-1252, « Команда » devenait « Êîìàíäà » (fichier refusé).
    non_latin = _cyrillic_or_greek(raw, win)
    if non_latin is not None:
        return non_latin
    # P2-432 : Excel turc enregistre en Windows-1254 : lu en Windows-1250 / 1252, « Takım » devenait « Takým », « Şut »
    # « Ţut » / « Þut » (colonnes obligatoires « absentes », fichier entier refusé) et « Ayşe » « Ayţe ».
    # P2-434 : islandais (Windows-1252) — « þ ð » sont aussi les octets de « ş ğ » turcs et « ţ đ » d'Europe centrale :
    # « Þórður » devenait « Şórğur » (Windows-1254) et « Guðrún » « Guđrún » (Windows-1250).
    if _icelandic(raw):
        return win
    turkish = _turkish(raw)
    if turkish is not None:
        return turkish
    mac = raw.decode('mac_roman')
    central = _central_european(raw)
    # P2-417 : Excel en croate / serbe / hongrois / tchèque / polonais enregistre en Windows-1250 : lu en Windows-1252,
    # « Momčad » / « Igrač » / « Četvrtina » devenaient « Momèad » / « Igraè » / « Èetvrtina » (colonnes obligatoires
    # « absentes », fichier entier refusé) et « Đorđević » « Ðorðeviæ ».
    scores = {'win': _accent_score(win), 'mac': _accent_score(mac)}
    if central is not None and _accent_score(central) >= max(scores.values()):
        return central
    return mac if scores['mac'] > max(scores['win'], 0) else win


# Octets de lettres courantes en Europe centrale mais rares en Europe de l'Ouest (ć đ ł ą ő ű et capitales) et
# l'inverse (à ù ê ñ ã et capitales) : vote Windows-1250 / Windows-1252 (P2-417).
_CE_BYTES = frozenset(b'\xe6\xc6\xf0\xd0\xb3\xa3\xb9\xa5\xf5\xd5\xfb\xdb\xbc\xbe')
_WEST_BYTES = frozenset(b'\xe0\xc0\xf9\xd9\xea\xca\xf1\xd1\xe3\xc3\xe5\xc5')
_ASCII_VOWELS = frozenset(b'aeiouyAEIOUY')


# « ş Ş İ » en Windows-1254 = « þ Þ Ý » islandais en Windows-1252 et « ţ Ţ Ý » en Windows-1250 ; ces lettres décident
# du turc SAUF si un octet propre au tchèque, slovaque, croate, polonais ou roumain est présent (š ž ř ě č ů ł ą ć ş ă…).
_TURKISH_BYTES = frozenset(b'\xfe\xde\xdd')
_NOT_TURKISH_BYTES = frozenset(b'\x8a\x9a\x8e\x9e\xf8\xd8\xec\xcc\xe8\xc8\xf9\xd9\xb3\xa3\xb9\xa5\xe6\xc6'
                               b'\xba\xaa\xe3\xc3\xbe\xbc\xf5\xfb\x9d\x8d\xef\xcf\xf2\xd2')


# Islandais : « þ ð » (octets FE DE F0 D0) avec voyelles à accent aigu (á é í ó ú, jamais en turc) et sans aucune
# lettre propre au turc (ı İ ç) ni à l'Europe centrale (š ž č ř ě ł ą ş ă ő ű ť ď ň…).
_ICELANDIC_BYTES = frozenset(b'\xfe\xde\xf0\xd0')
_ACUTE_BYTES = frozenset(b'\xe1\xe9\xed\xf3\xfa\xc1\xc9\xcd\xd3\xda')
_NOT_ICELANDIC_BYTES = frozenset(b'\xfd\xdd\xe7\xc7') | (_NOT_TURKISH_BYTES - frozenset(b'\xe6\xc6'))


def _icelandic(raw):
    """P2-434 : vrai si le texte 8 bits est de l'islandais en Windows-1252 (et non du turc / de l'Europe centrale)."""
    present = set(raw)
    if not (present & _ICELANDIC_BYTES) or present & _NOT_ICELANDIC_BYTES:
        return False
    return any(b in _ACUTE_BYTES for b in raw)


def _turkish(raw):
    """P2-432 : texte décodé en Windows-1254 si « ş / Ş / İ » y figurent sans lettre d'une autre langue, sinon None."""
    present = set(raw)
    if not (present & _TURKISH_BYTES) or present & _NOT_TURKISH_BYTES:
        return None
    try:
        return raw.decode('cp1254')
    except UnicodeDecodeError:
        return None


def _central_european(raw):
    """Texte décodé en Windows-1250 si les octets accentués l'indiquent nettement, sinon None."""
    high = [b for b in raw if b >= 0x80]
    if not high:
        return None
    ce = sum(1 for b in high if b in _CE_BYTES)
    west = sum(1 for b in high if b in _WEST_BYTES)
    # « č » (octet de « è ») suivi d'une voyelle ou en fin de mot : courant en croate / serbe / tchèque (« ča »,
    # « Igrač »), jamais en français où « è » précède toujours une consonne (« père », « très »).
    caron = 0
    for i, b in enumerate(raw):
        if b in (0xe8, 0xc8):
            nxt = raw[i + 1] if i + 1 < len(raw) else 0x20
            alpha = chr(nxt).isalpha() if nxt < 0x80 else True
            caron += 1 if (nxt in _ASCII_VOWELS or not alpha) else -1
    # P2-427 : tchèque — « ř » (octet du « ø » danois) suivi de í / á / é (« při », « Jiří », « Dvořák », jamais en
    # danois / norvégien) et « ě » (octet du « ì » italien, toujours en fin de mot en italien) au milieu d'un mot.
    czech = 0
    for i, b in enumerate(raw[:-1]):
        nxt = raw[i + 1]
        if b in (0xf8, 0xd8) and nxt in (0xed, 0xe1, 0xe9, 0xcd, 0xc1, 0xc9):
            czech += 1
        elif b == 0xec and i and chr(raw[i - 1]).isalpha() and nxt < 0x80 and chr(nxt).isalpha():
            czech += 1
    # P2-433 : roumain — « ş » (octet du « º » ordinal, jamais entre deux lettres en Europe de l'Ouest) et « ţ » (octet du
    # « þ » islandais) avec « ă » (octet du « ã » portugais) : le roumain l'emporte sur le portugais / l'islandais.
    romanian = 0
    has_breve = any(b in (0xe3, 0xc3) for b in high)
    for i, b in enumerate(raw):
        prev = chr(raw[i - 1]) if i else ' '
        nxt = chr(raw[i + 1]) if i + 1 < len(raw) else ' '
        prev2 = chr(raw[i - 2]) if i > 1 else ' '
        # entre deux lettres, en début de mot (« Ştefan »), ou en fin d'un mot d'au moins deux lettres (« Mureş ») —
        # jamais « Nº » / « nº » / « 1º » (numéro, ordinal)
        if b in (0xba, 0xaa) and ((prev.isalpha() and nxt.isalpha()) or (nxt.isalpha() and not prev.isalnum())
                                  or (prev.isalpha() and prev2.isalpha() and prev.islower())):
            romanian += 2
        elif b in (0xfe, 0xde) and has_breve:
            romanian += 2
    if romanian:
        west -= sum(1 for b in high if b in (0xe3, 0xc3))
    if ce + max(caron, 0) + czech + romanian <= west:
        return None
    try:
        return raw.decode('cp1250')
    except UnicodeDecodeError:
        return None


_WORD = re.compile(r'[^\W\d_]+')
_SCRIPTS = (('cp1251', 0x0400, 0x04FF, set('аеиоуыэюяёАЕИОУЫЭЮЯЁ')),
            ('cp1253', 0x0370, 0x03FF, set('αεηιουωάέήίόύώϊϋΐΰΑΕΗΙΟΥΩΆΈΉΊΌΎΏ')))


def _cyrillic_or_greek(raw, win):
    """Texte décodé en Windows-1251 (cyrillique) ou Windows-1253 (grec) quand le décodage Windows-1252 n'est qu'une
    « soupe » de lettres accentuées (mots entiers sans aucune lettre ASCII, impossibles en langue d'Europe de l'Ouest),
    sinon None. Entre les deux alphabets : celui qui donne la proportion de voyelles la plus naturelle (≈ 40 %)."""
    accented = sum(1 for c in win if ord(c) >= 128 and c.isalpha())
    soup = sum(len(w) for w in _WORD.findall(win) if len(w) >= 3 and all(ord(c) >= 128 for c in w))
    if accented < 4 or soup < 0.6 * accented:
        return None
    best, best_gap = None, None
    for enc, lo, hi, vowels in _SCRIPTS:
        try:
            text = raw.decode(enc)
        except UnicodeDecodeError:
            continue
        letters = [c for c in text if ord(c) >= 128 and c.isalpha()]
        in_script = [c for c in letters if lo <= ord(c) <= hi]
        if not letters or len(in_script) < 0.9 * len(letters):
            continue
        gap = abs(sum(1 for c in in_script if c in vowels) / len(in_script) - 0.42)
        if best_gap is None or gap < best_gap:
            best, best_gap = text, gap
    return best


# Ponctuation typographique courante (Windows-1252) : neutre dans le score de plausibilité.
_TYPO_PUNCT = set('’‘“”–—…€«»°·•\xa0')


def _accent_score(text):
    """Plausibilité d'un décodage 8 bits : +1 par caractère non ASCII qui est une lettre de casse cohérente avec
    ses voisines (minuscule entre minuscules), −1 par symbole, caractère de contrôle ou majuscule au milieu d'un mot
    en minuscules ; ponctuation typographique neutre."""
    score = 0
    n = len(text)
    for i, ch in enumerate(text):
        if ord(ch) < 128 or ch in _TYPO_PUNCT:
            continue
        if not ch.isalpha():
            score -= 1
            continue
        prev = text[i - 1] if i else ''
        nxt = text[i + 1] if i + 1 < n else ''
        in_lower_word = (prev.isalpha() and prev.islower()) or (nxt.isalpha() and nxt.islower())
        upper_wrong = in_lower_word and ch.isupper() and prev.isalpha()
        # minuscule en tête d'un mot en capitales (« ƒQUIPE » = « ÉQUIPE » Mac Roman lu en Windows-1252)
        lower_wrong = ch.islower() and nxt.isalpha() and nxt.isupper() and (not prev.isalpha() or prev.isupper())
        score += -1 if (upper_wrong or lower_wrong) else 1
    return score


def _norm_name(value):
    # P1-901 : apostrophe typographique (Word, téléphone : « Faute d’attaque ») = apostrophe droite, plus effacée.
    text = fold_ascii(re.sub('[’‘ʼ´]', "'", str(value or '')))  # P2-328 : cyrillique / grec translittérés, plus effacés
    return ' '.join(text.replace('-', ' ').replace('_', ' ').split())


def person_key(value):
    """P2-471 : clé de rapprochement d'un NOM de joueuse insensible à l'ordre des mots et à la ponctuation de liste :
    « Marie Dupont », « DUPONT Marie », « Dupont, Marie » -> « dupont marie ». Aucune initiale n'est devinée
    (« Dupont M. » reste différent de « Dupont Marie »)."""
    return ' '.join(sorted(_norm_name(str(value or '').replace(',', ' ').replace(';', ' ')).replace('.', ' ').split()))


# P2-90 : colonne equipe « Home / Away » (« Domicile / Extérieur »…) : traduite seulement quand l'utilisateur a dit
# si SON équipe (A) recevait ; sans cette information, jamais devinée (ligne rejetée avec l'explication).
HOME_WORDS = ('home', 'domicile', 'dom', 'recevant', 'recevante', 'local', 'locaux', 'home team', 'hote', 'hotes')
AWAY_WORDS = ('away', 'exterieur', 'ext', 'visiteur', 'visiteurs', 'visiteuse', 'visiteuses', 'visitor', 'visitors',
              'away team', 'guest', 'guests', 'visitante', 'visitantes')
# P2-778 : initiales « H » (home) / « V » (visitor, visiteur) des feuilles américaines et « W » (white) : même lecture, et
# seulement avec le réglage « Notre équipe » (sinon refus expliqué, venue_hint). « D » (domicile ou dark ?) jamais lu.
HOME_WORDS += ('h',)
AWAY_WORDS += ('v',)
# P2-93 : même principe pour une colonne equipe en couleur de bonnet (« Blanc / Bleu », « White / Dark »).
WHITE_WORDS = ('blanc', 'blancs', 'blanche', 'blanches', 'white', 'whites', 'bonnet blanc', 'bonnets blancs')
DARK_WORDS = ('bleu', 'bleus', 'bleue', 'bleues', 'blue', 'blues', 'dark', 'fonce', 'fonces', 'noir', 'noirs', 'black',
              'bonnet bleu', 'bonnets bleus', 'bonnet fonce', 'bonnets fonces', 'bonnet noir', 'bonnets noirs')
WHITE_WORDS += ('w',)  # P2-778
# réglage -> (mots de NOTRE équipe A, mots de l'adversaire B)
VENUES = {'domicile': (HOME_WORDS, AWAY_WORDS), 'exterieur': (AWAY_WORDS, HOME_WORDS),
          'blanc': (WHITE_WORDS, DARK_WORDS), 'fonce': (DARK_WORDS, WHITE_WORDS)}


def parse_venue(value):
    """Réglage « notre équipe » d'un formulaire : domicile / exterieur / blanc / fonce (ou vide) ; ValueError sinon."""
    v = _norm_name(value).replace(' ', '')
    if v in ('', 'inconnu'):
        return ''
    for key, words in (('domicile', ('domicile', 'home')), ('exterieur', ('exterieur', 'away')),
                       ('blanc', ('blanc', 'white')), ('fonce', ('fonce', 'bleu', 'dark'))):
        if v in words:
            return key
    raise ValueError("« notre équipe » doit être « domicile », « exterieur », « blanc » ou « fonce » (ou vide).")


def team_aliases(name_a, name_b, venue=''):
    """Noms d'équipe -> 'A'/'B' pour les fichiers exportés avec les noms au lieu de A/B.

    Vide si les deux noms sont absents ou identiques une fois normalisés (aucune devinette).
    ``venue`` (``parse_venue``) : où jouait / quel bonnet portait l'équipe A ; ajoute alors la paire de mots
    correspondante (Home/Away, Domicile/Extérieur… ou Blanc/Bleu, White/Dark…). Sans ``venue``, jamais traduits.
    """
    a, b = _norm_name(name_a), _norm_name(name_b)
    out = {a: 'A', b: 'B'} if a and b and a != b else {}
    if venue in VENUES:
        ours, theirs = VENUES[venue]
        out.update({w: 'A' for w in ours})
        out.update({w: 'B' for w in theirs})
        if a and b and a != b:
            out[a], out[b] = 'A', 'B'  # un nom d'équipe exact garde la priorité
    return out


# P2-397 : mots de noms de club trop génériques pour désigner une équipe à eux seuls (« Natation », « Club »…).
_GENERIC_TEAM_WORDS = {
    'natation', 'nautique', 'nageurs', 'club', 'cercle', 'cercles', 'water', 'polo', 'waterpolo', 'wp', 'sn', 'cn', 'as',
    'us', 'asc', 'sc', 'ac', 'fc', 'rc', 'ogc', 'olympique', 'olympic', 'sport', 'sports', 'sportif', 'sportive', 'stade',
    'aquatique', 'aquatic', 'aquatics', 'team', 'equipe', 'pro', 'feminin', 'feminine', 'feminines', 'masculin',
    'masculine', 'dames', 'hommes', 'femmes', 'senior', 'seniors', 'espoirs', 'jeunes', 'de', 'du', 'des', 'la', 'le',
    'les', 'l', 'd', 'et', 'en', 'sur', 'ville', 'metropole', 'agglo', 'association', 'union', 'swimming', 'swim',
    'nuoto', 'natacion', 'pallanuoto', 'waterpolo', 'vk', 'csk', 'cnm', 'ufc',
    # P2-1267 : sigles / mots de forme juridique ou universitaire (« Lille UC », « Lille Université Club », « ASPTT Nancy »,
    # « ES Vitrolles ») : « LILLE UC » pour un match saisi « Lille » était refusé alors que « Granville WP » était lu.
    'uc', 'universite', 'universitaire', 'university', 'univ', 'etudiant', 'etudiants', 'asptt', 'es', 'ec', 'cs', 'ca',
    'sa', 'ss', 'ssd', 'asd'}


# P1-900 : colonne équipe écrite du point de vue du club (« Nous / Adversaire », « Nous / Eux ») : l'équipe A est TOUJOURS celle
# du compte (équipe du match, « Notre équipe »), B l'adversaire. Avant, tout le fichier était refusé (« ni A / B ni le nom exact »).
# « Us » n'est pas lu (« US … » est un sigle de club), « Elles » non plus.
OUR_WORDS = frozenset({'nous', 'notre equipe', 'notre club', 'nos joueuses', 'nos joueurs', 'mon equipe', 'mon club', 'we', 'ours',
                       'our team', 'own team', 'nosotros', 'nosotras', 'nuestro equipo', 'noi', 'nostra squadra'})
THEIR_WORDS = frozenset({'eux', 'adversaire', 'adversaires', 'adverse', 'adv', 'adv.', 'equipe adverse', 'l\'adversaire', 'them',
                         'opponent', 'opponents', 'opp', 'opp.', 'opposition', 'rival', 'rivales', 'avversario', 'avversari',
                         'avversarie', 'gegner'})


def _team_words(text):
    """P2-1267 : mots d'un nom d'équipe déjà normalisé, sigles à points recollés (« C.N. » -> « cn », « Univ. » -> « univ »)
    et apostrophe = séparation (« pays d'aix » = « pays d aix »)."""
    return text.replace('.', '').replace("'", ' ').split()


def short_team_name(value, aliases):
    """P2-397 : colonne équipe écrite avec un nom COURT du club (« Nice » pour un match « OGC Nice Natation – Lyon
    Natation Métropole ») -> 'A'/'B', seulement si les mots de la case forment une suite consécutive des mots du nom
    complet d'UNE SEULE des deux équipes, dont au moins un mot distinctif (≥ 4 lettres, pas « Natation », « Club »…).
    « Natation » (commun aux deux), « Lyon » si les deux noms le contiennent, un sigle (« LNM ») : None, jamais deviné."""
    name_key = _norm_name(value)
    if name_key in OUR_WORDS or name_key in THEIR_WORDS:  # P1-900 (un nom d'équipe exact est déjà lu avant)
        return 'A' if name_key in OUR_WORDS else 'B'
    words = _team_words(name_key)
    if not words or not any(len(w) >= 4 and w not in _GENERIC_TEAM_WORDS and not w.isdecimal() for w in words):
        return None
    venue_words = set(HOME_WORDS + AWAY_WORDS + WHITE_WORDS + DARK_WORDS)
    sides = set()
    for name, side in (aliases or {}).items():
        if side not in ('A', 'B') or name in venue_words or name in ('a', 'b') or name.startswith(ACRONYM_KEY):
            continue
        parts = _team_words(name)
        n = len(words)
        if parts == words:  # P2-1267 : même nom à la ponctuation près (« C.N. Marseille », « Pays d Aix Natation »)
            sides.add(side)
        if n < len(parts) and any(parts[i:i + n] == words for i in range(len(parts) - n + 1)):
            sides.add(side)
        # P1-900 : l'inverse, case plus LONGUE que le nom saisi (« Granville WP », « Nice Natation Féminines » pour « Granville »,
        # « Nice ») : seulement si ce qui dépasse n'est fait que de mots génériques (jamais un numéro : « Nice 2 » est une réserve).
        k = len(parts)
        if k < n and any(len(w) >= 4 and w not in _GENERIC_TEAM_WORDS and not w.isdecimal() for w in parts) and any(
                parts == words[i:i + k] and all(w in _GENERIC_TEAM_WORDS or w in ('f', 'h', 'fem') for w in words[:i] + words[i + k:])
                for i in range(n - k + 1)):
            sides.add(side)
    if len(sides) != 1:
        return None
    side = sides.pop()
    # P2-1267 : « Lille UC » pour un match « Lille – Lille Métropole » : les mots distinctifs de la case (« lille ») sont aussi
    # dans le nom de l'AUTRE équipe -> ambigu, refusé (avant : lu A dès que le reste était générique).
    key = {w for w in words if len(w) >= 4 and w not in _GENERIC_TEAM_WORDS and not w.isdecimal()}
    if any(side_b in ('A', 'B') and side_b != side and name not in venue_words and not name.startswith(ACRONYM_KEY)
           and key <= set(_team_words(name))
           for name, side_b in (aliases or {}).items()):
        return None
    return side


def padded_team_name(value, aliases):
    """P2-1295 : nom de FICHIER / de feuille fait du nom saisi d'une équipe suivi ou précédé de mots génériques de club seulement
    (« LILLE_UC.csv », « Granville WP.csv », « Lille Université Club.xlsx » pour un match « Lille – Granville ») -> 'A'/'B'.
    Jamais un nom plus COURT que celui saisi (« Nice.csv » pour « CN Nice » reste refusé, P2-53), jamais un numéro en plus
    (« Granville 2 » : réserve ?), jamais si les mots distinctifs sont aussi dans le nom de l'autre équipe (garde-fou P2-1267)."""
    side = short_team_name(value, aliases)
    if side not in ('A', 'B'):
        return None
    words = _team_words(_norm_name(value))
    venue_words = set(HOME_WORDS + AWAY_WORDS + WHITE_WORDS + DARK_WORDS)
    for name, s in (aliases or {}).items():
        if s != side or name in venue_words or name in ('a', 'b') or name.startswith(ACRONYM_KEY):
            continue
        parts = _team_words(name)
        k = len(parts)
        if k and k <= len(words) and any(parts == words[i:i + k] for i in range(len(words) - k + 1)):
            return side
    return None


# P2-1319 : sigle de club DÉCLARÉ à l'import (« LUC = notre équipe ») pour un match saisi avec des noms courts (« Lille – Granville ») :
# rangé dans le dictionnaire des noms d'équipe sous une clé que rien d'autre ne lit (« #sigle:luc »), et lu seulement par
# ``team_acronym`` (case en MAJUSCULES, comme un sigle trouvé dans le nom complet). Une joueuse « Luc » n'est donc jamais une équipe.
ACRONYM_KEY = '#sigle:'


def _acronym_code(value):
    """« LUC », « L.U.C. » -> « luc » (2 à 6 lettres ASCII en MAJUSCULES, points permis) ; '' sinon."""
    raw = str(value or '').strip()
    letters = raw.replace('.', '').replace(' ', '')
    if not (2 <= len(letters) <= 6 and letters.isalpha() and letters.isupper() and letters.isascii()):
        return ''
    if ' ' in raw and '.' not in raw:
        return ''
    return letters.lower()


def parse_declared_acronyms(values):
    """P2-1319 : déclarations « SIGLE=A|B » (une par sigle, envoyées par le formulaire) -> {sigle minuscule: 'A'/'B'}. Vide ou « SIGLE= »
    = non déclaré (« ni l'une ni l'autre »). Sigle mal formé, autre équipe, ou même sigle déclaré pour les deux équipes : ValueError."""
    out = {}
    for item in values if isinstance(values, (list, tuple)) else []:
        item = str(item or '').strip()
        if not item or '=' not in item:
            continue
        code, _, side = item.rpartition('=')
        code, side = code.strip(), side.strip().upper()
        if not code or not side:
            continue
        key = _acronym_code(code)
        if not key:
            raise ValueError(f"Sigle déclaré « {code[:20]} » : 2 à 6 lettres en majuscules attendues (ex. LUC).")
        if side not in ('A', 'B'):
            raise ValueError(f"Équipe déclarée « {side[:10]} » pour le sigle {code[:20]} : notre équipe (A) ou l'adversaire (B) attendus.")
        if out.get(key, side) != side:
            raise ValueError(f"Sigle {code[:20]} déclaré pour les deux équipes : un sigle désigne une seule équipe.")
        out[key] = side
    return out


def cleared_acronyms(values):
    """P2-1320 : sigles envoyés « non précisé » (« LUC= ») -> {'luc'} : efface un choix gardé d'un import précédent. Mal formé : ignoré."""
    out = set()
    for item in values if isinstance(values, (list, tuple)) else []:
        item = str(item or '').strip()
        if item.endswith('=') and _acronym_code(item[:-1].strip()):
            out.add(_acronym_code(item[:-1].strip()))
    return out


def with_declared_acronyms(aliases, declared):
    """P2-1319 : ``aliases`` (``team_aliases``) complété des sigles déclarés (``parse_declared_acronyms``) ; inchangé sans déclaration."""
    if not declared:
        return aliases
    out = dict(aliases or {})
    out.update({ACRONYM_KEY + code: side for code, side in declared.items()})
    return out


# P2-1311 : mots de liaison sautés par un sigle de club (« Cercle des Nageurs de Marseille » = CNM).
_ACRONYM_SKIP = frozenset({'de', 'du', 'des', 'la', 'le', 'les', 'l', 'd', 'et', 'en', 'sur', 'of', 'the'})


# P1-1342 : code de diffusion à 3 lettres dans la COLONNE ÉQUIPE (« GRA », « LIL ») pour un match saisi « Granville – Lille ».
# Mots courants d'un fichier de stats écrits en 3 majuscules : jamais pris pour un début de nom.
_PREFIX_STOP = frozenset({
    'per', 'fin', 'min', 'sec', 'set', 'tot', 'qua', 'dem', 'end', 'hal', 'ove', 'tim', 'sho', 'goa', 'but', 'sco', 'rep',
    'pau', 'mat', 'pro', 'att', 'def', 'hom', 'awa', 'vis', 'loc', 'ext', 'dom', 'tir', 'fau', 'exc', 'pos', 'pen', 'fou',
    'res', 'tem', 'jeu', 'par', 'cou', 'ser', 'gam', 'pla', 'nat', 'wat', 'pol', 'clu', 'con', 'arr', 'pas', 'rec', 'int',
    'blo', 'tec', 'sup', 'inf', 'gar', 'car', 'tea', 'equ', 'adv', 'opp', 'nou', 'eux', 'all', 'tou',
})


def _team_prefix_side(code, aliases):
    """P1-1342 : « gra » = 3 premières lettres d'un mot distinctif (≥ 4 lettres, pas un mot générique de club) du nom d'UNE seule
    équipe, et début d'aucun mot de l'autre équipe -> 'A'/'B' ; None sinon (« GRA » pour « Granville – Grasse » : jamais)."""
    if len(code) != 3 or code in _PREFIX_STOP:
        return None
    venue_words = set(HOME_WORDS + AWAY_WORDS + WHITE_WORDS + DARK_WORDS)
    starts = {}
    for name, side in (aliases or {}).items():
        if side not in ('A', 'B') or name in venue_words or name in ('a', 'b') or name.startswith(ACRONYM_KEY):
            continue
        for w in _team_words(name):
            if w.startswith(code):
                starts.setdefault(side, set()).add(w)
    if len(starts) != 1:
        return None
    side, words = next(iter(starts.items()))
    if not any(len(w) >= 4 and w not in _GENERIC_TEAM_WORDS for w in words):
        return None
    return side


def team_acronym(value, aliases, *, prefix=False):
    """P2-1311 : colonne équipe écrite avec le SIGLE du club (« LUC », « L.U.C. », « GWP », « CNM ») quand le nom saisi pour le
    match est le nom COMPLET dont ce sigle est exactement l'initiale de chaque mot (mots de liaison sautés : « Cercle des
    Nageurs de Marseille » = CNM) -> 'A'/'B'. Conditions (rien deviné sinon) : case en MAJUSCULES, 3 à 6 lettres, sigle d'UNE
    SEULE des deux équipes (au moins 3 mots), et jamais un mot du nom de l'autre équipe. Un match saisi « Lille – Granville »
    ne lit donc jamais « LUC » (aucun nom complet pour le justifier)."""
    raw = str(value or '').strip()
    letters = raw.replace('.', '').replace(' ', '')
    code = _acronym_code(raw)  # « L U C » : non ; « L. U. C. » : oui
    if not code or (len(letters) < 3 and (aliases or {}).get(ACRONYM_KEY + code) not in ('A', 'B')):
        return None
    key = code
    declared = (aliases or {}).get(ACRONYM_KEY + key)
    if declared in ('A', 'B'):  # P2-1319 : sigle déclaré à l'import par l'utilisatrice
        return declared
    venue_words = set(HOME_WORDS + AWAY_WORDS + WHITE_WORDS + DARK_WORDS)
    sides, words_by_side = set(), {}
    for name, side in (aliases or {}).items():
        if side not in ('A', 'B') or name in venue_words or name in ('a', 'b') or name.startswith(ACRONYM_KEY):
            continue
        parts = _team_words(name)
        words_by_side.setdefault(side, set()).update(parts)
        kept = [w for w in parts if w not in _ACRONYM_SKIP]
        if len(kept) >= 3 and ''.join(w[0] for w in kept) == key:
            sides.add(side)
    if len(sides) != 1:
        # P1-1342 : colonne équipe seulement (``prefix=True``) : « GRA » / « LIL » pour « Granville » / « Lille ».
        return _team_prefix_side(key, aliases) if prefix and not sides and len(letters) == 3 and '.' not in raw else None
    side = sides.pop()
    if any(key in words for s, words in words_by_side.items() if s != side):
        return None
    return side


def upper_words(raw):
    """P2-1315 : mots écrits entièrement en MAJUSCULES dans ``raw`` (« LUC Shot » -> {'luc'}), sous leur forme normalisée : seuls
    ceux-là peuvent être lus comme sigle de club (``team_acronym``) une fois la case passée en minuscules."""
    out = set()
    for word in re.split(r"[\s_\-–—:|/#()]+", str(raw or '')):
        letters = word.replace('.', '')
        if letters.isalpha() and letters.isupper():
            out.add(_norm_name(letters))
    return frozenset(out)


def acronym_sides(raw, aliases):
    """P2-1316 : {mot normalisé: 'A'/'B'} des sigles de club écrits en MAJUSCULES dans ``raw`` (« Buts LUC », « Statistiques GWP »)
    et lus par ``team_acronym`` (nom complet saisi pour le match) ; {} sinon."""
    if not aliases:
        return {}
    found = {w: team_acronym(w.upper(), aliases) for w in upper_words(raw)}
    return {w: s for w, s in found.items() if s in ('A', 'B')}


def _upper_in(word, raw):
    """P2-1315 : ``word`` (normalisé) écrit en majuscules, comme mot entier, dans ``raw``."""
    return word in upper_words(raw)


def venue_hint(value):
    """Explication quand la colonne equipe contient « Home »/« Away » sans que l'utilisateur ait dit où il jouait."""
    v = _norm_name(value)
    if v in HOME_WORDS or v in AWAY_WORDS:
        return (f"équipe « {value} » : indiquer si votre équipe jouait à domicile ou à l'extérieur (champ « Notre "
                "équipe ») pour traduire domicile / extérieur en A / B — jamais deviné")
    if v in WHITE_WORDS or v in DARK_WORDS:
        return (f"équipe « {value} » : indiquer la couleur de bonnet de votre équipe (champ « Notre équipe ») pour "
                "traduire blanc / foncé en A / B — jamais deviné")
    return ''


# P2-1270 : action sans équipe dans un fichier dont l'équipe est lue dans la case de type ou de joueuse (« LILLE UC #7 ») : avant,
# « equipe doit être A ou B » sans dire que c'est la case qui ne nommait pas une équipe du match.
_NO_TEAM_HINT = ("équipe absente : ni colonne équipe remplie, ni nom d'une des deux équipes du match reconnu dans la case de type "
                 "ou de joueuse — corriger la case (ou les noms d'équipe du match) puis réimporter ; jamais devinée")


def unknown_team_hint(value):
    """P2-390 : colonne equipe remplie d'un nom qui n'est ni A / B ni le nom exact d'une des deux équipes saisies pour
    le match (match créé « Marseille – Toulouse », fichier écrit « Lyon » / « Nice ») : « equipe doit être A ou B » ne
    disait pas que c'est le NOM qui ne correspondait pas. Rien n'est deviné : la ligne reste refusée."""
    v = str(value or '').strip()
    if not v or _norm_name(v) in ('a', 'b'):
        return ''
    if v == BOTH_TEAMS:  # P1-904
        return ("les deux colonnes d'équipe sont remplies pour une seule action : laquelle l'a faite ? — garder un seul côté, "
                "ou écrire une ligne par action")
    letters = v.replace('.', '').replace(' ', '')
    if 2 <= len(letters) <= 6 and letters.isalpha() and letters.isupper():
        # P2-1311 : sigle de club (« LUC ») : il n'est lu que si le nom COMPLET du club est saisi pour le match (team_acronym).
        return (f"équipe « {v[:40]} » : ni A / B ni le nom d'une des deux équipes saisies pour le match — si c'est le sigle "
                "d'un club, saisir pour le match son nom complet (« Lille Université Club » pour LUC : le sigle est alors lu), "
                "ou déclarer à l'import l'équipe de ce sigle, ou corriger la colonne équipe du fichier, puis réimporter ; jamais deviné")
    return (f"équipe « {v[:40]} » : ni A / B ni le nom exact d'une des deux équipes saisies pour le match — corriger "
            "les noms d'équipe du match (ou la colonne équipe du fichier) puis réimporter ; jamais deviné")


# Vocabulaire d'autres outils / feuilles (accents, espaces, anglais) -> vocabulaire du codage.
# Seules des équivalences sans ambiguïté sont listées ; toute autre valeur est conservée telle quelle
# et la validation la rejette (ligne listée), rien n'est deviné.
TYPE_SYNONYMS = {
    'shot': 'tir', 'tirs': 'tir', 'pass': 'passe', 'passes': 'passe', 'turnover': 'perte', 'balle_perdue': 'perte',
    'steal': 'interception', 'steal_ball': 'interception', 'ball_steal': 'interception',  # P2-656
    'block': 'contre', 'blocked_shot': 'contre', 'timeout': 'temps_mort',
    'time_out': 'temps_mort', 'team_timeout': 'temps_mort', 'team_time_out': 'temps_mort',  # P2-646
    'timeout_(team)': 'temps_mort', 'time_out_(team)': 'temps_mort', 'time-out_(team)': 'temps_mort',  # P2-652
    # P2-652 : ballon emmené sous l'eau quand la joueuse est attaquée (faute ordinaire de l'attaquante, règles World
    # Aquatics : le ballon passe à l'adversaire) = perte de balle.
    'ball_under': 'perte', 'ball_under_water': 'perte', 'ball_underwater': 'perte', "ballon_sous_l'eau": 'perte',
    'ballon_sous_l_eau': 'perte', 'ballon_sous_leau': 'perte', 'ballon_sous_l’eau': 'perte',
    'exclusion_foul': 'exclusion', 'ordinary_foul': 'faute', 'foul': 'faute',
    'swim_off': 'sprint', 'sprint_gagne': 'sprint', 'penalty_foul': 'penalty_concede', 'penalty_concede': 'penalty_concede',
    # P2-50 : autres écritures courantes (pluriels d'export, anglais, français long). « goal » = « but » = tir réussi.
    'goal': 'but', 'goals': 'but', 'shots': 'tir', 'turnovers': 'perte', 'perte_de_balle': 'perte',
    'ballon_perdu': 'perte', 'steals': 'interception', 'interceptions': 'interception', 'blocks': 'contre',
    'ejection': 'exclusion', 'exclusions': 'exclusion', 'exclusion_temporaire': 'exclusion',
    'faute_ordinaire': 'faute', 'faute_simple': 'faute', 'fautes': 'faute', 'timeouts': 'temps_mort',
    'temps_morts': 'temps_mort', 'swimoff': 'sprint', 'sprints': 'sprint', 'possessions': 'possession',
    'sub_in': 'entree', 'substitution_in': 'entree', 'player_in': 'entree', 'sub_out': 'sortie',
    'substitution_out': 'sortie', 'player_out': 'sortie',
    # P2-54 : « kick out » = exclusion (argot anglophone), « lost ball » = perte.
    'kick_out': 'exclusion', 'kickout': 'exclusion', 'kick_outs': 'exclusion', 'lost_ball': 'perte',
    'lost_balls': 'perte',
    # P2-89 : écritures françaises de feuilles de club (exclusion de 20 s ; nage d'engagement = sprint de début de période).
    'exclusion_20s': 'exclusion', 'exclusion_20_s': 'exclusion', 'exclusion_20': 'exclusion',
    'exclusion_20_secondes': 'exclusion', 'engagement': 'sprint', 'nage_d_engagement': 'sprint', "nage_d'engagement": 'sprint',
    # P2-99 : écritures anglaises d'exports (« Penalty conceded », « Ball lost », « Shot clock violation » = perte de
    # balle par dépassement des 30 s, « Sprint won », « Shot on goal » = tir dont l'issue est dans la colonne issue).
    'penalty_conceded': 'penalty_concede', 'penalty_committed': 'penalty_concede', 'penalties_conceded': 'penalty_concede',
    'ball_lost': 'perte', 'balls_lost': 'perte', 'shot_clock_violation': 'perte', 'shot_clock_violations': 'perte',
    'violation_30s': 'perte', 'violation_des_30_s': 'perte', 'sprint_won': 'sprint', 'sprints_won': 'sprint',
    'swim_off_won': 'sprint', 'swimoff_won': 'sprint', 'shot_on_goal': 'tir', 'shot_at_goal': 'tir',
    'shots_on_goal': 'tir',
    # P2-402 : « Field block » (contre d'une joueuse de champ, feuilles NCAA / USA WP), « Shot attempt » (tir, issue en
    # colonne issue). « Attempt » seul (tir ou passe ?) reste refusé.
    'field_block': 'contre', 'field_blocks': 'contre', 'shot_attempt': 'tir', 'shot_attempts': 'tir',
    # P2-113 : écritures françaises de feuilles de club. « Bloc » = contre (anglicisme courant) ; « But marqué » = but ;
    # « Exclusion définitive » (faute grave, remplacement après 20 s) = une exclusion (la brutalité, qui donne aussi un
    # penalty, reste un type à part). « Tir cadré » (but ou arrêt ?), « ballon récupéré » (interception ou rebond ?) et
    # « remplacement » (entrée ou sortie ?) restent refusés : ambigus.
    # P2-187 : perte par dépassement des 30 s écrite autrement ; interception « gagnée ».
    'turnover_30s': 'perte', '30s_turnover': 'perte', '30s_violation': 'perte', '30_second_violation': 'perte',
    'steal_won': 'interception', 'interception_won': 'interception',
    # P2-190 : écritures françaises de feuilles de club (faute de penalty = penalty concédé ; perte de balle aux 30 s).
    'faute_de_penalty': 'penalty_concede', 'faute_penalty': 'penalty_concede', 'perte_de_balle_30s': 'perte',
    'perte_de_balle_30_s': 'perte', 'perte_30s': 'perte', 'perte_30_s': 'perte', 'interception_reussie': 'interception',
    'bloc': 'contre', 'blocs': 'contre', 'but_marque': 'but', 'buts_marques': 'but',
    'exclusion_definitive': 'exclusion', 'exclusions_definitives': 'exclusion',
    'exclusion_definitive_sans_remplacement': 'exclusion',  # P1-743 (note « exclusion définitive » posée à la lecture)
    **{k: 'exclusion' for k in ('exclusion_+_penalty', 'exclusion_et_penalty', 'exclusion_avec_penalty',
                                'exclusion_and_penalty', 'exclusion_+penalty', 'exclusion+penalty', 'exclusion_plus_penalty',
                                'exclusion_with_penalty', 'exclusion_+_5m', 'exclusion_et_5m', 'exclusion_avec_5m',
                                'exclusion_et_penalite', 'exclusion_+_penalite', 'exclusion_avec_penalite')},
    # P2-189 : terminologie américaine (NFHS / NCAA) : « major foul » = faute d'exclusion, « minor foul » = faute ordinaire.
    'major_foul': 'exclusion', 'major_fouls': 'exclusion', 'minor_foul': 'faute', 'minor_fouls': 'faute',
    # P2-395 : participes / abréviations des feuilles de club françaises (« Exclu », « TM » = temps mort, « Engagement gagné »
    # comme « engagement » = sprint). « EX » reste refusé : ailleurs « EX » = extra (supériorité), ambigu.
    'exclu': 'exclusion', 'exclue': 'exclusion', 'exclus': 'exclusion', 'exclues': 'exclusion',
    'tm': 'temps_mort', 'tms': 'temps_mort', 'engagement_gagne': 'sprint', 'engagements_gagnes': 'sprint',
    # P2-396 : autres écritures de feuilles de club françaises. « Faute grave » / « faute de 20 s » = faute d'exclusion
    # (même lecture que l'issue « faute grave », FOUL_ISSUE_EXCLUSION) ; « Exclusion 20" » ; « Nage gagnée » = sprint ;
    # « Mauvaise passe » / « Passe ratée » = perte de balle (même lecture que l'événement d'appli bad_pass).
    'faute_grave': 'exclusion', 'fautes_graves': 'exclusion', 'faute_de_20s': 'exclusion', 'faute_de_20_s': 'exclusion',
    'faute_20s': 'exclusion', 'exclusion_20"': 'exclusion', "exclusion_20''": 'exclusion', 'exclusion_20_sec': 'exclusion',
    'nage_gagnee': 'sprint', 'nages_gagnees': 'sprint', 'mauvaise_passe': 'perte', 'mauvaises_passes': 'perte',
    'passe_ratee': 'perte', 'passes_ratees': 'perte', 'bad_pass': 'perte', 'bad_passes': 'perte',
}
# P2-780 : abréviations des colonnes de box score NCAA / USA Water Polo (« Sht », « Stl », « Blk », « Exc ») écrites comme
# TYPE d'événement : avant « type inconnu 'stl' ». Une seule lecture possible chacune (« Ast » = assist, « Sv » = save
# ci-dessous). « GA » (goals against ou goal attempt ?), « Int », « SO » restent refusés (ambigus).
TYPE_SYNONYMS.update({'sht': 'tir', 'shts': 'tir', 'stl': 'interception', 'stls': 'interception', 'blk': 'contre',
                      'blks': 'contre', 'exc': 'exclusion', 'excl': 'exclusion', 'excls': 'exclusion'})
# P2-737 : autres écritures de la passe ratée codée comme TYPE (même lecture que « Passe ratée » = perte de balle).
TYPE_SYNONYMS.update({k: 'perte' for k in (
    'passe_manquee', 'passes_manquees', 'passe_perdue', 'passes_perdues', 'passe_interceptee', 'passes_interceptees',
    'passe_loupee', 'passes_loupees', 'passe_rate', 'passe_manque')})
_SPRINT_LETTER_ISSUES = {'w': 'gagne', 'g': 'gagne', 'l': 'perdu', 'p': 'perdu'}  # P2-782
# P2-99 : sprint PERDU codé sur la ligne de la perdante = sprint gagné par l'AUTRE équipe (gagnante inconnue : joueur vide).
SPRINT_LOST_TYPES = {'sprint_lost', 'sprints_lost', 'swim_off_lost', 'swimoff_lost', 'sprint_perdu', 'sprints_perdus',
                     'nage_perdue', 'nages_perdues', 'engagement_perdu', 'engagements_perdus'}  # P2-396
# P2-54 : types composés qui disent à la fois le tir, son issue et parfois la situation (« Man up goal »,
# « Post », « Saved shot »). Appliqués seulement si l'issue et la situation de la ligne sont vides ou identiques ;
# sinon la ligne garde son type et la validation la rejette (contradiction listée, rien n'est tranché).
COMPOSITE_TYPES = {
    'post': ('tir', 'poteau', ''), 'woodwork': ('tir', 'poteau', ''), 'poteau': ('tir', 'poteau', ''),
    'saved_shot': ('tir', 'arret', ''), 'shot_saved': ('tir', 'arret', ''), 'tir_arrete': ('tir', 'arret', ''),
    'shot_off_target': ('tir', 'hors_cadre', ''), 'off_target_shot': ('tir', 'hors_cadre', ''),
    'shot_wide': ('tir', 'hors_cadre', ''), 'tir_hors_cadre': ('tir', 'hors_cadre', ''),
    'tir_contre': ('tir', 'contre', ''), 'tir_poteau': ('tir', 'poteau', ''), 'tir_cadre_arrete': ('tir', 'arret', ''),
    'man_up_goal': ('tir', 'but', 'superiorite'), 'power_play_goal': ('tir', 'but', 'superiorite'),
    'extra_man_goal': ('tir', 'but', 'superiorite'), 'but_en_superiorite': ('tir', 'but', 'superiorite'),
    'man_down_goal': ('tir', 'but', 'inferiorite'), 'but_en_inferiorite': ('tir', 'but', 'inferiorite'),
    'penalty_goal': ('tir', 'but', 'penalty'), 'but_sur_penalty': ('tir', 'but', 'penalty'),
    'counter_attack_goal': ('tir', 'but', 'contre_attaque'), 'counterattack_goal': ('tir', 'but', 'contre_attaque'),
    'but_en_contre_attaque': ('tir', 'but', 'contre_attaque'),
    # P2-395 : « Tir réussi » (type) = but ; « Contre-attaque but » / « But contre-attaque ».
    'tir_reussi': ('tir', 'but', ''), 'tirs_reussis': ('tir', 'but', ''),
    'contre_attaque_but': ('tir', 'but', 'contre_attaque'), 'but_contre_attaque': ('tir', 'but', 'contre_attaque'),
    # P2-113 : « Tir non cadré » / « Tir à côté » = tir hors cadre.
    'tir_non_cadre': ('tir', 'hors_cadre', ''), 'tirs_non_cadres': ('tir', 'hors_cadre', ''),
    'tir_a_cote': ('tir', 'hors_cadre', ''), 'tir_dehors': ('tir', 'hors_cadre', ''),
    # P2-115 : catégories de buts des feuilles World Aquatics (« Action », « Extra », « 5m », « Centre », « Counter »).
    'action_goal': ('tir', 'but', 'jeu_place'), 'action_goals': ('tir', 'but', 'jeu_place'),
    'drive_goal': ('tir', 'but', 'jeu_place'), 'drive_goals': ('tir', 'but', 'jeu_place'),  # P2-646
    'extra_player_goal': ('tir', 'but', 'superiorite'), 'extra_goal': ('tir', 'but', 'superiorite'),
    'extra_goals': ('tir', 'but', 'superiorite'), 'extra_player_goals': ('tir', 'but', 'superiorite'),
    '5m_goal': ('tir', 'but', 'penalty'), '5_m_goal': ('tir', 'but', 'penalty'), '5m_goals': ('tir', 'but', 'penalty'),
    'five_meter_goal': ('tir', 'but', 'penalty'), 'five_metre_goal': ('tir', 'but', 'penalty'),
    'centre_goal': ('tir', 'but', 'centre'), 'center_goal': ('tir', 'but', 'centre'),
    'centre_forward_goal': ('tir', 'but', 'centre'), 'center_forward_goal': ('tir', 'but', 'centre'),
    'counter_goal': ('tir', 'but', 'contre_attaque'),
    # P2-402 : but sur coup franc direct (tir au-delà de 6 m sur coup franc) écrit en type, comme « But coup franc ».
    'free_throw_goal': ('tir', 'but', 'coup_franc'), 'free_throw_goals': ('tir', 'but', 'coup_franc'),
    'direct_free_throw_goal': ('tir', 'but', 'coup_franc'), 'free_shot_goal': ('tir', 'but', 'coup_franc'),
    'coup_franc_but': ('tir', 'but', 'coup_franc'), 'but_sur_coup_franc': ('tir', 'but', 'coup_franc'),
    'but_coup_franc_direct': ('tir', 'but', 'coup_franc'),
    # P2-138 : « Miss » / « Missed shot » codé comme TYPE (bouton de timeline) = tir hors cadre, même lecture que l'issue
    # « Miss » / « Missed » (ISSUE_SYNONYMS) ; avant : « type inconnu 'miss' ».
    'miss': ('tir', 'hors_cadre', ''), 'missed': ('tir', 'hors_cadre', ''), 'missed_shot': ('tir', 'hors_cadre', ''),
    'shot_missed': ('tir', 'hors_cadre', ''), 'missed_shots': ('tir', 'hors_cadre', ''),
    # P2-186 : écritures « tir + issue » d'exports anglophones. « Shot blocked » = tir CONTRÉ de la tireuse (même lecture
    # que l'événement d'appli shot_blocked) ; « Blocked shot(s) » reste le contre de la défenseuse (TYPE_SYNONYMS).
    # Barre transversale = poteau (montants et barre : « woodwork »).
    'shot_blocked': ('tir', 'contre', ''), 'tir_bloque': ('tir', 'contre', ''),
    'shot_post': ('tir', 'poteau', ''), 'shot_hit_post': ('tir', 'poteau', ''), 'hit_post': ('tir', 'poteau', ''),
    'shot_woodwork': ('tir', 'poteau', ''), 'crossbar': ('tir', 'poteau', ''), 'shot_crossbar': ('tir', 'poteau', ''),
    'tir_sur_le_poteau': ('tir', 'poteau', ''), 'barre': ('tir', 'poteau', ''), 'tir_barre': ('tir', 'poteau', ''),
    # P2-187 : tir de penalty avec son issue dans le type (« Penalty marqué », « Penalty saved », « Missed penalty » :
    # « miss » = hors cadre, même lecture que P2-138). « Penalty raté / manqué » reste refusé (arrêté ou hors cadre ?).
    'penalty_marque': ('tir', 'but', 'penalty'), 'goal_penalty': ('tir', 'but', 'penalty'),
    'penalty_scored': ('tir', 'but', 'penalty'), 'penalty_arrete': ('tir', 'arret', 'penalty'),
    'penalty_saved': ('tir', 'arret', 'penalty'), 'saved_penalty': ('tir', 'arret', 'penalty'),
    'penalty_miss': ('tir', 'hors_cadre', 'penalty'), 'penalty_missed': ('tir', 'hors_cadre', 'penalty'),
    'missed_penalty': ('tir', 'hors_cadre', 'penalty'), 'penalty_poteau': ('tir', 'poteau', 'penalty'),
    'penalty_post': ('tir', 'poteau', 'penalty'),
    # P2-187 : autres écritures sans ambiguïté (contre-attaque, centre, arrêt, tir au-dessus).
    'but_contre_attaque': ('tir', 'but', 'contre_attaque'), 'fast_break_goal': ('tir', 'but', 'contre_attaque'),
    'goal_from_centre': ('tir', 'but', 'centre'), 'goal_from_center': ('tir', 'but', 'centre'),
    'but_au_centre': ('tir', 'but', 'centre'), 'shot_saved_by_goalkeeper': ('tir', 'arret', ''),
    'shot_over': ('tir', 'hors_cadre', ''), 'over_the_bar': ('tir', 'hors_cadre', ''),
    # P2-396 : « Tir au-dessus », « Transversale », « Tir capté » (ballon capté par la gardienne = arrêt), « But CA »
    # (abréviation de contre-attaque des feuilles de club). « Tir sauvé / stoppé / repoussé » restent refusés (P2-118 :
    # sauvé par qui ? gardienne ou défenseuse : arrêt ou contre ?).
    'tir_au_dessus': ('tir', 'hors_cadre', ''), 'tir_par_dessus': ('tir', 'hors_cadre', ''),
    'transversale': ('tir', 'poteau', ''), 'tir_capte': ('tir', 'arret', ''), 'penalty_capte': ('tir', 'arret', 'penalty'),
    'but_ca': ('tir', 'but', 'contre_attaque'), 'but_en_ca': ('tir', 'but', 'contre_attaque'),
    'buts_ca': ('tir', 'but', 'contre_attaque'),
    # P2-443 : boutons de timeline anglophones « Wide » (tir à côté, même lecture que « Miss »), « Hit the post / bar ».
    'wide': ('tir', 'hors_cadre', ''), 'shot_wide_of_goal': ('tir', 'hors_cadre', ''),
    'hit_the_post': ('tir', 'poteau', ''), 'shot_hit_the_post': ('tir', 'poteau', ''), 'hit_the_bar': ('tir', 'poteau', ''),
    'hit_the_crossbar': ('tir', 'poteau', ''), 'shot_hit_the_bar': ('tir', 'poteau', ''),
    # P2-649 : issue de tir seule en TYPE, sans ambiguïté sur la joueuse de la ligne (la tireuse) : « Off target »,
    # « Scored », « Bar » (même lecture que « Wide », « Missed », « Crossbar »). « Saved » / « Blocked » seuls restent
    # refusés, avec la raison (UNCOUNTED_TYPES) : la joueuse de la ligne est-elle la tireuse ou la gardienne / défenseuse ?
    'off_target': ('tir', 'hors_cadre', ''), 'scored': ('tir', 'but', ''), 'bar': ('tir', 'poteau', ''),
    # P2-445 : mêmes écritures en TYPE (bouton « Post/bar », « Rebound goal », « But sur rebond »).
    'post/bar': ('tir', 'poteau', ''), 'post_bar': ('tir', 'poteau', ''), 'poteau/barre': ('tir', 'poteau', ''),
    'rebound_goal': ('tir', 'but', ''), 'goal_rebound': ('tir', 'but', ''), 'goal_(rebound)': ('tir', 'but', ''),
    'but_sur_rebond': ('tir', 'but', ''), 'but_rebond': ('tir', 'but', ''),
}
# P2-186 : « Shot on target » / « Tir cadré » codé comme TYPE : un tir, dont l'issue (but ou arrêt) doit venir de la colonne
# issue. Sans issue, ou avec une issue non cadrée (hors cadre, contre, poteau), rejeté avec la raison — jamais deviné.
FAILED_PENALTY_TYPES = {'penalty_rate', 'penalty_manque', 'penalty_non_marque', 'penalty_failed', 'failed_penalty',
                        # P2-669 : « Rigore sbagliato », « Penalti fallado » (avant « type inconnu »)
                        'rigore_sbagliato', 'rigore_fallito', 'rigore_mancato', 'penalti_fallado', 'penalti_errado',
                        'penal_fallado'}
# P2-396 : « Tir raté / manqué » codé comme TYPE : un tir non marqué, dont l'issue (arrêté, hors cadre, contré, poteau ?)
# doit venir de la colonne issue ; sinon refusé avec la raison (avant : « type inconnu »). Jamais deviné.
FAILED_SHOT_TYPES = {'tir_rate', 'tir_manque', 'tirs_rates', 'tirs_manques', 'tir_non_marque', 'tirs_non_marques'}
ON_TARGET_TYPES = {'shot_on_target', 'shots_on_target', 'on_target_shot', 'tir_cadre', 'tirs_cadres'}
# P2-189 : TIR qualifié par sa situation, codé comme TYPE (catégories World Aquatics « Action / Extra / 5m / Centre /
# Counter shot », « Man up shot ») = un tir dans cette situation, dont l'issue vient de la colonne issue. Sans issue de
# tir, ou situation de la ligne contradictoire : rejeté avec la raison, jamais deviné.
SITUATION_SHOT_TYPES = {
    **{k: 'jeu_place' for k in ('action_shot', 'action_shots', 'even_shot', 'tir_jeu_place', 'tir_en_jeu_place')},
    # P2-646 : « Drive » (tir après une course vers le but en jeu à 6 contre 6, catégorie des feuilles FINA / World
    # Aquatics à côté de « Action / Centre / Extra / 5m / Counter ») = tir en jeu placé.
    **{k: 'jeu_place' for k in ('drive_shot', 'drive_shots', 'driving_shot')},
    **{k: 'superiorite' for k in ('extra_shot', 'extra_shots', 'extra_player_shot', 'extra_man_shot', 'man_up_shot',
                                  'power_play_shot', 'tir_en_superiorite', 'tir_superiorite')},
    **{k: 'inferiorite' for k in ('man_down_shot', 'tir_en_inferiorite', 'tir_inferiorite')},
    **{k: 'penalty' for k in ('5m_shot', '5_m_shot', 'shot_5m', 'five_meter_shot', 'five_metre_shot', 'tir_de_penalty',
                              'tir_penalty', 'tir_5m')},
    **{k: 'centre' for k in ('centre_shot', 'center_shot', 'centre_forward_shot', 'center_forward_shot', 'tir_au_centre',
                             'tir_centre')},
    **{k: 'contre_attaque' for k in ('counter_shot', 'counter_attack_shot', 'counterattack_shot', 'fast_break_shot',
                                     'tir_en_contre_attaque', 'tir_contre_attaque', 'tir_ca', 'tir_en_ca')},
    # P2-238 : tir « à 5 m » = tir de penalty (penalty tiré à 5 m depuis les règles World Aquatics 2019).
    **{k: 'penalty' for k in ('tir_a_5_m', 'tir_a_5m', 'tir_5_m', 'tir_aux_5_m', 'tir_des_5_m')},
}
# P2-238 : SITUATION seule codée comme TYPE (bouton « Contre-attaque », « Supériorité » avec le résultat « But » / « Arrêté »
# dans la colonne voisine) = un tir dans cette situation, seulement si l'issue est une issue de tir. Sans issue de tir
# (possession ? perte ?) : rejeté avec la raison, jamais deviné.
SITUATION_ONLY_TYPES = {
    **{k: 'contre_attaque' for k in ('contre_attaque', 'contre_attaques', 'counter_attack', 'counterattack',
                                     'fast_break', 'counter', 'ca')},  # P2-396 : « CA »
    **{k: 'superiorite' for k in ('superiorite', 'superiorite_numerique', 'man_up', 'extra_man', 'power_play',
                                  'extra_player', '6c5', '6_contre_5', '6_c_5', '6v5', '6_vs_5',
                                  '6_on_5', '6on5', '6x5', '6_x_5')},  # P2-361 : « 6 on 5 »
    **{k: 'inferiorite' for k in ('inferiorite', 'inferiorite_numerique', 'man_down', '5c6', '5_contre_6', '5v6',
                                  '5_vs_6', '5_on_6', '5on6', '5x6', '5_x_6')},
}
SITUATION_SHOT_TYPES.update(SITUATION_ONLY_TYPES)
# P2-188 : TECHNIQUE de tir codée comme TYPE (bouton de timeline « Lob », « Backhand », « Skip shot ») = un tir dont
# l'issue vient de la colonne issue ; la technique est gardée dans la note. Sans issue de tir : rejeté avec la raison.
# « Skip » / « Sweep » seuls (sans « shot ») ne sont pas traduits : sens trop large.
SHOT_TECHNIQUE_TYPES = {
    **{k: 'lob' for k in ('lob', 'lobs', 'lob_shot', 'lobe', 'tir_lobe', 'tir_en_lob', 'lob_tir', 'tir_lob',
                          # P2-665 : feuilles espagnoles / italiennes (« Tiro de vaselina », « Vaselina », « Pallonetto »).
                          'vaselina', 'tiro_vaselina', 'tiro_de_vaselina', 'tiro_en_vaselina', 'pallonetto',
                          'tiro_a_pallonetto', 'tiro_pallonetto')},
    **{k: 'tir dévié' for k in ('tir_devie', 'deflected_shot', 'shot_deflected')},  # P2-396
    **{k: 'revers' for k in ('backhand', 'backhand_shot', 'back_hand', 'revers', 'tir_en_revers', 'tir_revers',
                                  'tir_de_revers',  # P2-663 : « But de revers »
                                  # P2-665 : « Tiro de revés », « Tiro di rovescio », « Rovesciata »
                                  'reves', 'tiro_de_reves', 'tiro_reves', 'tiro_en_reves', 'rovescio', 'rovesciata',
                                  'tiro_di_rovescio', 'tiro_rovescio', 'tiro_a_rovesciata', 'tiro_in_rovesciata')},
    **{k: 'tir à rebond' for k in ('skip_shot', 'bounce_shot', 'tir_a_rebond', 'tir_rebond', 'tir_rebondi')},
    **{k: 'tir poussé' for k in ('push_shot', 'tir_pousse')},
    **{k: 'tir balayé' for k in ('sweep_shot', 'tir_balaye')},
    **{k: 'tir frappé' for k in ('bat_shot', 'tir_frappe')},
    **{k: 'tir en suspension' for k in ('rear_back_shot', 'tir_en_suspension')},
}
# P2-375 : POSTE / ZONE de tir codé comme TYPE (« Tir de l'aile », « Tir pointe », « Tir de loin », « Wing shot ») = un
# tir dont l'issue vient de la colonne issue ; le poste va dans la zone déclarée (tableau « par zone déclarée » du
# rapport), seulement si la colonne zone est vide ou dit la même chose. Sans issue de tir : rejeté avec la raison.
SHOT_ZONE_TYPES = {
    **{k: 'aile' for k in ("tir_de_l'aile", 'tir_de_laile', "tir_a_l'aile", 'tir_a_laile', 'tir_aile', 'tir_ailier',
                           'tir_ailiere', 'wing_shot', 'shot_from_wing', 'shot_from_the_wing')},
    **{k: 'pointe' for k in ('tir_pointe', 'tir_de_pointe', 'tir_en_pointe', 'tir_du_pointe')},
    # P1-895 : « point » anglais = poste 3, face au but, le plus LOIN ; « pointe » en français = avant-centre à 2 m. Avant, un
    # « Point shot » était rangé dans la zone « pointe » : l'opposé de la réalité.
    **{k: 'extérieur axe' for k in ('point_shot', 'point_shots', 'shot_from_point', 'shot_from_the_point')},
    **{k: 'extérieur' for k in ('tir_de_loin', 'tir_lointain', 'tir_exterieur', 'tir_de_l_exterieur',
                                  "tir_de_l'exterieur", 'outside_shot', 'perimeter_shot', 'long_shot', 'long_range_shot',
                                  'distance_shot',
                                  # P2-662 : feuilles espagnoles / italiennes (« Tiro exterior », « Tiro - Exterior - Parado »,
                                  # « Tiro da fuori ») ; « fuera » seul n'en est pas (« Tiro - Fuera » = hors cadre).
                                  'exterior_shot', 'tiro_exterior', 'tiro_desde_el_exterior', 'tiro_desde_exterior',
                                  'tiro_lejano', 'tiro_de_lejos', 'tiro_esterno', 'esterno_shot', 'tiro_da_fuori',
                                  'tiro_dalla_distanza', 'tiro_da_lontano')},
    **{k: '2 m' for k in ('tir_a_2_m', 'tir_a_2m', 'tir_2m', 'tir_2_m', 'tir_des_2_m', 'tir_aux_2_m')},
}
# P2-91 : faute OBTENUE codée comme type (« Penalty obtenu », « Exclusion drawn ») = faute de l'AUTRE équipe, provoquée
# par la joueuse de la ligne (joueur2) ; la fautive reste inconnue (joueur vide). Seulement si l'équipe est A/B et que
# joueur2 / issue sont vides (sinon rien n'est réécrit : ligne rejetée et listée).
EARNED_TYPES = {
    'exclusion_obtenue': 'exclusion', 'exclusion_provoquee': 'exclusion', 'exclusion_drawn': 'exclusion',
    'exclusion_earned': 'exclusion', 'earned_exclusion': 'exclusion', 'drawn_exclusion': 'exclusion',
    'kick_out_drawn': 'exclusion', 'ejection_drawn': 'exclusion', 'exclusion_subie': 'exclusion',
    'drawn_ejection': 'exclusion', 'earned_ejection': 'exclusion', 'ejection_earned': 'exclusion',
    'ejections_drawn': 'exclusion', 'ejections_earned': 'exclusion',  # P2-402 : « ejection » = exclusion (anglais US)
    'penalty_obtenu': 'penalty_concede', 'penalty_provoque': 'penalty_concede', 'penalty_drawn': 'penalty_concede',
    'penalty_earned': 'penalty_concede', 'earned_penalty': 'penalty_concede', 'drawn_penalty': 'penalty_concede',
    'penalty_foul_drawn': 'penalty_concede', 'penalty_subi': 'penalty_concede',
    'penalty_won': 'penalty_concede', 'penalties_won': 'penalty_concede', 'exclusion_won': 'exclusion',
    'exclusions_drawn': 'exclusion', 'exclusions_earned': 'exclusion', 'penalties_drawn': 'penalty_concede',
    # P2-190 : faute ORDINAIRE obtenue (même lecture que l'issue « obtenue » de P1-139 sur une faute).
    'foul_drawn': 'faute', 'fouls_drawn': 'faute', 'drawn_foul': 'faute', 'earned_foul': 'faute', 'foul_earned': 'faute',
    'ordinary_foul_drawn': 'faute', 'faute_obtenue': 'faute', 'faute_provoquee': 'faute', 'faute_subie': 'faute',
    # P2-443 : « Kickout drawn » (sans tiret bas), « Drew exclusion / penalty / foul » (verbe au passé, feuilles anglophones).
    'kickout_drawn': 'exclusion', 'kickouts_drawn': 'exclusion', 'kick_outs_drawn': 'exclusion',
    'kickout_earned': 'exclusion', 'drew_exclusion': 'exclusion', 'drew_ejection': 'exclusion',
    'drew_kickout': 'exclusion', 'drew_kick_out': 'exclusion', 'drew_penalty': 'penalty_concede',
    'drew_5m': 'penalty_concede', 'drew_foul': 'faute',
}
# P2-92 : brutalité (règles World Aquatics : exclusion pour le reste du match + penalty pour l'adversaire) = DEUX
# événements de la même équipe au même instant : exclusion et penalty concédé, chacun noté « brutalité ».
BRUTALITY_TYPES = {'brutality', 'brutalite', 'brutal', 'exclusion_brutalite', 'brutality_foul'}
# P2-648 : « Violent Action » (nom de la brutalité dans les règles World Aquatics depuis 2023 : exclusion pour le reste du
# match avec remplaçante après 4 min + penalty) et formes composées qui nomment explicitement la brutalité / l'acte violent.
BRUTALITY_TYPES |= {'violent_action_exclusion', 'violent_action', 'violent_actions', 'violent_act', 'brutality_exclusion', 'exclusion_brutality',
                    'exclusion_for_brutality', 'exclusion_with_substitution_brutality', 'ews_brutality',
                    'exclusion_with_substitution_violent_action', 'ews_violent_action', 'exclusion_violent_action'}
# P1-139 : faute (exclusion, penalty concédé, faute ordinaire) dont la colonne issue dit qu'elle a été OBTENUE (« Drawn »,
# « Earned », « Obtenue »…) : avant, l'issue était gardée telle quelle et la faute comptée COMMISE par l'équipe de la ligne
# (exactement inversée). Traduite comme P2-91 : faute de l'autre équipe, joueuse de la ligne en provocatrice. Issue
# « commise » (« Committed »…) = issue vidée. Joueuse provocatrice déjà renseignée = qui est fautive ? ligne rejetée.
FOUL_TYPES = ('exclusion', 'penalty_concede', 'faute')
# P1-329 : « faute » dont la colonne issue donne la NATURE de la faute (« Exclusion », « Penalty », « Ordinaire »…) :
# avant, l'issue était gardée telle quelle et la ligne comptée comme faute ORDINAIRE (une exclusion commise disparaissait
# des exclusions, de l'infériorité et des contrôles de cohérence). Toute autre issue inconnue était acceptée en silence.
FOUL_ISSUE_EXCLUSION = {'exclusion', 'exclu', 'exclue', 'exclusions', 'ejection', 'major', 'major_foul', 'kick_out',
                        'kickout', 'exclusion_20s', 'exclusion_20_s', 'exclusion_temporaire', 'faute_grave',
                        'faute_d_exclusion', 'exclusion_foul'}
FOUL_ISSUE_PENALTY = {'penalty', 'penalite', 'penalty_concede', 'penalty_foul', 'penalty_commis', 'penalty_concede_',
                      '5m', '5_m', 'faute_de_penalty', 'pen', 'penalties'}
FOUL_ISSUE_ORDINARY = {'ordinaire', 'simple', 'ordinary', 'minor', 'minor_foul', 'faute_ordinaire', 'faute_simple',
                       'ordinary_foul', 'normale', 'faute', 'free_throw', 'coup_franc'}


def _foul_kind_from_issue(clean):
    issue = clean['issue']
    if issue in COMMITTED_ISSUES or issue in DRAWN_ISSUES:
        return
    kind = _vocab(issue, TYPE_SYNONYMS)
    if issue in EXCLUSION_PLUS_PENALTY_TYPES:  # P1-743 : faute d'issue « Exclusion + penalty » : les deux fautes
        clean['type'], clean['issue'], clean['_plus_penalty'] = 'exclusion', '', True
    elif issue in FOUL_ISSUE_EXCLUSION or kind == 'exclusion':
        if issue in EXCLUSION_DEFINITIVE_TYPES:  # P1-743 : « faute,Exclusion définitive » (pour le reste du match)
            _note_head(clean, 'exclusion définitive')
        clean['type'], clean['issue'] = 'exclusion', ''
    elif issue in FOUL_ISSUE_PENALTY or kind == 'penalty_concede':
        clean['type'], clean['issue'] = 'penalty_concede', ''
    elif issue == 'exclusion_obtenue':
        clean['type'] = 'exclusion'  # puis traduite comme une exclusion obtenue (P1-139)
    elif issue == 'penalty_obtenu':
        clean['type'] = 'penalty_concede'
    elif issue in FOUL_ISSUE_ORDINARY:
        clean['issue'] = ''
    elif issue in BRUTALITY_TYPES or kind in BRUTALITY_TYPES:
        clean['type'], clean['issue'] = 'brutalite', ''
    elif issue in OFFENSIVE_FOUL_TYPES or kind in OFFENSIVE_FOUL_TYPES or issue in ('offensive', 'attaque', 'en_attaque'):
        clean['type'], clean['issue'] = 'faute_offensive', ''
    elif issue in EWS_TYPES or kind in EWS_TYPES:
        clean['type'], clean['issue'] = 'ews', ''
    elif issue in FOUL_ISSUE_CALLED:  # P2-738 : « sifflée », « défensive » = faute ordinaire de la joueuse de la ligne
        clean['issue'] = ''
    elif _foul_issue_with_direction(clean):  # P2-738 : « Commise (exclusion) », « Obtenue - penalty »
        return
    else:
        clean['_erreur'] = (f"faute d'issue « {issue} » : nature de la faute inconnue — préciser (attendu : issue vide "
                            f"ou « ordinaire », « exclusion », « penalty », « obtenue »)")


# P2-738 : « Faute | Grave » (= « faute grave », déjà lue comme type, P2-396) ; « Sifflée » / « Défensive » / « Called »
# = faute ordinaire commise par la joueuse de la ligne (cas par défaut, comme « Defensive Exclusion », P2-659).
FOUL_ISSUE_EXCLUSION = FOUL_ISSUE_EXCLUSION | {'grave', 'faute_grave_(exclusion)'}
FOUL_ISSUE_CALLED = frozenset({'sifflee', 'siffle', 'whistled', 'called', 'defensive', 'en_defense', 'defensif',
                               'defensive_foul', 'faute_defensive'})


def _foul_issue_with_direction(clean):
    """P2-738 : issue de faute qui dit À LA FOIS le sens et la nature (« Commise (exclusion) », « Exclusion commise »,
    « Obtenue - penalty », « Ordinaire obtenue ») : avant « nature de la faute inconnue ». Lue seulement si elle se coupe
    en exactement un mot de sens (commise / obtenue…) et une nature connue ; sinon refus inchangé."""
    tokens = [t for t in re.split(r'[_()\-:/,]+', clean['issue']) if t]
    if len(tokens) < 2:
        return False
    for i, tok in enumerate(tokens):
        if tok not in COMMITTED_ISSUES and tok not in DRAWN_ISSUES:
            continue
        kind_key = '_'.join(tokens[:i] + tokens[i + 1:])
        if any(t in COMMITTED_ISSUES or t in DRAWN_ISSUES for t in tokens[:i] + tokens[i + 1:]):
            return False
        kind = _vocab(kind_key, TYPE_SYNONYMS)
        if kind_key in FOUL_ISSUE_EXCLUSION or kind == 'exclusion':
            new_type = 'exclusion'
        elif kind_key in FOUL_ISSUE_PENALTY or kind == 'penalty_concede':
            new_type = 'penalty_concede'
        elif kind_key in FOUL_ISSUE_ORDINARY or kind == 'faute':
            new_type = 'faute'
        else:
            return False
        clean['type'], clean['issue'] = new_type, ('' if tok in COMMITTED_ISSUES else 'obtenue')
        return True
    return False
DRAWN_ISSUES = {'drawn', 'earned', 'gagne', 'obtenue', 'obtenu', 'obtenues', 'obtenus', 'provoquee', 'provoque',
                'provoquees', 'subie', 'subi', 'recue', 'recu', 'received', 'won_foul', 'drawn_foul', 'fault_drawn'}
DRAWN_ISSUE_BY_TYPE = {'exclusion': {'exclusion_obtenue'}, 'penalty_concede': {'penalty_obtenu'}, 'faute': set()}
COMMITTED_ISSUES = {'committed', 'commise', 'commis', 'commises', 'concede', 'concedee', 'conceded', 'fautive', 'fautif',
                    'given', 'against'}
# P2-98 : faute OFFENSIVE (faute ordinaire de l'attaquante : règles World Aquatics, le ballon passe à la défense) = perte
# de balle de l'équipe de la ligne (« turnover foul » des feuilles de stats). Seule la perte est comptée (jamais une
# faute ordinaire en plus : un minimum sûr). Exclusion offensive = exclusion de l'équipe de la ligne. Réécrit seulement
# si l'issue est vide ; la joueuse qui l'a provoquée (joueur2) est gardée dans la note, la type perte n'en ayant pas.
OFFENSIVE_FOUL_TYPES = {'offensive_foul', 'offensive_fouls', 'turnover_foul', 'turnover_fouls', 'faute_offensive',
                        'fautes_offensives', 'faute_d_attaque', "faute_d'attaque", 'faute_en_attaque',
                        'faute_attaquant', 'faute_attaquante', 'offensive_ordinary_foul'}
# P2-648 : « Contra foul » / « contrafault » = nom réglementaire (World Aquatics) de la faute offensive.
OFFENSIVE_FOUL_TYPES |= {'contra_foul', 'contra_fouls', 'contrafoul', 'contrafouls', 'contra_fault', 'contrafault',
                         'offensive_contra_foul'}
# P2-131 : exclusion avec remplacement (« EWS », règles World Aquatics : inconduite / acte violent pendant le jeu) = une
# exclusion de l'équipe de la ligne (infériorité numérique) ; notée. « Misconduct » seul n'est PAS traduit (peut survenir
# hors du jeu, sans infériorité).
EWS_TYPES = {'exclusion_with_substitution', 'ews', 'exclusion_avec_remplacement', 'exclusion_avec_substitution',
             'exclusion_definitive_avec_remplacement'}
# P2-648 : « Ejection with substitution » (vocabulaire américain : ejection = exclusion).
EWS_TYPES |= {'ejection_with_substitution', 'exclusion_with_sub', 'ejection_with_sub'}
# P2-133 : mots connus SANS statistique correspondante : rejetés avec la raison au lieu de « type inconnu ».
UNCOUNTED_TYPES = {
    **{k: ("carton (avertissement ou expulsion d'un officiel / entraîneur) : non compté dans les statistiques de jeu — "
           "si une joueuse a été exclue, coder l'exclusion") for k in (
        'yellow_card', 'red_card', 'card', 'cards', 'carton', 'carton_jaune', 'carton_rouge', 'cartons',
        # P2-648 : carton de l'entraîneur / du banc écrit en toutes lettres.
        'coach_yellow_card', 'coach_red_card', 'yellow_card_coach', 'red_card_coach', 'head_coach_yellow_card',
        'head_coach_red_card', 'bench_yellow_card', 'bench_red_card', 'official_yellow_card', 'official_red_card')},
    **{k: ("rebond : pas de statistique « rebond » (offensif ou défensif ?) — coder la possession qui suit, ou une "
           "interception si le ballon change d'équipe") for k in (
        'rebound', 'rebounds', 'rebond', 'rebonds', 'offensive_rebound', 'defensive_rebound', 'rebond_offensif',
        'rebond_defensif')},
    # P2-239 : « ballon récupéré » : interception (pris à l'adversaire) ou rebond / ballon libre ? jamais deviné.
    **{k: ("ballon récupéré : interception (ballon pris à l'adversaire) ou rebond / ballon libre ? — coder "
           "« interception » si le ballon a changé d'équipe, sinon la possession qui suit") for k in (
        'recuperation', 'recuperations', 'ballon_recupere', 'ballons_recuperes', 'balle_recuperee', 'balles_recuperees',
        'recovery', 'recoveries', 'ball_recovered', 'ball_recovery', 'loose_ball', 'loose_balls',
        # P2-363 : même ambiguïté en italien / espagnol / allemand / hongrois (P2-137, P2-327 : refusés, sans la raison)
        'recupero', 'recuperi', 'palla_recuperata', 'recuperacion', 'recuperaciones', 'balon_recuperado',
        'ballgewinn', 'ballgewinne', 'labdaszerzes')},
    **{k: ("inconduite : coder « exclusion with substitution » (EWS) si elle a eu lieu pendant le jeu (infériorité), "
           "sinon elle n'entre pas dans les statistiques de jeu") for k in (
        'misconduct', 'inconduite',
        # P2-648 : inconduite écrite avec son exclusion ou sous sa forme réglementaire « disrespect » (World Aquatics).
        'exclusion_misconduct', 'exclusion_for_misconduct', 'misconduct_exclusion', 'exclusion_pour_inconduite',
        'disrespect', 'exclusion_disrespect', 'exclusion_for_disrespect')},
    # P2-649 : issue « arrêté / contré » seule en type : jamais devinée (avant : « type inconnu »).
    **{k: ("« saved » seul : tir arrêté de la joueuse de la ligne (tireuse) ou arrêt de la gardienne de la ligne ? jamais "
           "deviné — coder « shot » issue « saved » pour la tireuse, ou « save » pour la gardienne") for k in (
        'saved', 'shot_was_saved')},
    **{k: ("« blocked » seul : tir contré de la joueuse de la ligne (tireuse) ou contre de la défenseuse de la ligne ? "
           "jamais deviné — coder « shot » issue « blocked » pour la tireuse, ou « block » pour la défenseuse") for k in (
        'blocked', 'shot_was_blocked')},
    # P2-360 : but contre son camp. L'équipe de la ligne est, selon les exports, celle de la joueuse qui a marqué contre son
    # camp OU celle qui bénéficie du but : jamais deviné (un but compté du mauvais côté fausse le score de deux buts).
    **{k: ("but contre son camp : l'équipe de la ligne est-elle celle qui a marqué contre son camp ou celle qui "
           "bénéficie du but ? jamais deviné — coder « but » pour l'équipe qui bénéficie du but, joueuse vide, note "
           "« contre son camp » (ce but manque au score tant que la ligne n'est pas recodée)") for k in (
        'own_goal', 'own_goals', 'og', 'but_contre_son_camp', 'buts_contre_son_camp', 'csc', 'contre_son_camp',
        'autogoal', 'auto_goal')},
    # P2-360 : remises en jeu et revue vidéo : aucune statistique de jeu (avant : « type inconnu »).
    **{k: ("remise en jeu (corner, entre-deux, remise du gardien) : pas de statistique — coder la possession qui suit"
           ) for k in ('corner', 'corners', 'corner_throw', 'neutral_throw', 'neutral_throws', 'entre_deux',
                       'balle_a_terre', 'goal_throw', 'goal_throws', 'renvoi_de_but', 'remise_en_jeu',
                       'mise_en_jeu', 'remises_en_jeu')},
    **{k: ("demande de revue vidéo (challenge) : non comptée dans les statistiques de jeu — coder la décision finale "
           "(but, exclusion, penalty…)") for k in (
        'challenge', 'challenges', 'video_challenge', 'video_review', 'var', 'revue_video', 'demande_de_revue_video')},
    # P2-361 : repères de timeline (début / fin de période, mi-temps) : pas des actions — les limites de période viennent
    # de la colonne période et des durées du match, jamais de ces lignes.
    **{k: ("repère de début / fin de période ou de match : pas une action, rien à compter — la période vient de la "
           "colonne période et des durées du match") for k in (
        'start', 'end', 'start_of_period', 'end_of_period', 'period_start', 'period_end', 'start_period', 'end_period',
        'start_of_quarter', 'end_of_quarter', 'quarter_start', 'quarter_end', 'debut_de_periode', 'fin_de_periode',
        'debut_periode', 'fin_periode', 'debut_de_quart_temps', 'fin_de_quart_temps', 'half_time', 'halftime',
        'mi_temps', 'game_start', 'game_end', 'start_of_game', 'end_of_game', 'match_start', 'match_end',
        'debut_du_match', 'fin_du_match', 'debut_de_match', 'fin_de_match', 'kick_off', 'coup_d_envoi',
        "coup_d'envoi", 'whistle', 'coup_de_sifflet')},
    # P2-361 : remplacement sans sens (entrée ou sortie ?) : jamais deviné (P2-113), mais la raison est donnée.
    **{k: ("remplacement : entrée ou sortie ? — coder une ligne « entrée » pour la joueuse qui entre et une ligne "
           "« sortie » pour celle qui sort (temps de jeu)") for k in (
        'substitution', 'substitutions', 'remplacement', 'remplacements', 'changement', 'changements', 'sub', 'subs',
        'goalkeeper_change', 'goalie_change', 'keeper_change', 'changement_de_gardien', 'changement_de_gardienne',
        'changement_gardien', 'changement_gardienne')},
    **{k: ("arrêt de jeu (blessure, bonnet perdu, remise à zéro des 30 s) : pas de statistique de jeu") for k in (
        'injury', 'injuries', 'blessure', 'blessures', 'lost_cap', 'cap_lost', 'bonnet_perdu', 'shot_clock_reset',
        'reset_30', 'reset_20', 'remise_a_zero_30_s', 'remise_a_zero_des_30_s', 'stoppage', 'arret_de_jeu')},
    # P2-361 : séance de tirs au but codée comme TYPE : la période dit TAB (SHOOTOUT_PERIODS), le type « tir ».
    **{k: ("séance de tirs au but codée comme type : mettre « TAB » (ou « Shootout ») dans la colonne période et coder "
           "chaque tir « tir » avec son issue (hors score du match)") for k in (
        'penalty_shootout', 'shootout', 'shoot_out', 'penalty_shoot_out', 'tirs_au_but', 'tir_au_but',
        'seance_de_tirs_au_but', 'pso')},
}
# P2-403 : double exclusion (une joueuse de CHAQUE équipe, égalité numérique) : avant « type inconnu ». Jamais convertie en
# deux exclusions : chacune ouvrirait une occasion de supériorité qui n'a pas existé.
UNCOUNTED_TYPES.update({k: (
    "double exclusion (une joueuse de chaque équipe, pas de supériorité) : non comptée automatiquement — si les fautes "
    "personnelles doivent être suivies, coder une ligne « exclusion » par joueuse, une par équipe, au même chrono : elles sont "
    "alors comptées sans occasion de supériorité"
) for k in ('double_exclusion', 'double_exclusions', 'exclusion_double', 'exclusions_doubles', 'double_ejection',
            'double_ejections', 'double_kick_out', 'double_exclusion_20_s')})
# P2-775 : abréviations d'une ou deux lettres des feuilles de match, AMBIGUËS d'une feuille à l'autre : avant « type inconnu
# 'ex' » sans dire pourquoi. Jamais devinées (une exclusion lue comme supériorité, un temps mort lu comme perte de balle,
# fausseraient les statistiques) : refus motivé, mot entier à écrire. « PEN » (penalty) est lu comme « penalty ».
_AMBIGUOUS_ABBREVIATIONS = {
    'ex': "exclusion ou extra (supériorité numérique) ?", 'e': "exclusion, entrée ou extra (supériorité) ?",
    'to': "temps mort (time-out) ou perte de balle (turnover) ?", 't': "tir, temps mort ou perte de balle (turnover) ?",
    'p': "penalty, passe, perte ou poteau ?", 's': "tir (shot), arrêt (save), interception (steal) ou sprint ?",
    'g': "but (goal) ou gardienne (goalkeeper) ?", 'x': "exclusion ou supériorité numérique (extra) ?",
}
UNCOUNTED_TYPES.update({k: (f"abréviation « {k.upper()} » ambiguë selon les feuilles : {v} jamais devinée — écrire l'action en "
                            "toutes lettres (« exclusion », « temps mort », « perte », « tir »…) puis réimporter")
                        for k, v in _AMBIGUOUS_ABBREVIATIONS.items()})
# P2-403 : jet neutre (= entre-deux, déjà expliqué) : avant « type inconnu ».
UNCOUNTED_TYPES.update({k: UNCOUNTED_TYPES['entre_deux'] for k in (
    'neutre', 'ballon_neutre', 'jet_neutre', 'lancer_neutre', 'remise_neutre', 'neutral', 'neutral_ball')})
# P2-403 : dépassement des 30 s codé comme TYPE (« 30 secondes », « 30 s », « Shot clock ») = perte de balle de l'équipe de
# la ligne, comme « Shot clock violation » (P2-99) ; avant « type inconnu ».
TYPE_SYNONYMS.update({k: 'perte' for k in (
    '30_s', '30s', '30_sec', '30_secondes', '30_seconds', '30_second_violation', 'violation_30_s', 'violation_30_secondes',
    'violation_des_30_secondes', 'depassement_30_s', 'depassement_des_30_s', 'depassement_30_secondes',
    'depassement_des_30_secondes', 'shot_clock', 'shot_clock_expired', 'shot_clock_expiry')})
# P2-659 : « Fastbreak » en un mot (feuilles US) = « Fast break » ; « Defensive Exclusion » = exclusion ordinaire (faute
# de la défenseuse, cas par défaut) ; « Simultaneous Exclusion » = double exclusion (même refus expliqué).
COMPOSITE_TYPES.setdefault('fastbreak_goal', ('tir', 'but', 'contre_attaque'))
SITUATION_SHOT_TYPES.setdefault('fastbreak_shot', 'contre_attaque')
SITUATION_ONLY_TYPES.setdefault('fastbreak', 'contre_attaque')
SITUATION_SHOT_TYPES.setdefault('fastbreak', 'contre_attaque')  # copie faite par SITUATION_SHOT_TYPES.update
# P2-662 : complément français entre parenthèses (« Interception (balle) », « Temps mort (équipe) ») : lu comme
# « Steal (Ball) » / « Timeout (Team) » (P2-660).
for _k, _v in (('interception_balle', 'interception'), ('interception_ballon', 'interception'),
               ('interception_de_balle', 'interception'), ('interception_du_ballon', 'interception'),
               ('temps_mort_equipe', 'temps_mort'), ('temps_mort_d_equipe', 'temps_mort'),
               ("temps_mort_d'equipe", 'temps_mort')):
    TYPE_SYNONYMS.setdefault(_k, _v)
for _k in ('defensive_exclusion', 'exclusion_defensive', 'defensive_ejection', 'ejection_defensive',
           'exclusion_en_defense', 'exclusion_defense'):
    TYPE_SYNONYMS.setdefault(_k, 'exclusion')
for _k in ('simultaneous_exclusion', 'simultaneous_exclusions', 'exclusion_simultanee', 'exclusions_simultanees',
           'simultaneous_ejection', 'simultaneous_ejections'):
    UNCOUNTED_TYPES.setdefault(_k, UNCOUNTED_TYPES['double_exclusion'])
# P2-1174 : « Mutual exclusion » = double exclusion (même refus expliqué) ; « 5m foul » / « 5 m foul » = faute de penalty concédée ;
# « Enters » / « Leaves » (joueuse) = entrée / sortie. Avant : « type inconnu ». « Change », « In », « Out », « Drive » restent refusés.
for _k in ('mutual_exclusion', 'mutual_exclusions', 'mutual_ejection', 'exclusion_mutuelle', 'exclusions_mutuelles'):
    UNCOUNTED_TYPES.setdefault(_k, UNCOUNTED_TYPES['double_exclusion'])
for _k, _v in (('5m_foul', 'penalty_concede'), ('5_m_foul', 'penalty_concede'), ('five_meter_foul', 'penalty_concede'),
               ('5_meter_foul', 'penalty_concede'), ('5m_penalty_foul', 'penalty_concede'), ('faute_de_penalty', 'penalty_concede'),
               ('enters', 'entree'), ('enters_the_game', 'entree'), ('leaves', 'sortie'), ('leaves_the_game', 'sortie')):
    TYPE_SYNONYMS.setdefault(_k, _v)
# P1-894 : vocabulaire FRANÇAIS courant, avant « type inconnu » (ligne perdue) alors que l'équivalent anglais était lu.
# « Contre-faute » (règlement FFN) = « contra foul » : faute de l'attaquante, ballon perdu.
OFFENSIVE_FOUL_TYPES |= {'contre_faute', 'contre_fautes', 'contrefaute', 'contrefautes', 'contre_faute_offensive',
                         'counter_foul', 'counterfoul', 'controfallo', 'contrafalta', 'contra_falta'}
TYPE_SYNONYMS.update({k: 'perte' for k in (
    'balle_coulee', 'balles_coulees', 'ballon_coule', 'ballons_coules', 'balle_noyee', 'ballon_noye', 'balle_sous_l_eau',
    "balle_sous_l'eau", 'balle_sous_leau', 'hors_jeu_2m', 'hors_jeu_2_m', 'hors_jeu_des_2_m', 'hors_jeu_aux_2_m',
    'violation_2m', 'violation_2_m', 'violation_des_2_m', '2m_violation', '2_m_violation', '2_metre_violation',
    'two_metre_violation', 'two_meter_violation', '2m_offside')})
TYPE_SYNONYMS.update({'expulsion_temporaire': 'exclusion', 'expulsions_temporaires': 'exclusion'})
# « Zone plus » / « zone + » (FFN : « un bon travail en zone plus (4/8) »), « homme en plus » = supériorité ; « contre » dans
# « but en contre » = contre-attaque (un tir contré n'est jamais un but).
_FR_MAN_UP = ('zone_plus', 'zone_+', 'zone+', 'en_zone_plus', 'en_zone_+', 'homme_en_plus', 'homme_plus', 'homme_+',
              'joueur_en_plus', 'joueuse_en_plus', 'joueuse_de_plus', 'joueur_de_plus', 'sup_num', 'superiorite_num')
_FR_MAN_DOWN = ('zone_moins', 'en_zone_moins', 'homme_en_moins', 'homme_moins', 'joueur_en_moins', 'joueuse_en_moins',
                'joueuse_de_moins', 'joueur_de_moins', 'inf_num', 'inferiorite_num')
_FR_PLACED = ('attaque_placee', 'attaques_placees', 'attaque_posee', 'jeu_pose', 'place', 'placee')
for _words, _sit in ((_FR_MAN_UP, 'superiorite'), (_FR_MAN_DOWN, 'inferiorite'), (_FR_PLACED[:4], 'jeu_place')):
    for _w in _words:
        SITUATION_ONLY_TYPES.setdefault(_w, _sit)
        SITUATION_SHOT_TYPES.setdefault(_w, _sit)
        for _shot in (f'tir_{_w}', f'tir_en_{_w}', f'tir_sur_{_w}'):
            SITUATION_SHOT_TYPES.setdefault(_shot, _sit)
        for _goal in (f'but_{_w}', f'but_en_{_w}', f'but_sur_{_w}'):
            COMPOSITE_TYPES.setdefault(_goal, ('tir', 'but', _sit))
COMPOSITE_TYPES.setdefault('but_en_contre', ('tir', 'but', 'contre_attaque'))
# « Direct Shot » : tir sur coup franc joué au-delà de 6 m (World Aquatics 2026, art. 7.5.1.2).
SITUATION_SHOT_TYPES.update({k: 'coup_franc' for k in ('direct_shot', 'direct_shots', 'coup_franc_direct',
                                                       'tir_sur_coup_franc', 'tir_sur_coup_franc_direct')})
COMPOSITE_TYPES.setdefault('direct_shot_goal', ('tir', 'but', 'coup_franc'))
for _w in ('free_throw', 'free_throws', 'coup_franc', 'lancer_franc'):  # avec une issue de tir seulement, sinon refus motivé
    SITUATION_ONLY_TYPES.setdefault(_w, 'coup_franc')
    SITUATION_SHOT_TYPES.setdefault(_w, 'coup_franc')
UNCOUNTED_TYPES.update({k: UNCOUNTED_TYPES['challenge'] for k in (
    'var_review', 'video', 'arbitrage_video', "coach's_challenge", 'coachs_challenge', 'coach_challenge', 'challenge_coach')})
UNCOUNTED_TYPES.update({k: UNCOUNTED_TYPES['substitution'] for k in (
    'flying_substitution', 'flying_substitutions', 'flying_substitute', 'changement_volant', 'changements_volants',
    'remplacement_gardien', 'remplacement_gardienne', 'remplacement_volant')})
UNCOUNTED_TYPES.update({k: ("faute personnelle : exclusion ou penalty concédé ? — jamais deviné, écrire « exclusion » ou "
                            "« penalty concédé »") for k in ('faute_personnelle', 'fautes_personnelles', 'personal_foul',
                                                             'personal_fouls')})
UNCOUNTED_TYPES.update({k: ("but refusé : ne compte pas au score — coder ce que l'arbitre a sifflé (contre-faute, exclusion, "
                            "hors-jeu 2 m…)") for k in ('but_refuse', 'buts_refuses', 'but_annule', 'buts_annules',
                                                        'goal_disallowed', 'disallowed_goal', 'no_goal')})
UNCOUNTED_TYPES.update({k: ("tir « en contre » : tir de contre-attaque ou tir contré par la défense ? — jamais deviné, écrire "
                            "« tir en contre-attaque » ou « tir contré »") for k in ('tir_en_contre', 'tirs_en_contre')})
OFFENSIVE_EXCLUSION_TYPES = {'offensive_exclusion', 'offensive_ejection', 'offensive_kick_out', 'exclusion_offensive',
                             'exclusion_en_attaque', 'exclusion_d_attaque', "exclusion_d'attaque"}
# P2-94 : ARRÊT codé comme type (« Save », « Arrêt », « Parade ») sur la ligne de la GARDIENNE = tir ARRÊTÉ de l'AUTRE
# équipe, tireuse inconnue (joueur vide), gardienne = bonnet de la ligne. Si le même fichier contient déjà ce tir arrêté
# (autre équipe, même période et chrono, sans gardienne), la gardienne y est ajoutée et aucun tir n'est créé (pas de
# double compte). Supériorité / infériorité sur la ligne de la gardienne : de quel côté ? jamais deviné, ligne rejetée
# avec l'explication. Réécrit seulement si équipe A/B, issue vide ou « arrêt », joueur2 et gardienne vides ; sinon ligne
# rejetée et listée.
SAVE_TYPES = {'save', 'saves', 'arret', 'arrets', 'parade', 'parades', 'goalkeeper_save', 'gk_save', 'keeper_save',
              'arret_gardienne', 'arret_gardien', 'arret_du_gardien', 'arret_de_la_gardienne',
              'goalie_save', 'goalie_saves',  # P2-402
              # P2-662 : arrêt en espagnol / italien (« Parada », « Parada portero », « Parata »).
              'parada', 'paradas', 'parada_portero', 'parada_del_portero', 'parada_de_portero', 'parata', 'parate',
              'parata_portiere', 'parata_del_portiere'}
# P2-107 : BUT ENCAISSÉ codé sur la ligne de l'équipe qui encaisse (« Goal against », souvent sur la ligne de la
# gardienne) = but de l'AUTRE équipe, joueuse de la ligne en gardienne ; fusionné avec le but déjà codé au même instant
# (même fichier ou autre fichier, comme les arrêts P2-94 / P1-140) au lieu de compter un second but.
# P1-899 : « Arrêt sur penalty », « Penalty save » : arrêt de la gardienne de la ligne sur un penalty adverse.
PENALTY_SAVE_TYPES = frozenset({'arret_penalty', 'arret_sur_penalty', 'arret_de_penalty', 'arrets_penalty', 'arret_du_penalty',
                                'penalty_save', 'penalty_saves', 'save_penalty', 'parata_su_rigore', 'parada_de_penalti'})
GOAL_AGAINST_TYPES = {'goal_against', 'goals_against', 'goal_conceded', 'goals_conceded', 'but_encaisse',
                      'buts_encaisses', 'but_concede', 'buts_concedes', 'but_contre', 'buts_contre'}
# P2-101 : PASSE DÉCISIVE codée sur sa propre ligne (« Assist ») = passeuse (joueur2) du but de la même équipe au même
# instant (période + chrono) dans le même fichier. Aucun but correspondant, plusieurs buts possibles, but sur penalty ou
# but déjà attribué à une autre passeuse : ligne rejetée avec la raison (jamais devinée, jamais comptée seule).
ASSIST_TYPES = {'assist', 'assists', 'passe_decisive', 'passes_decisives', 'passe_dec', 'assist_goal', 'goal_assist',
                'derniere_passe'}
ISSUE_SYNONYMS = {
    'goal': 'but', 'buts': 'but', 'saved': 'arret', 'save': 'arret', 'arrete': 'arret', 'missed': 'hors_cadre',
    'miss': 'hors_cadre', 'out': 'hors_cadre', 'blocked': 'contre', 'post': 'poteau',
    # P2-118 : issues de tir non ambiguës (« Off », « On target », « Sauvé », « Raté » restent refusées : sens incertain).
    'scored': 'but', 'over': 'hors_cadre', 'over_the_bar': 'hors_cadre', 'au_dessus': 'hors_cadre',
    'au_dessus_de_la_barre': 'hors_cadre', 'bar': 'poteau', 'montant': 'poteau', 'block': 'contre',
    'keeper_save': 'arret', 'goalkeeper_save': 'arret', 'saved_by_keeper': 'arret', 'saved_by_goalkeeper': 'arret',
    'reussi': 'reussie', 'success': 'reussie', 'successful': 'reussie', 'complete': 'reussie',
    'failed': 'ratee', 'won': 'gagne', 'lost': 'perdu', 'perdue': 'perdu',
    # P2-1166 : « Win » / « Loss » (sprint, duel) : avant, sprint rejeté alors que « Won » / « Lost » étaient lus (même sens).
    'win': 'gagne', 'wins': 'gagne', 'loss': 'perdu',
    # P2-50 : tirs (« crossbar » / « transversale » = montant du but, codé poteau) et fins de possession.
    'saves': 'arret', 'arretee': 'arret', 'pare': 'arret', 'wide': 'hors_cadre', 'off_target': 'hors_cadre',
    'contree': 'contre', 'crossbar': 'poteau', 'transversale': 'poteau', 'barre_transversale': 'poteau',
    'woodwork': 'poteau', 'turnover': 'perte', 'lost_ball': 'perte', 'missed_shot': 'tir_rate',
    'shot_missed': 'tir_rate', 'exclusion_drawn': 'exclusion_obtenue', 'exclusion_earned': 'exclusion_obtenue',
    'earned_exclusion': 'exclusion_obtenue', 'penalty_drawn': 'penalty_obtenu', 'penalty_earned': 'penalty_obtenu',
    'shot_clock': 'fin_30s', 'shot_clock_violation': 'fin_30s', '30s': 'fin_30s', '30_secondes': 'fin_30s',
    'end_of_period': 'fin_periode', 'end_period': 'fin_periode',
    # P2-89 : « dehors », « à côté » = hors cadre ; « sur le poteau », « barre » = montant. « Raté », « manqué » (arrêté
    # ou hors cadre ?) et « cadré » (arrêté ou but ?) restent refusés : ambigus.
    'dehors': 'hors_cadre', 'a_cote': 'hors_cadre', 'sur_le_poteau': 'poteau', 'barre': 'poteau',
    'sur_la_barre': 'poteau',
    # P2-113 : « non cadré » = hors cadre ; « marqué » = but.
    'non_cadre': 'hors_cadre', 'marque': 'but',
    'hit_post': 'poteau', 'hit_the_post': 'poteau', 'hit_bar': 'poteau', 'hit_crossbar': 'poteau', 'goal_post': 'poteau',
    'post_hit': 'poteau',
    'saved_by_gk': 'arret', 'saved_by_goalkeeper': 'arret', 'saved_by_goalie': 'arret', 'saved_by_keeper': 'arret',
    'gk_save': 'arret', 'goalkeeper_save': 'arret',
    # P2-124 : formulations françaises courantes encore refusées (« bloqué », « parade », « arrêté par la gardienne »).
    'bloque': 'contre', 'tir_bloque': 'contre', 'tir_contre': 'contre', 'blocked_shot': 'contre',
    'parade': 'arret', 'parade_gardienne': 'arret', 'parade_du_gardien': 'arret', 'arret_gardienne': 'arret',
    'arret_gardien': 'arret', 'arret_du_gardien': 'arret', 'arret_de_la_gardienne': 'arret',
    'arrete_par_la_gardienne': 'arret', 'arrete_par_le_gardien': 'arret', 'tir_arrete': 'arret',
    'tir_hors_cadre': 'hors_cadre', 'tir_marque': 'but',
    # P2-396 : « capté » (par la gardienne), « GB » / « gardien(ne) » (tir arrêté par la gardienne de but), « pas cadré »,
    # « bloqué par la défense ». « Repoussé », « dévié » : refusés avec la raison (AMBIGUOUS_SHOT_ISSUES).
    'capte': 'arret', 'captee': 'arret', 'gb': 'arret', 'arret_gb': 'arret', 'gardien': 'arret', 'gardienne': 'arret',
    'arret_gk': 'arret', 'pas_cadre': 'hors_cadre', 'bloque_par_defense': 'contre', 'bloque_par_la_defense': 'contre',
    'contre_defense': 'contre', 'contre_defenseur': 'contre', 'contre_defenseuse': 'contre',
    # P2-190 : précisions d'exports anglophones (côté du tir manqué, contre d'une joueuse de champ).
    'wide_left': 'hors_cadre', 'wide_right': 'hors_cadre', 'missed_left': 'hors_cadre', 'missed_right': 'hors_cadre',
    'out_left': 'hors_cadre', 'out_right': 'hors_cadre', 'blocked_by_defender': 'contre',
    'blocked_by_field_player': 'contre', 'contre_par_la_defense': 'contre',
    # P2-402 : équivalents anglais de « GB » / « gardienne » (tir arrêté par la gardienne de but, P2-396).
    'goalie_save': 'arret', 'goalie': 'arret', 'goalkeeper': 'arret', 'gk': 'arret', 'keeper': 'arret',
}
SITUATION_SYNONYMS = {
    'jeu_place_6c6': 'jeu_place', 'egalite': 'jeu_place', 'even': 'jeu_place', '6c6': 'jeu_place', '6v6': 'jeu_place',
    'sup': 'superiorite', '6c5': 'superiorite', '6v5': 'superiorite', 'man_up': 'superiorite', 'power_play': 'superiorite',
    'inf': 'inferiorite', '5c6': 'inferiorite', '5v6': 'inferiorite', 'man_down': 'inferiorite',
    'counter': 'contre_attaque', 'counterattack': 'contre_attaque', 'counter_attack': 'contre_attaque',
    'centre_2m': 'centre', 'center': 'centre', 'cfd': 'coup_franc', 'free_throw': 'coup_franc',
    # P2-70 : écritures « 6x5 » et doubles exclusions (6c4, 5c4 = supériorité ; 4c6, 4c5 = infériorité ; 5c5 = égalité
    # numérique, jeu placé) — avant rejetées comme situation inconnue.
    '6x6': 'jeu_place', '5c5': 'jeu_place', '5v5': 'jeu_place', '5x5': 'jeu_place',
    '6x5': 'superiorite', '6c4': 'superiorite', '6v4': 'superiorite', '6x4': 'superiorite', '5c4': 'superiorite',
    '5v4': 'superiorite', '5x4': 'superiorite',
    '5x6': 'inferiorite', '4c6': 'inferiorite', '4v6': 'inferiorite', '4x6': 'inferiorite', '4c5': 'inferiorite',
    '4v5': 'inferiorite', '4x5': 'inferiorite',
    # P2-115 : situations des feuilles World Aquatics (« Action / Extra / 5m / Centre / Counter » shots).
    'action': 'jeu_place', 'extra': 'superiorite', 'extra_player': 'superiorite', '5m': 'penalty', '5_m': 'penalty',
    'centre_forward': 'centre', 'center_forward': 'centre',
    'tab': SHOOTOUT, 'shootout': SHOOTOUT, 'penalty_shootout': SHOOTOUT, 'seance_de_tirs_au_but': SHOOTOUT,
}
# P2-130 : issues de tir au sens incertain, refusées avec la raison (jamais devinées).
AMBIGUOUS_SHOT_ISSUES = {
    'rate': 'arrêté ou hors cadre ?', 'manque': 'arrêté ou hors cadre ?', 'missed_or_saved': 'arrêté ou hors cadre ?',
    'cadre': 'but ou arrêt ?', 'on_target': 'but ou arrêt ?', 'on': 'but ou arrêt ?', 'off': 'hors cadre ou contré ?',
    'sauve': 'arrêté par la gardienne ou contré ?', 'echec': 'arrêté, hors cadre ou contré ?',
    'no_goal': 'arrêté, hors cadre ou contré ?', 'non_marque': 'arrêté, hors cadre ou contré ?',
    'repousse': 'arrêté par la gardienne ou contré ?', 'devie': 'but, arrêté, contré ou hors cadre ?',  # P2-396
    # P2-403 : « stoppé » = même incertitude que « sauvé » (avant : « issue inconnue », sans la raison).
    'stoppe': 'arrêté par la gardienne ou contré ?', 'stoppee': 'arrêté par la gardienne ou contré ?',
    # P2-666 : « raté » des feuilles espagnoles / italiennes (« Tiro - Fallado », « Tiro sbagliato »).
    'fallado': 'arrêté ou hors cadre ?', 'sbagliato': 'arrêté ou hors cadre ?',
    # P2-733 : « loupé » / « foiré » = « raté » (avant : « issue de tir inconnue », sans la raison).
    'loupe': 'arrêté ou hors cadre ?', 'foire': 'arrêté ou hors cadre ?', 'ratee': 'arrêté ou hors cadre ?',
}
# P2-774 : « But refusé », « But annulé », « Goal disallowed » : avant, « issue de tir inconnue 'but_refuse' » (sans dire
# que ce n'est PAS un but au score). Jamais compté but ; l'issue à écrire est demandée (rien n'est deviné).
_DISALLOWED = 'but refusé / annulé : pas un but au score — issue réelle du tir à écrire (arrêt, hors cadre, contré…) ?'
AMBIGUOUS_SHOT_ISSUES.update({k: _DISALLOWED for k in (
    'but_refuse', 'but_annule', 'but_refusee', 'but_annulee', 'but_invalide', 'but_non_valide', 'goal_disallowed',
    'disallowed_goal', 'disallowed', 'goal_annulled', 'goal_cancelled', 'goal_canceled', 'no_goal_var')})
# P2-667 : issues ambiguës qui disent seulement « non marqué » (compatibles avec arrêt, hors cadre, contré, poteau).
_FAILED_SHOT_WORDS = frozenset({'rate', 'manque', 'missed_or_saved', 'echec', 'no_goal', 'non_marque', 'fallado',
                                'sbagliato', 'loupe', 'foire', 'ratee'})
# P2-776 : issue de tir écrite en oui / non, 1 / 0, vrai / faux (colonne « marqué ? » de certaines feuilles) : avant
# « issue de tir inconnue '0' » sans raison. Jamais devinée : « 1 » / « oui » peut dire but OU tir cadré selon la feuille,
# « 0 » / « non » ne dit pas arrêté, hors cadre ou contré. Les « non » rejetés sont comptés tirs NON marqués (P1-716).
_BINARY_NO = frozenset({'0', 'non', 'no', 'n', 'false', 'faux'})
_BINARY_SHOT_ISSUES = {
    **{k: "réponse oui / non : but, ou seulement tir cadré / réussi ? jamais deviné" for k in (
        '1', 'oui', 'yes', 'y', 'o', 'true', 'vrai')},
    **{k: "réponse oui / non : tir non marqué, mais arrêté, hors cadre ou contré ? jamais deviné" for k in _BINARY_NO},
}
# P2-781 : issue de tir en UNE lettre (colonne « résultat » G / S / M / B / P de certaines feuilles) : avant « issue de tir
# inconnue 'b' ». Chaque lettre a plusieurs lectures selon la langue de la feuille : refus motivé, jamais devinée.
# « M » (missed) = non marqué (compté dans l'alerte P1-716).
_LETTER_SHOT_ISSUES = {
    'g': "lettre « G » : but (goal) ? lettre seule", 's': "lettre « S » : arrêté (saved) ou marqué (scored) ?",
    'm': "lettre « M » (missed) : non marqué, mais arrêté ou hors cadre ?", 'b': "lettre « B » : but ou contré (blocked) ?",
    'p': "lettre « P » : poteau (post) ou penalty ?", 'h': "lettre « H » : hors cadre ?", 'a': "lettre « A » : arrêt ?",
    'c': "lettre « C » : contré ou cadré ?",
}
_BINARY_SHOT_ISSUES.update({k: v for k, v in _LETTER_SHOT_ISSUES.items() if k not in _BINARY_SHOT_ISSUES})
# P2-733 : « pas marqué », « pas de but », « non réussi » = « non marqué » (ambigu : arrêté, hors cadre ou contré ?).
ISSUE_SYNONYMS.update({k: 'non_marque' for k in ('pas_marque', 'pas_de_but', 'non_reussi', 'pas_reussi')})
PENALTY_KEEPER_ONLY_ISSUES = {'sauve', 'stoppe', 'stoppee', 'repousse'}
# P2-131 : « 6 on 5 », « 6 vs 5 », « 5 contre 6 », « 4 against 6 » (avant : situation inconnue, ligne rejetée).
# Même lecture que « 6c5 » / « 6x5 » : plus de joueuses = supériorité, moins = infériorité, autant = égalité (jeu placé).
SITUATION_SYNONYMS.update({
    f'{a}{sep}{b}': ('superiorite' if a > b else 'inferiorite' if a < b else 'jeu_place')
    for a in (4, 5, 6) for b in (4, 5, 6)
    for sep in ('_on_', 'on', '_vs_', 'vs', '_vs._', '_versus_', '_contre_', '_against_', '_v_', '_c_', '_x_')
})
# P2-193 : « poteau rentrant » / « post and in » : le ballon touche le poteau ET entre = but (avant : issue inconnue).
ISSUE_SYNONYMS.update({k: 'but' for k in ('poteau_rentrant', 'barre_rentrante', 'poteau_et_but', 'post_in', 'post_and_in',
                                          'off_the_post_in', 'bar_and_in', 'crossbar_and_in')})
# P2-1172 : « Hit the bar / post », « Off the post / bar », « Cross bar », « Upright », « Post out », « Poteau sortant » = montant ou
# barre sans but (poteau) ; « Goal off the post », « In off the post » = but. Avant : « issue de tir inconnue », tir rejeté. « Bar down »
# (touche la barre et rentre ?) et « Frame » (« on frame » = cadré ?) restent refusés : ambigus.
ISSUE_SYNONYMS.update({k: 'poteau' for k in (
    'hit_the_bar', 'hit_bar', 'hit_the_post', 'hits_the_post', 'hits_post', 'hits_the_bar', 'hit_the_crossbar', 'hit_crossbar',
    'off_the_post', 'off_post', 'off_the_bar', 'off_bar', 'off_the_crossbar', 'cross_bar', 'cross-bar', 'upright', 'post_out',
    'bar_out', 'poteau_sortant', 'barre_sortante', 'touche_le_poteau', 'touche_la_barre', 'sur_la_barre', 'sur_la_transversale')})
ISSUE_SYNONYMS.update({k: 'but' for k in ('goal_off_the_post', 'goal_off_post', 'goal_off_the_bar', 'in_off_the_post',
                                          'in_off_post', 'in_off_the_bar')})
# P2-1173 : autres écritures sans ambiguïté encore rejetées « issue de tir inconnue » : « Netted » / « Into the net » = but ;
# « Parried », « Saved (GK) », « Saved & held », « Saved for corner » = arrêt (« Saved - Corner » : cellule issue + situation, refusée
# par P2-365, inchangé) ; « Shot blocked » = contré ; « Missed high », « Over the
# top », « Hors cadre (au-dessus / à côté) » = hors cadre. « High », « Short », « Air ball », « Corner » seuls restent refusés.
ISSUE_SYNONYMS.update({k: 'but' for k in ('netted', 'into_the_net', 'in_the_net', 'back_of_the_net')})
ISSUE_SYNONYMS.update({k: 'arret' for k in ('parried', 'parry', 'saved_(gk)', 'saved_(goalkeeper)', 'saved_(keeper)', 'saved_&_held',
                                            'saved_and_held', 'saved_held', 'saved_for_corner', 'saved_for_a_corner',
                                            'arret_(gardienne)', 'arret_(gardien)', 'arrete_(gardienne)', 'arrete_(gardien)')})
ISSUE_SYNONYMS.update({k: 'contre' for k in ('shot_blocked', 'blocked_by_field_player', 'contre_(defense)')})
ISSUE_SYNONYMS.update({k: 'hors_cadre' for k in ('missed_high', 'missed_left', 'missed_right', 'missed_over', 'over_the_top',
                                                 'hors_cadre_(au_dessus)', 'hors_cadre_(a_cote)', 'hors_cadre_(dessus)',
                                                 'hors_cadre_(cote)', 'au_dessus_du_but', 'au_dessus')})
# P2-445 : « Post/bar » (montant ou barre : les deux = poteau), « Rebound goal » / « Goal (rebound) » / « But sur rebond »
# (but marqué sur rebond = but ; la situation n'est pas déduite). « Stopped » / « High » restent refusés (ambigus).
ISSUE_SYNONYMS.update({k: 'poteau' for k in ('post/bar', 'bar/post', 'post_bar', 'post_or_bar', 'post_/_bar',
                                             'poteau/barre', 'poteau_barre', 'poteau_ou_barre', 'poteau_/_barre')})
ISSUE_SYNONYMS.update({k: 'but' for k in ('rebound_goal', 'goal_rebound', 'goal_(rebound)', 'goal_on_rebound',
                                          'goal_off_rebound', 'but_sur_rebond', 'but_rebond', 'but_(rebond)')})
# P1-236 : écritures sans ambiguïté encore rejetées (« situation inconnue ») alors que les mêmes mots sont lus comme
# drapeaux JSON (FLAG_SITUATIONS) : « Extra man », « Man advantage », « Short handed », « Penalty kill », « Fast break »,
# « Penalty shot », « 6-5 » / « 6:5 ». Abréviations « PP » / « EV » / « MD » volontairement non lues (non standard).
SITUATION_SYNONYMS.update({
    'extra_man': 'superiorite', 'extraman': 'superiorite', 'man_advantage': 'superiorite',
    'superiorite_numerique': 'superiorite', 'inferiorite_numerique': 'inferiorite', 'short_handed': 'inferiorite',
    'shorthanded': 'inferiorite', 'penalty_kill': 'inferiorite', 'man_short': 'inferiorite',
    'fast_break': 'contre_attaque', 'fastbreak': 'contre_attaque',
    'penalty_shot': 'penalty', 'penalty_throw': 'penalty', '5m_shot': 'penalty', '5_m_shot': 'penalty',
    **{f'{a}{sep}{b}': ('superiorite' if a > b else 'inferiorite' if a < b else 'jeu_place')
       for a in (4, 5, 6) for b in (4, 5, 6) for sep in ('_', ':')},
})
# P2-402 : « CA » dans la colonne situation (feuilles de club françaises) = contre-attaque, comme en type (« Tir CA »,
# « But CA », P2-396) ; avant : « situation inconnue 'ca' ». « Contre » seul (contre-attaque ou tir contré ?) reste refusé.
SITUATION_SYNONYMS.update({'ca': 'contre_attaque', 'c_a': 'contre_attaque', 'c.a': 'contre_attaque'})
# P2-1175 : « EM » (extra man) = supériorité ; « JP » (jeu placé, comme « CA »), « Half court », « Front court » /
# « Frontcourt offense », « Égalité numérique » = jeu placé. Avant : « situation inconnue », tir rejeté. « Transition », « SH »,
# « 7v6 » et « Set play » (P2-447 : coup franc, corner ?) restent refusés (ambigus).
SITUATION_SYNONYMS.update({'em': 'superiorite', 'e_m': 'superiorite', 'jp': 'jeu_place', 'j_p': 'jeu_place',
                           'half_court': 'jeu_place', 'half_court_offense': 'jeu_place', 'front_court': 'jeu_place',
                           'frontcourt': 'jeu_place', 'frontcourt_offense': 'jeu_place', 'front_court_offense': 'jeu_place',
                           'egalite_numerique': 'jeu_place', 'a_egalite_numerique': 'jeu_place'})
# P2-777 : abréviations de la colonne situation des feuilles anglophones : « MU » / « MD » (man up / man down), « FB » (fast
# break), « PEN » (penalty) : avant « situation inconnue 'mu' ». « PP » (power play ou penalty ?) et « X » / « EX » (extra
# = supériorité, ou exclusion subie = infériorité ?) restent refusés, AVEC la raison (_AMBIGUOUS_SITUATIONS).
SITUATION_SYNONYMS.update({'mu': 'superiorite', 'md': 'inferiorite', 'fb': 'contre_attaque', 'pen': 'penalty'})
_AMBIGUOUS_SITUATIONS = {
    'contra': "« Contra » : contre-attaque, ou but / tir de l'adversaire (« en contra ») ?",
    'pp': "« PP » : supériorité (power play) ou penalty ?",
    'x': "« X » : supériorité (extra) ou exclusion subie (infériorité) ?",
    'ex': "« EX » : supériorité (extra) ou exclusion subie (infériorité) ?",
}
# P2-652 : « Drive » (catégorie World Aquatics, P2-646) écrit APRÈS le tir / but (« Goal - Drive », « Shot - Drive -
# Saved ») ou dans la colonne situation = jeu placé, comme « Drive Goal ».
SITUATION_SYNONYMS.update({'drive': 'jeu_place', 'drives': 'jeu_place'})
for _words, _sit in ((_FR_MAN_UP, 'superiorite'), (_FR_MAN_DOWN, 'inferiorite'), (_FR_PLACED, 'jeu_place'),
                     (('en_contre', 'contre_attaque_rapide'), 'contre_attaque'),
                     (('direct_shot', 'coup_franc_direct', 'sur_coup_franc'), 'coup_franc')):  # P1-894
    for _w in _words:
        SITUATION_SYNONYMS.setdefault(_w, _sit)
# P2-447 : « 6/5 » / « 5/6 » (barre oblique, comme « 6-5 » / « 6:5 »), « Even strength » / « Full strength » (= 6 contre 6),
# « Direct free throw » (coup franc direct), « Numerical advantage / inferiority ». « Advantage » seul (règle de
# l'avantage ?), « Set play » (jeu placé ou combinaison ?), « PP » restent refusés.
SITUATION_SYNONYMS.update({
    **{f'{a}{sep}{b}': ('superiorite' if a > b else 'inferiorite' if a < b else 'jeu_place')
       for a in (4, 5, 6) for b in (4, 5, 6) for sep in ('/', '_/_')},
    'even_strength': 'jeu_place', 'full_strength': 'jeu_place', 'direct_free_throw': 'coup_franc',
    'numerical_advantage': 'superiorite', 'numerical_superiority': 'superiorite',
    'numerical_inferiority': 'inferiorite', 'numerical_disadvantage': 'inferiorite',
})
PENALTY_SHOT_TYPES = {'penalty', 'penalties', 'penalty_shot', 'penalty_shots', 'tir_penalty', 'tir_de_penalty',
                      'penalty_5m', '5m', '5_m', 'penalty_throw', 'tir_5m', '5m_penalty', '5_m_penalty', 'penalty_5_m',
                      '5_metre_penalty', '5_meter_penalty', 'penalty_de_5_m', 'penalty_5_metres',
                      # P2-402 : « 5 meter » / « 5 metre » / « 5 meter shot » écrits en toutes lettres (comme « 5m »).
                      '5_meter', '5_metre', '5_meters', '5_metres', '5_meter_shot', '5_metre_shot', 'five_meter',
                      'five_metre', 'five_meter_shot', 'five_metre_shot', 'five_meter_penalty', 'five_metre_penalty'}
PENALTY_SHOT_TYPES.add('pen')  # P2-775 : « PEN » = abréviation courante de penalty (même lecture)
# Période libellée « TAB » / « shootout » : séance de tirs au but (numéro interne 9, jamais affiché
# comme période de jeu, la situation tirs_au_but l'exclut du score du match).
# P2-117 : « Penalties » / « Shoot-out » / « Séance de tirs au but » écrits dans la colonne période (avant : période illisible).
SHOOTOUT_PERIODS = {'tab', 'shootout', 'so', 'tirs_au_but', 'pso', 'penalty_shootout', 'penalties', 'penaltys',
                    'shoot_out', 'penalty_shoot_out', 'seance_de_tirs_au_but', 'seance_tab', 'pens'}
SHOOTOUT_PERIOD_NUMBER = '9'


# P2-442 : abréviation anglaise « Qtr » (« Qtr 2 », « 1st Qtr », « 2nd Qtr. ») : ligne rejetée « période invalide ».
_PERIOD_PREFIX = re.compile(r'^(?:q|p|qt|qtr|per|period|periode|quarter|quart|quart_temps|periodo)[_\-. ]*(\d{1,2})$')
_PERIOD_ORDINAL = re.compile(r'^(\d{1,2})[_ ]*(?:st|nd|rd|th|e|er|re|eme|ere|o|a)?(?:[_ ]*(?:q|qt|qtr|quarter|period|periode|quart|quart_temps))?$')
_OVERTIME = re.compile(r'^(?:ot|prol|prolong|prolongation|prolongations|overtime|extra_time|et)[_\-. ]*(\d)?$')
# P1-307 : rang écrit en toutes lettres (« Deuxième période », « second quarter », « Troisieme ») = numéro de période.
# Limité aux 4 périodes réglementaires (un « cinquième » est ambigu : prolongation ?) ; « Première mi-temps » reste
# rejeté (une mi-temps n'est pas une période).
_PERIOD_WORDS = re.compile(r'^(premier|premiere|first|deuxieme|second|seconde|troisieme|third|quatrieme|fourth)(?=_|$)')
_PERIOD_WORD_RANK = {'premier': 1, 'premiere': 1, 'first': 1, 'deuxieme': 2, 'second': 2, 'seconde': 2,
                     'troisieme': 3, 'third': 3, 'quatrieme': 4, 'fourth': 4}
# P2-330 : libellés de période allemands, hongrois, croates/serbes, néerlandais, espagnols, italiens, russes, grecs
# (« 1. Viertel », « Viertel 2 », « 2. negyed », « 3. četvrtina », « 2de kwart », « 1er cuarto », « 4° tempo »,
# « 1-я четверть », « 1η περίοδος », « Erstes Viertel », « Primo tempo ») : avant, lignes rejetées (« période
# invalide ») et timeline XML / noms de fichier « 2. Viertel.csv » non datés. Toujours AVEC le nom de la période (un rang
# seul — « cuarto » = quart ou quatrième ? — reste rejeté) ; « mi-temps » / « Halbzeit » / « parte » jamais traduits
# (une mi-temps n'est pas une période).
# P2-439 : polonais « 1. kwarta », turc « 2. çeyrek » / « Birinci periyot », tchèque « 1. čtvrtina » / « perioda »,
# portugais « 3º quarto », italien / espagnol « 1° periodo », allemand / néerlandais « 2. Periode » : lignes rejetées
# (« période invalide ») alors que l'en-tête de ces langues était lu (P2-431, P2-432) — toujours AVEC le nom de la période.
_FOREIGN_PERIOD_NOUNS = (r'(?:viertel|negyed|cetvrtina|ctvrtina|kwart|kwarta|cuarto|quarto|tempo|cetvert|periodos|'
                         r'periodo|periode|perioda|periyot|ceyrek|tetarto)')
_FOREIGN_PERIOD_PREFIX = re.compile(r'^' + _FOREIGN_PERIOD_NOUNS + r'[_\-. ]*(\d{1,2})$')
_FOREIGN_PERIOD_ORDINAL = re.compile(r'^(\d{1,2})(?:\.|(?:_?(?:ste|de|e|er|o|a|ja|j|i)))?[_. ]*'
                                     + _FOREIGN_PERIOD_NOUNS + r'$')
_FOREIGN_PERIOD_RANK = {
    'erstes': 1, 'erste': 1, 'erster': 1, 'zweites': 2, 'zweite': 2, 'zweiter': 2, 'drittes': 3, 'dritte': 3,
    'dritter': 3, 'viertes': 4, 'vierte': 4, 'vierter': 4,  # allemand
    'eerste': 1, 'tweede': 2, 'derde': 3, 'vierde': 4,  # néerlandais
    'primer': 1, 'primero': 1, 'segundo': 2, 'tercer': 3, 'tercero': 3,  # espagnol (« cuarto cuarto » ci-dessous)
    'primo': 1, 'secondo': 2, 'terzo': 3, 'quarto': 4,  # italien
    'pervaja': 1, 'vtoraja': 2, 'tretja': 3, 'cetvertaja': 4,  # russe
    'proti': 1, 'defteri': 2, 'triti': 3, 'tetarti': 4,  # grec
    'cuarto': 4,  # « Cuarto cuarto » ; « Cuarto » seul reste rejeté (quart ou quatrième ?)
    # P2-439 : rangs en toutes lettres d'autres langues de water-polo (toujours suivis du nom de la période).
    'primera': 1, 'segunda': 2, 'tercera': 3, 'cuarta': 4,  # espagnol / portugais au féminin
    'primeiro': 1, 'primeira': 1, 'terceiro': 3, 'terceira': 3, 'quarta': 4,  # portugais
    'prima': 1, 'seconda': 2, 'terza': 3,  # italien au féminin
    'elso': 1, 'masodik': 2, 'harmadik': 3, 'negyedik': 4,  # hongrois
    'prva': 1, 'prvi': 1, 'druga': 2, 'drugi': 2, 'treca': 3, 'treci': 3, 'cetvrta': 4, 'cetvrti': 4,  # croate / serbe
    'pierwsza': 1, 'pierwszy': 1, 'trzecia': 3, 'trzeci': 3, 'czwarta': 4, 'czwarty': 4,  # polonais
    'prvni': 1, 'druha': 2, 'druhy': 2, 'treti': 3, 'ctvrta': 4, 'ctvrty': 4,  # tchèque / slovaque
    'birinci': 1, 'ikinci': 2, 'ucuncu': 3, 'dorduncu': 4,  # turc
    'ersten': 1, 'zweiten': 2, 'dritten': 3, 'vierten': 4,  # allemand (« im ersten Viertel »)
    # grec : « Δεύτερη » se translittère « deyteri » (« ευ » lettre par lettre) — « Δεύτερη περίοδος » était rejetée
    # alors que « Πρώτη / Τρίτη / Τέταρτη περίοδος » étaient lues ; « Πρώτο τέταρτο » (premier quart) au neutre.
    'deyteri': 2, 'proto': 1, 'deytero': 2, 'trito': 3, 'tetarto': 4,
}
_FOREIGN_PERIOD_WORD = re.compile(r'^(' + '|'.join(sorted(_FOREIGN_PERIOD_RANK, key=len, reverse=True))
                                  + r')_' + _FOREIGN_PERIOD_NOUNS + r'$')
_FOREIGN_OVERTIME = re.compile(r'^(?:verlangerung|hosszabbitas|produzetak|produzeci|verlenging|prorroga|'
                               r'supplementare|supplementari|overtajm|paratasi|dogrywka|uzatma|prodlouzeni|prorrogacao|prolongamento|'
                               r'prelungire)[_\-. ]*(\d)?$')


def _period_label(value):
    """Libellés de période d'autres outils -> numéro : « Q1 », « P2 », « 3rd », « 4e », « OT » / « Prol. 2 » (5, 6).

    Seules des écritures sans ambiguïté sont traduites ; toute autre valeur est conservée et la validation la rejette
    (ligne listée). La séance de tirs au but est traitée à part (SHOOTOUT_PERIODS)."""
    raw = (value or '').strip()
    key = _norm_name(raw).replace(' ', '_').rstrip('.')
    m = _DEGREE_ORDINAL.match(raw)  # P2-446 : « 4° » (le signe degré disparaît de la clé normalisée)
    if m:
        return m.group(1)
    if not key or key.isdecimal():
        return raw
    # P1-149 : « 1.0 » / « 2,0 » (colonne numérique exportée par pandas, LibreOffice…) = période 1 / 2 ; avant, ligne
    # rejetée avec « invalid literal for int() ». « 1.5 » reste rejeté (jamais arrondi).
    m = re.fullmatch(r'(\d+)[.,]0+', raw)
    if m:
        return str(int(m.group(1)))
    m = _FOREIGN_PERIOD_WORD.match(key)
    if m:
        return str(_FOREIGN_PERIOD_RANK[m.group(1)])
    m = _FOREIGN_PERIOD_PREFIX.match(key) or _FOREIGN_PERIOD_ORDINAL.match(key)
    if m:
        return str(int(m.group(1)))
    m = _FOREIGN_OVERTIME.match(key)
    if m:
        return str(4 + int(m.group(1) or 1))
    m = _PERIOD_WORDS.match(key)
    if m:
        key = str(_PERIOD_WORD_RANK[m.group(1)]) + key[m.end():]
    m = _PERIOD_PREFIX.match(key) or _PERIOD_ORDINAL.match(key)
    if m:
        return str(int(m.group(1)))
    m = _OVERTIME.match(key)
    if m:
        return str(4 + int(m.group(1) or 1))
    # P2-394 : écritures encore refusées alors que sans ambiguïté : « 1T » / « 2°T » (tempo / tiempo), chiffres romains
    # « I » à « IV » (feuilles d'Europe centrale, « III. negyed » déjà lu en toutes lettres), « 1re prolongation ».
    # P1-441 : « 2OT » / « 1 OT » / « 3OT » (2ᵉ prolongation, feuilles nord-américaines) étaient lus comme « 2°T »
    # (2ᵉ tempo) — les buts de prolongation comptés en 2ᵉ PÉRIODE, sans alerte. La lettre O (et non « ° » / « º »)
    # désigne la prolongation.
    m = _OT_SUFFIX.match(raw)
    if m:
        return str(4 + int(m.group(1)))
    m = _TEMPO_SHORT.match(key.replace('°', ''))
    if m:
        return m.group(1)
    m = _ROMAN_PERIOD.match(key)
    if m:
        return str(_ROMAN_RANK[m.group(1)])
    m = _OVERTIME_ORDINAL.match(key)
    if m:
        return str(4 + int(m.group(1)))
    # P2-446 : « Quarter Four » / « Period two » (rang cardinal anglais après le mot), « Q IV » (chiffre romain après Q),
    # « 4° » / « 3º » (ordinal italien / espagnol seul). Limité aux 4 périodes réglementaires.
    m = _PERIOD_CARDINAL.match(key) or _PREFIX_ROMAN.match(key)
    if m:
        return str(_CARDINAL_RANK.get(m.group(1)) or _ROMAN_RANK[m.group(1)])
    return raw


_CARDINAL_RANK = {'one': 1, 'two': 2, 'three': 3, 'four': 4}
_PERIOD_CARDINAL = re.compile(r'^(?:q|qt|qtr|quarter|per|period)[_\-. ]*(one|two|three|four)$')
_PREFIX_ROMAN = re.compile(r'^(?:q|qt|qtr|quarter|per|period|periode|quart|periodo)[_\-. ]*(iv|iii|ii|i)$')
_DEGREE_ORDINAL = re.compile(r'^\s*([1-4])\s*[°º]\s*$')


_TEMPO_SHORT = re.compile(r'^(?=t[1-4]$|[1-4]_*o?_*t$)t?([1-4])(?:_*o?_*t)?$')  # P1-899 : « T1 » comme « 1T »
_OT_SUFFIX = re.compile(r'^\s*([1-9])\s*-?\s*[oO][tT]\.?\s*$')
_ROMAN_RANK = {'i': 1, 'ii': 2, 'iii': 3, 'iv': 4}
_ROMAN_PERIOD = re.compile(r'^(iv|iii|ii|i)\.?(?:[_. ]*(?:q|qt|quarter|period|periode|quart|quart_temps|periodo|tempo))?$')
_OVERTIME_ORDINAL = re.compile(r'^([1-9])_*(?:st|nd|rd|th|e|er|re|eme|ere|o|a)?_*(?:prol|prolongation|ot|overtime|'
                               r'extra_time|tempo_supplementare)\.?$')


_CLOCK_MARKS = re.compile(r"^(\d{1,2})\s*(?:'|’|′|m|mn|min)\s*(\d{1,2}(?:[.,]\d+)?)\s*(?:''|’’|\"|″|”|s|sec)?$", re.I)


# P2-444 : secondes restantes suivies de leur unité (« 465 s », « 45sec », « 30 secondes ») : même lecture que « 465 »
# (secondes, déjà acceptées sans unité) ; avant, « chrono '465s' illisible ».
_CLOCK_SECONDS_UNIT = re.compile(r'^(\d{1,3}(?:[.,]\d+)?)\s*(?:s|sec|secs|seconde|secondes|second|seconds)\.?$', re.I)


# « h:mm:ss » d'un tableur (Google Sheets, CSV enregistré depuis Excel) (P2-87).
_CLOCK_HMS = re.compile(r'^(\d{1,2}):([0-5]\d):([0-5]\d(?:[.,]\d+)?)$')  # P1-1000 : « 00:07:15,3 » (virgule française) aussi


# P2-144 : durées ISO 8601 (« PT5M32S », « PT45.5S », « PT1H2M3S ») des exports JSON / API. Sans ambiguïté.
_ISO_DURATION = re.compile(r'^PT(?=\d)(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:[.,]\d+)?)S)?$', re.I)


def _iso_seconds(raw):
    """« PT5M32S » -> 332.0 ; None si ce n'est pas une durée ISO 8601 complète."""
    m = _ISO_DURATION.match(raw)
    if not m or not any(m.groups()):
        return None
    h, mm, ss = m.group(1), m.group(2), m.group(3)
    return int(h or 0) * 3600 + int(mm or 0) * 60 + float((ss or '0').replace(',', '.'))


def _clock_label(value):
    """Chrono écrit « 7'30 », « 7'30'' », « 7 min 30 » ou « 7m30s » -> « 7:30 » (P2-47). « 7.30 » (minutes décimales
    ou m.ss ?) n'est PAS traduit : ambigu, la validation le lit comme des secondes et l'erreur est listée."""
    raw = (value or '').strip()
    iso = _iso_seconds(raw)
    if iso is not None:
        if iso >= 3600:
            return raw  # une heure de chrono : laissée, la validation la refuse
        sec = iso % 60
        return f"{int(iso // 60)}:{f'{sec:04.1f}' if sec % 1 else f'{int(sec):02d}'}"
    hms = _CLOCK_HMS.match(raw)
    if hms:
        h, mm, ss = int(hms.group(1)), hms.group(2), hms.group(3).replace(',', '.')
        if h == 0:
            return f"{int(mm)}:{ss}"  # « 00:07:30 » (h:mm:ss d'un tableur) = 7:30
        if float(ss) == 0:
            return f"{h}:{mm}"  # « 7:30:00 » : « 7:30 » tapé m:ss, lu comme 7 h 30 par le tableur (P2-87)
        return raw  # vraie durée en heures : laissée, la validation la refuse
    unit = _CLOCK_SECONDS_UNIT.match(raw)
    if unit:
        return unit.group(1).replace(',', '.')
    whole = re.fullmatch(r'(\d{1,2})\s*(?:min|mn|minutes?|\'|’)|:([0-5]\d)', raw, re.I)
    if whole:  # P1-899 : « 7 min » = 7:00, « :45 » = 0:45 (avant : « chrono illisible », ligne rejetée)
        return f"{int(whole.group(1))}:00" if whole.group(1) else f"0:{whole.group(2)}"
    m = _CLOCK_MARKS.match(raw)
    if not m:
        return raw
    sec = m.group(2).replace(',', '.')
    return f"{int(m.group(1))}:{sec if '.' in sec else sec.zfill(2)}"


# « 7.0 » / « 7,0 » : colonne de bonnets exportée en nombres décimaux (pandas, LibreOffice) = bonnet 7 (P1-151) ; sinon
# « 7.0 » et « 7 » faisaient deux joueuses distinctes (buts, passes décisives éclatés). « 7.5 » reste tel quel.
# P2-448 : « Bonnet 7 » (français), « Nr. 7 » / « Nummer 7 » (allemand, néerlandais) aussi.
# P2-769 : « Joueuse 7 », « Joueur n°7 », « Player 7 », « Gardienne 1 » = bonnet (avant : joueuse « Joueuse 7 » distincte de « 7 »).
# P2-791 : rôle + mot « bonnet » + marque ensemble, avec « : » / « . » (« Cap #7 », « Bonnet n°7 », « Cap. 7 », « GK: 1 »,
# « Gardienne : 1 ») : avant, « Cap #7 » / « Bonnet n°7 » donnaient une joueuse 7 NOMMÉE « Cap » / « Bonnet » et « GK: 1 »
# une joueuse à part. Même préfixe devant un nom (« Joueuse 7 Dupont », « Player #7 Dupont », « Nr. 7 Dupont »).
_CAP_PREFIX = (r'(?:(?:joueuses?|joueurs?|player|gardiennes?|gardiens?|goalkeeper|goalie|keeper|passeuses?|passeurs?|gk)'
               r'\s*[:.]?\s*)?(?:(?:num(?:ero|éro)?|cap|bonnet|nr|nummer)\s*[:.]?\s*)?(?:#|n°|n º|no\.?|nº)?\s*')
_CAP = re.compile(r'^' + _CAP_PREFIX + r'0*(\d{1,2})(?:[.,]0+)?$', re.I)
# P1-900 : « N5 » (n° 5), « B5 » (bonnet, blanc ou bleu 5) : le bonnet 5 dans toutes les lectures ; avant, une joueuse « N5 » à part
# de « 5 » dans le même match (buts éclatés).
_CAP_LETTER = re.compile(r'^[nb]\s*0*([1-9]\d?)$', re.I)


# P1-153 : bonnet ET nom dans la même case (« 7 Dupont », « #7 - Dupont », « Dupont (7) », « Dupont #7 ») = bonnet 7,
# comme quand les colonnes Cap et Player sont séparées (P1-54 : le bonnet l'emporte). Avant, « 7 Dupont » et « 7 »
# faisaient deux joueuses (buts éclatés, feuille de totaux jamais rapprochée). « Dupont 7 » (sans marque) reste tel quel.
_CAP_NAME = re.compile(r'^(?:[(\[]\s*)?' + _CAP_PREFIX + r'0*(?P<cap>\d{1,2})\s*(?:[-–.):\]/,|]\s*|\s+)'
                       r'(?P<name>(?:[^\W\d_][\'’]?[^\W\d_]|[^\W\d_]\.\s*[^\W\d_]{2})[\w\'’ .-]*)$',
                       re.I)  # P2-764 : « (7) Dupont », « [7] Dupont » aussi ; P2-785 : « 7 O'Neil », « 7 D'Amico »
# P2-787 : « 7/Dupont », « #7 / Dupont » (barre oblique après le bonnet) = bonnet 7 nommé Dupont, comme « 7 - Dupont ».
# P2-788 : « 7, Dupont », « 7 | Dupont » (virgule, barre) aussi ; « Dupont, Marie (7) » (nom « Nom, Prénom ») aussi ;
# « 7 Dupont GK » (marque de gardienne APRÈS le nom) = bonnet 7 nommé Dupont (avant : nom « Dupont GK », autre que « Dupont »).
_NAME_GOALIE_MARK = re.compile(r'\s+(?:gk|goalie|goalkeeper|gardienne?)$', re.I)
# P2-790 : « Dupont #07 » (avant : nom « Dupont #0 »), « Dupont (n°7) » (avant : nom « Dupont (n° »), « Dupont n°7 »,
# « Dupont No.7 », « Dupont [7] », « 7 (Dupont) », « 7 M. Dupont » (initiale du prénom) = bonnet 7 nommé Dupont.
_NAME_CAP = re.compile(r'^(?P<name>[^\W\d_][\w\'’ .,-]*?)\s*(?:[(\[]\s*(?:#|n°|nº|no\.?)?\s*0*(?P<cap>\d{1,2})\s*[)\]]'
                       r'|(?:#|(?<!\w)(?:n°|nº|no\.?))\s*0*(?P<cap2>\d{1,2}))$', re.I)
_CAP_BRACKET_NAME = re.compile(r'^(?:#|n°|nº|no\.?)?\s*0*(?P<cap>\d{1,2})\s*[(\[]\s*'
                               r'(?P<name>[^\W\d_][\'’]?[^\W\d_][\w\'’ .,-]*?)\s*[)\]]$', re.I)


# P1-393 : marque de capitaine / gardienne collée au bonnet (« 7 (C) », « 7C », « 7* », « 1 (GK) », « Dupont (7) (C) ») :
# avant, « 7 (C) » restait un joueur DISTINCT de « 7 » (stats de la capitaine coupées en deux lignes, sans avertissement).
# P2-448 : « 1 GK » / « 13 Goalie » (marque de gardienne SANS parenthèses après le bonnet) : avant, joueuse « 1 » nommée « GK ».
_ROLE_MARK = re.compile(r'(?:\s*\(\s*(?:c|cap|capt|capitaine|captain|k|gk|g|gb|gdb|goal|gardienne?)\s*\.?\s*\)|\s*\*|(?<=\d)\s*c'
                        r'|(?:(?<=\d)|(?<=\d[ab]))\s*(?:gk|gb|gdb|goalie|goalkeeper|gardienne?))$', re.I)  # P2-784 : « 13GK » collé aussi
# P2-786 : « 1A GK » / « 1B (GK) » (bonnet lettré + marque de gardienne) aussi : avant, joueuse « 1A GK » à part de « 1A ».


# P2-789 : marque de rôle AVANT le bonnet ou ENTRE bonnet et nom (« (C) 7 Dupont », « GK 1 », « 1 (GK) Dupont ») : avant,
# joueuse « (C) 7 Dupont » / « GK 1 » à part du bonnet 7 / 1. Retirée seulement si un bonnet la suit / la précède.
_LEAD_ROLE_MARK = re.compile(r'^(?:\(\s*(?:c|cap|capt|capitaine|captain|k|gk|gb|gdb|gardienne?)\s*\.?\s*\)|gk|gb|gdb)\s*'
                             r'(?=(?:#|n°|nº|no\.?)?\s*\d)', re.I)
_MID_ROLE_MARK = re.compile(r'^((?:#|n°|nº|no\.?)?\s*\d{1,2}(?:-?[ab])?)\s*\(\s*(?:c|cap|capt|capitaine|captain|k|gk|gb|gdb|'
                            r'gardienne?)\s*\.?\s*\)\s*(?=[^\W\d_])', re.I)


def _strip_role_mark(raw):
    """Retire UNE marque de rôle finale si ce qui reste contient un bonnet (« 7 (C) » -> « 7 ») ; sinon inchangé."""
    raw = _MID_ROLE_MARK.sub(r'\1 ', _LEAD_ROLE_MARK.sub('', raw))
    bare = _ROLE_MARK.sub('', raw).strip()
    return bare if bare != raw and re.search(r'\d', bare) else raw


def _note_cap_clash(clean, cap, other, role):
    """P2-773 : colonne « nom » qui porte un AUTRE bonnet (« 9 » à côté du bonnet 7) : avant, la joueuse 7 s'appelait « 9 »
    (nom de la passeuse / gardienne : écarté sans mention). Rien n'est tranché : le bonnet de la colonne bonnet reste,
    la contradiction est notée « à vérifier ». Renvoie True si contradiction."""
    if not (cap.isdecimal() and other.isdecimal()) or int(cap) == int(other):
        return False
    mention = f"bonnet {cap} mais colonne nom « {other} » (autre bonnet) : {role} à vérifier"
    clean['note'] = (mention + (' — ' + clean['note'] if clean.get('note') else ''))[:200]
    return True


def split_cap_name(value):
    """« 7 Dupont » / « Dupont (7) » -> ('7', 'Dupont') ; sinon (_cap_label(value), '')."""
    raw = _strip_role_mark((value or '').strip())
    if _CAP.match(raw):  # P2-769 : « Player #7 » = bonnet 7, sans nom « Player »
        return _cap_label(raw), ''
    for pattern in (_CAP_NAME, _NAME_CAP, _CAP_BRACKET_NAME):
        m = pattern.match(raw)
        if m:
            cap = m.group('cap') or m.groupdict().get('cap2')
            name = m.group('name').strip(" -–.):(#[]/,|").strip()
            return str(int(cap)), (_NAME_GOALIE_MARK.sub('', name).strip() or name)
    lettered = _lettered_cap_name(raw)
    if lettered:
        return lettered
    return _cap_label(raw), ''


# P2-786 : bonnet LETTRÉ + nom dans la même case (« 1A Dupont », « #1-B - Martin », « Dupont (1A) », « Dupont #1b ») = bonnet
# « 1A » nommé Dupont, comme « 7 Dupont » (P1-153). Avant, joueuse « 1A Dupont » à part de la gardienne « 1A » (P2-783).
# Lettre collée au bonnet ou après un tiret seulement (« 1 A Dupont » : équipe A ? reste tel quel), suivie d'un séparateur.
_LETTER_CAP_NAME = re.compile(r'^(?:#|n°|nº|no\.?)?\s*0*(?P<cap>\d{1,2})-?(?P<letter>[ab])(?:\s*[-–.):\]]\s*|\s+)'
                              r'(?P<name>[^\W\d_][\'’]?[^\W\d_][\w\'’ .-]*)$', re.I)
_NAME_LETTER_CAP = re.compile(r'^(?P<name>[^\W\d_][\w\'’ .-]*?)\s*(?:\(\s*(?:#|n°|nº|no\.?)?\s*0*(?P<cap>\d{1,2})-?(?P<letter>[ab])\s*\)'
                              r'|#\s*0*(?P<cap2>\d{1,2})-?(?P<letter2>[ab]))$', re.I)


def _lettered_cap_name(raw):
    """P2-786 : « 1A Dupont » / « Dupont (1A) » -> ('1A', 'Dupont') ; sinon None."""
    for pattern in (_LETTER_CAP_NAME, _NAME_LETTER_CAP):
        m = pattern.match(raw)
        if m:
            cap = m.group('cap') or m.groupdict().get('cap2')
            letter = m.group('letter') or m.groupdict().get('letter2')
            name = m.group('name').strip(" -–.):(#[]").strip()
            if name:
                return str(int(cap)) + letter.upper(), name
    return None


# P2-792 : marque de rôle seule dans la colonne NOM (« Dupont (C) », « Dupont GK », « Dupont* », « GK ») à côté d'un bonnet :
# avant, joueuse nommée « Dupont (C) » / « GK » (deux noms pour une même joueuse entre fichiers, gardienne nommée « GK »).
_NAME_ROLE_MARK = re.compile(r'(?:\s*\(\s*(?:c|cap|capt|capitaine|captain|k|gk|g|gb|gdb|goal|gardienne?)\s*\.?\s*\)|\s*\*'
                             r'|\s+(?:gk|goalie|goalkeeper|gardienne?))$', re.I)
_ROLE_ONLY_NAME = re.compile(r'^\(?\s*(?:c|cap|capt|capitaine|captain|gk|gb|gdb|goalie|goalkeeper|gardienne?)\s*\.?\s*\)?$', re.I)


def check_cap_name(cap, name, role='joueuse'):
    """Nom lu dans une colonne « nom » à côté du bonnet ``cap`` -> (nom retenu, mention à vérifier ou '').

    « (7) Dupont » / « Dupont #7 » à côté du bonnet 7 -> « Dupont » (P2-767) ; bonnet ou nombre CONTRAIRE (« Dupont (9) »,
    « Dupont 9 » à côté du bonnet 7) ou deux noms (« Dupont / Martin ») -> nom écarté, mention (P2-767, P2-772, P1-766) ;
    marque de rôle (« Dupont (C) », « GK ») retirée (P2-792). Partagé par l'import d'actions et les feuilles de totaux."""
    name = ' '.join(str(name or '').split())
    if not name or not cap:
        return name, ''
    if _ROLE_ONLY_NAME.fullmatch(name):
        return '', ''
    stripped = _NAME_ROLE_MARK.sub('', name).strip()
    if stripped and stripped != name and re.search(r'[^\W\d_]', stripped):
        name = stripped
    if _two_names(name):
        return '', f"deux noms « {name[:24]} » pour le bonnet {cap} : nom de la {role} non retenu"
    split_cap, rest = split_cap_name(name)
    bare = None if rest or _cap_label(name).isdecimal() else _NAME_NUMBER.match(name)  # « Joueuse 7 » : P2-769
    if bare:
        # P2-772 : colonne nom « Dupont 7 » (nom puis nombre sans marque) à côté du bonnet 7 : avant, la joueuse
        # s'appelait « Dupont 7 » ; à côté du bonnet 9, nom « Dupont 7 » donné au bonnet 9 sans mention.
        split_cap, rest = str(int(bare.group('cap'))), bare.group('name').strip()
    if rest and split_cap.isdecimal() and str(cap).isdecimal():
        if split_cap != str(cap):
            # P2-767 : bonnet 7 mais nom « (9) Dupont » : contradiction jamais tranchée, le nom est écarté.
            return '', (f"bonnet {cap} mais nom « {name[:24]} » ({'nombre' if bare else 'bonnet'} {split_cap}) : "
                        f"nom de la {role} non retenu, à vérifier")
        return rest, ''  # P2-767 : « (7) Dupont » à côté du bonnet 7 -> « Dupont »
    return name, ''


def _cap_label(value):
    """Bonnet écrit « #4 », « 04 », « N°4 », « No. 4 », « Cap 4 » -> « 4 » (P1-50) : sinon une même joueuse
    apparaissait sur deux lignes (« #4 » et « 4 ») quand les fichiers viennent d'outils différents. Un nom ou une
    autre écriture est conservé tel quel."""
    raw = (value or '').strip()
    bare = _strip_role_mark(raw)
    if bare != raw:
        label = _cap_label(bare)
        if label.isdecimal() or _LETTER_CAP.fullmatch(label):  # P2-786 : « 1B (GK) » = « 1B »
            return label
    inner = re.fullmatch(r'[(\[]\s*([^()\[\]]+?)\s*[)\]]', raw)
    if inner:  # P2-764 : bonnet entre parenthèses « (7) », « [#7] » : avant, une joueuse « (7) » à part de « 7 »
        label = _cap_label(inner.group(1))
        if label.isdecimal():
            return label
    for pattern in (_CAP, _CAP_LETTER, _CAP_NAME, _NAME_CAP, _CAP_BRACKET_NAME):
        m = pattern.match(raw)
        if m:
            return str(int(next(g for g in m.groups() if g and g.isdecimal())))
    named = _lettered_cap_name(raw)
    if named:  # P2-786 : « 1A Dupont » = bonnet « 1A »
        return named[0]
    lettered = _LETTER_CAP.fullmatch(raw)
    if lettered:  # P2-783 : « 1a » / « 1-A » / « 01A » = bonnet « 1A » (gardienne remplaçante, feuilles US)
        return str(int(lettered.group(1))) + lettered.group(2).upper()
    named = _NAME_ROLE_MARK.sub('', raw).strip()
    if named != raw and not re.search(r'\d', raw) and len(re.findall(r'[^\W\d_]', named)) >= 2:
        # P2-793 : joueuse désignée par son NOM avec marque de rôle (« Dupont (C) », « Martin GK », « Dupont* ») : avant,
        # joueuse « Dupont (C) » à part de « Dupont » (buts éclatés sur deux lignes). Marque retirée ; « GK » seul inchangé.
        return named
    return raw


# P2-783 : bonnet suivi d'une lettre A / B (« 1A », « 1-B » : gardiennes remplaçantes des feuilles US / NFHS). Avant, « 1A »,
# « 1a » et « 1-A » faisaient trois joueuses (tirs / arrêts éclatés). Une seule écriture « 1A » ; « 1A » reste DISTINCTE de
# « 1 » (autre joueuse). « 1 A » (espace : équipe A ?) et les autres lettres (« 7C » = capitaine, P1-393) ne sont pas lus ainsi.
_LETTER_CAP = re.compile(r'(?:#|n°|nº|no\.?)?\s*0*(\d{1,2})-?([ab])', re.I)


def _qualified_shot_issue(issue):
    """P2-240 : issue d'un TIR écrite « Réussi » (= but : « tir réussi ») ou « Raté (arrêt) » / « Raté - hors cadre » /
    « Manqué : poteau » (l'échec précisé par son issue réelle) -> issue canonique. Toute autre valeur rendue telle quelle
    (« Raté » seul reste ambigu et refusé, P2-130)."""
    if issue in ('reussie', 'reussi', 'tir_reussi'):
        return 'but'
    if issue == 'ratee':  # P2-733 : « Ratée » sur un TIR (« ratee » = passe ratée ailleurs) : « raté », ambigu
        return 'rate'
    m = re.fullmatch(r'(?:rate|manque|missed|miss|echec|non_marque)_*[(:\-]*_*(.+?)[)_]*', issue or '')
    if m:
        rest = m.group(1).strip('_()-:')
        rest = ISSUE_SYNONYMS.get(rest, rest)
        if rest in SHOT_ISSUES - {'but'}:
            return rest
    return issue


def _vocab(value, synonyms):
    # P2-190 : ponctuation finale d'emphase (« Goal! », « Saved. ») ignorée ; « ? » est gardé (doute = rejet).
    key = _norm_name(value).rstrip('!. ').replace(' ', '_')
    if key not in synonyms and synonyms is ISSUE_SYNONYMS:
        key = _masculine_issue(key)
    return synonyms.get(key, key)


# P1-736 : perte « gagnée », « obtenue », « provoquée », « forcée », « récupérée » (« Turnover won », « Turnover drawn »,
# « Turnover forced ») : sens inverse possible (perte PROVOQUÉE par l'équipe de la ligne = ballon récupéré, la perte est
# celle de l'adversaire). Avant : comptée en silence comme perte de l'équipe de la ligne. Refusée avec la raison.
TURNOVER_DIRECTION_WORDS = frozenset({'gagne', 'gagnee', 'won', 'obtenue', 'obtenu', 'provoquee', 'provoque', 'drawn',
                                      'earned', 'forced', 'forcee', 'force', 'recuperee', 'recupere', 'caused',
                                      'causee', 'cause'})
# P2-737 : issues de passe / relance / duel / possession écrites autrement (féminin, synonymes) : avant « issue de passe :
# ratee ou reussie » sans lecture, alors que le sens est sûr (une passe « manquée », « perdue », « interceptée » est
# ratée). « Ratée » d'une POSSESSION reste refusée avec sa raison (perte ou tir raté ?).
# Participe au MASCULIN (« Raté », « Manqué ») sur une passe : non lu (décision de test_analytics_merge_conflicts : accord
# d'un tir, possible colonne décalée) ; seuls la forme féminine et les mots sans genre sont lus.
PASS_FAILED_WORDS = frozenset({'manquee', 'loupee', 'foiree', 'perdue', 'interceptee', 'intercepted', 'mauvaise',
                               'echec', 'echouee', 'incomplete', 'non_reussie', 'contree', 'pas_reussie', 'imprecise',
                               'inaccurate', 'missed', 'miss', 'failed', 'lost'})
# P2-1164 : « Unsuccessful », « Fail », « Failure », « Not completed », « Out » (ballon sorti), « Blocked » (passe contrée) sur une
# passe / relance : avant, action rejetée « issue de passe : ratee ou reussie » alors que le sens est sûr (passe ratée).
PASS_FAILED_WORDS |= {'unsuccessful', 'unsuccesful', 'fail', 'failure', 'not_completed', 'not_complete', 'uncompleted',
                      'out', 'out_of_bounds', 'blocked', 'bloquee'}
PASS_OK_WORDS = frozenset({'bonne', 'reussite', 'validee', 'valide', 'completee', 'completed', 'accurate', 'precise',
                           'good', 'ok'})
DUEL_WON_WORDS = frozenset({'remporte', 'remportee', 'gagnee'})
FAILED_ACTION_WORDS = frozenset({'ratee', 'rate', 'manque', 'manquee', 'loupe', 'loupee', 'foire', 'echec', 'echoue',
                                 'echouee', 'perdu', 'tentee', 'tente', 'tentative', 'attempted', 'attempt', 'non_reussie',
                                 'non_marque', 'incomplete', 'missed', 'miss'})
# « but », « non » sur une interception / un contre : possible colonne décalée, gardé et signalé « issue non utilisée »
# (décision P3-451 / P2-477), pas refusé ici.
POSSESSION_LOST_WORDS = frozenset({'perdu', 'ballon_perdu', 'balle_perdue'})
# P2-739 : fin de possession écrite comme sur une feuille de match (« Exclusion provoquée », « Tir arrêté », « Temps
# écoulé », « Fin de période », « Interception », « Mauvaise passe ») : avant « issue de possession inconnue ». Chaque mot
# n'a qu'un sens du point de vue de l'équipe en possession ; « Exclusion », « Penalty », « Tir » seuls restent refusés
# AVEC leur raison (sens ou issue du tir inconnus).
POSSESSION_ISSUE_VARIANTS = {
    **{k: 'exclusion_obtenue' for k in ('exclusion_provoquee', 'exclusion_gagnee', 'exclusion_subie', 'exclusion_recue',
                                       'exclusion_adverse', 'exclu_adverse')},
    **{k: 'penalty_obtenu' for k in ('penalty_provoque', 'penalty_gagne', 'penalty_subi', 'penalty_recu',
                                    'penalite_obtenue', 'penalty_adverse', '5m_obtenu', '5_m_obtenu')},
    **{k: 'tir_rate' for k in ('tir_manque', 'tir_arrete', 'tir_rate_', 'tir_hors_cadre', 'tir_contre', 'tir_sur_poteau',
                              'tir_poteau', 'tir_non_cadre', 'tir_bloque', 'tir_sans_but', 'arret', 'hors_cadre',
                              'contre', 'poteau', 'shot_saved', 'shot_blocked', 'saved_shot', 'blocked_shot')},
    **{k: 'fin_30s' for k in ('temps_ecoule', '30_s', '30s', '30_sec', '30_secondes', 'fin_des_30_s', 'fin_des_30s',
                             'shot_clock', 'shot_clock_violation', 'violation_30_s', 'depassement_30_s',
                             'possession_ecoulee')},
    **{k: 'fin_periode' for k in ('fin_de_periode', 'fin_du_quart', 'fin_de_quart', 'fin_du_quart_temps',
                                 'fin_de_quart_temps', 'end_of_period', 'end_of_quarter', 'fin_du_temps', 'mi_temps',
                                 'buzzer', 'sirene', 'fin_de_match', 'fin_du_match')},
    **{k: 'perte' for k in ('interception', 'interceptee', 'intercepte', 'mauvaise_passe', 'passe_ratee',
                           'faute_offensive', 'offensive_foul', 'steal', 'ballon_vole', 'balle_volee')},
}
POSSESSION_ISSUE_VARIANTS.update({k: 'perte' for k in (  # P1-894
    'contre_faute', 'contrefaute', 'contra_foul', 'balle_coulee', 'ballon_coule', "ballon_sous_l'eau", 'ballon_sous_l_eau',
    'ball_under', 'passe_interceptee', 'hors_jeu_2m', 'hors_jeu_2_m')})
POSSESSION_AMBIGUOUS = {'exclusion': "exclusion obtenue par l'équipe en possession ou exclusion offensive (perte) ?",
                        'penalty': 'penalty obtenu par l\'équipe en possession ?', 'tir': 'tir marqué ou raté ?',
                        'shot': 'tir marqué ou raté ?', 'exclu': "exclusion obtenue ou exclusion offensive ?"}


# P1-743 : issue d'une EXCLUSION qui en précise la nature. Avant : « Définitive », « Avec remplacement » gardés comme
# issue inutilisée (joueuse encore « en jeu » après son exclusion pour le reste du match : temps de jeu, +/- et contrôles
# faux) ; « Penalty », « Avec penalty », « + penalty » : penalty concédé PERDU en silence (exclusion seule comptée).
EXCLUSION_DEFINITIVE_WORDS = frozenset({'definitive', 'definitif', 'exclusion_definitive', 'definitivement',
                                        'pour_le_reste_du_match', 'reste_du_match', 'sans_remplacement',
                                        'exclusion_definitive_sans_remplacement', 'for_the_rest_of_the_game',
                                        'rest_of_game', 'rest_of_the_game', 'game_ejection'})
EXCLUSION_EWS_WORDS = frozenset({'avec_remplacement', 'ews', 'with_substitution', 'exclusion_avec_remplacement',
                                 'exclusion_definitive_avec_remplacement', 'exclusion_with_substitution', 'avec_substitution'})
EXCLUSION_OFFENSIVE_WORDS = frozenset({'offensive', 'en_attaque', 'attaque', 'offensif', 'offense'})
EXCLUSION_PLUS_PENALTY_WORDS = frozenset({'avec_penalty', '+_penalty', '+penalty', 'et_penalty', 'plus_penalty',
                                          'and_penalty', 'with_penalty', '+_5m', '+5m', 'avec_5m', 'et_5m', '+_5_m',
                                          'exclusion_+_penalty', 'exclusion_et_penalty', 'exclusion_avec_penalty',
                                          'exclusion_and_penalty', '+_penalite', 'avec_penalite', 'et_penalite'})
# Types « Exclusion + penalty » / « Exclusion définitive » (la case type dit tout) : même lecture.
EXCLUSION_PLUS_PENALTY_TYPES = frozenset({'exclusion_+_penalty', 'exclusion_et_penalty', 'exclusion_avec_penalty',
                                          'exclusion_and_penalty', 'exclusion_+penalty', 'exclusion+penalty',
                                          'exclusion_plus_penalty', 'exclusion_with_penalty', 'exclusion_+_5m',
                                          'exclusion_et_5m', 'exclusion_avec_5m', 'exclusion_et_penalite',
                                          'exclusion_+_penalite', 'exclusion_avec_penalite'})
EXCLUSION_DEFINITIVE_TYPES = frozenset({'exclusion_definitive', 'exclusions_definitives',
                                        'exclusion_definitive_sans_remplacement'})


def _described_shot(clean):
    """P0-956 : but ou tir suivi de mots descriptifs tous connus (``shot_words.describe``) ; sinon, pour un but, refus qui dit qu'il ne compte pas."""
    key = clean['type']
    if not key.startswith(('but_', 'tir_')) or _goal_as_shot_type(key) or any(key in known for known in (
            TYPES, TYPE_SYNONYMS, COMPOSITE_TYPES, SITUATION_SHOT_TYPES, SHOT_ZONE_TYPES, SHOT_TECHNIQUE_TYPES, FAILED_SHOT_TYPES, FAILED_PENALTY_TYPES,
            PENALTY_SHOT_TYPES, ON_TARGET_TYPES, GOAL_AGAINST_TYPES, SAVE_TYPES, UNCOUNTED_TYPES, ASSIST_TYPES, EARNED_TYPES)):
        return
    from analytics.shot_words import describe
    issue = clean['issue']
    found = describe(key, has_issue=issue in SHOT_ISSUES)
    if found is None or issue and found['issue'] and issue != found['issue'] or any(
            clean.get(f) and found[f] and str(clean[f]).lower() != found[f] for f in ('situation', 'zone')):
        if key.startswith('but_') and found is None:
            clean['_erreur'] = (f"but suivi d'une précision non comprise (« {key[4:].replace('_', ' ')[:30]} ») : ce but N'EST PAS compté — écrire « But » seul et "
                                "mettre la précision dans une colonne note")
        elif key.startswith('tir_') and not issue and describe(key, has_issue=True) is not None:
            clean['_erreur'] = (f"tir ({key[4:].replace('_', ' ')[:30]}) sans issue — préciser l'issue du tir (attendu : arret, but, contre, hors_cadre, "
                                "poteau)")
        return
    clean['type'], clean['issue'] = 'tir', found['issue'] or issue
    for field in ('situation', 'zone'):
        if found[field]:
            clean[field] = found[field]
    if found['note']:
        _note_head(clean, found['note'])


def _note_head(clean, head):
    note = str(clean.get('note') or '').strip()
    if not note.lower().startswith(head):
        clean['note'] = (head + (' — ' + note if note else ''))[:200]


def _exclusion_issue_detail(clean):
    """P1-743 : nature de l'exclusion écrite en issue -> note lue par les statistiques, ou penalty concédé ajouté, ou refus
    motivé (« Penalty » seul : exclusion ET penalty, ou penalty à la place ?). Rend True si l'issue a été traitée."""
    key = _norm_name(clean.get('_issue_brute') or '').rstrip('!. ').replace(' ', '_')
    issue = clean['issue']
    words = {issue, key}
    if words & EXCLUSION_DEFINITIVE_WORDS:
        _note_head(clean, 'exclusion définitive')
    elif words & EXCLUSION_EWS_WORDS:
        _note_head(clean, 'exclusion avec remplacement')
    elif words & EXCLUSION_OFFENSIVE_WORDS:
        _note_head(clean, 'exclusion offensive')
    elif words & EXCLUSION_PLUS_PENALTY_WORDS:
        clean['_plus_penalty'] = True
    elif words & FOUL_ISSUE_PENALTY:
        clean['_erreur'] = (f"exclusion d'issue « {clean.get('_issue_brute') or issue} » : exclusion ET penalty concédé, "
                            "ou penalty concédé à la place de l'exclusion ? — coder « exclusion + penalty » (ou deux "
                            "lignes), ou le type penalty_concede seul")
        return True
    else:
        return False
    clean['issue'] = ''
    return True


# P1-744 : même lecture pour un PENALTY CONCÉDÉ dont l'issue nomme une exclusion. Avant : « Brutalité » (exclusion pour
# le reste du match + penalty) et « Avec exclusion » / « + exclusion » comptaient le penalty seul (exclusion perdue).
PENALTY_PLUS_EXCLUSION_WORDS = frozenset({'avec_exclusion', '+_exclusion', '+exclusion', 'et_exclusion', 'plus_exclusion',
                                          'and_exclusion', 'with_exclusion', 'penalty_+_exclusion', 'penalty_et_exclusion',
                                          'penalty_avec_exclusion', 'and_exclusion_foul', '+_exclu', 'avec_exclu'})


def _penalty_issue_detail(clean):
    """P1-744 : nature d'un penalty concédé écrite en issue -> brutalité, exclusion ajoutée, ou refus motivé
    (« Exclusion » seule : les deux, ou exclusion à la place ?). Rend True si l'issue a été traitée."""
    key = _norm_name(clean.get('_issue_brute') or '').rstrip('!. ').replace(' ', '_')
    words = {clean['issue'], key}
    if words & BRUTALITY_TYPES:
        clean['type'], clean['issue'] = 'brutalite', ''  # exclusion (note brutalité) + penalty, comme le type
    elif words & PENALTY_PLUS_EXCLUSION_WORDS:
        clean['type'], clean['issue'], clean['_plus_penalty'] = 'exclusion', '', True
    elif words & (FOUL_ISSUE_EXCLUSION - {'faute_grave'}):
        clean['_erreur'] = (f"penalty concédé d'issue « {clean.get('_issue_brute') or clean['issue']} » : penalty ET "
                            "exclusion, ou exclusion à la place du penalty ? — coder « exclusion + penalty » (ou deux "
                            "lignes), ou le type exclusion seul")
    else:
        return False
    return True


def _binary_issue_variants(clean):
    typ, issue = clean['type'], clean['issue']
    if typ in ('passe', 'relance'):
        raw = _norm_name(clean.get('_issue_brute') or '').rstrip('!. ').replace(' ', '_')
        if issue != 'ratee' and raw in PASS_FAILED_WORDS:
            clean['issue'] = 'ratee'
        elif issue in PASS_OK_WORDS:
            clean['issue'] = 'reussie'
    elif (typ in ('interception', 'contre') and not clean.get('_erreur')
          and (issue in FAILED_ACTION_WORDS
               or _norm_name(clean.get('_issue_brute') or '').rstrip('!. ').replace(' ', '_') in FAILED_ACTION_WORDS)):
        # P1-740 : une ligne interception / contre = ballon récupéré / tir contré (comptée telle quelle) : « Ratée »,
        # « Manquée », « Tentée », « Échec » la comptaient comme réussie. Refusée avec la raison, jamais inversée.
        what = 'ballon récupéré' if typ == 'interception' else 'tir contré'
        clean['_erreur'] = (f"{typ} « {clean.get('_issue_brute') or issue} » : une ligne {typ} compte un {what} réussi "
                            "— tentative ratée non comptée : supprimer la ligne, ou issue vide si réussie")
    elif typ == 'exclusion' and issue in BRUTALITY_TYPES:
        # P1-742 : exclusion d'issue « Brutalité » / « Violent action » = brutalité (exclusion + penalty, comme le type
        # « Brutalité » ou une faute d'issue « Brutalité ») ; avant, comptée comme simple exclusion (penalty perdu).
        clean['type'], clean['issue'] = 'brutalite', ''
    elif (typ == 'exclusion' and issue in ('double', 'doubles', 'mutuelle', 'mutuelles', 'simultanee', 'simultanees',
                                           'simultaneous', 'reciproque', 'double_exclusion')
          and not clean.get('_erreur')):
        # P1-742 : exclusion « double » / « mutuelle » : une joueuse de chaque équipe, aucune supériorité ; avant, comptée
        # comme exclusion simple de l'équipe de la ligne (supériorité adverse inventée). Même refus que le type.
        clean['_erreur'] = UNCOUNTED_TYPES['double_exclusion']
    elif typ == 'exclusion' and not clean.get('_erreur') and _exclusion_issue_detail(clean):
        pass
    elif typ == 'penalty_concede' and not clean.get('_erreur') and _penalty_issue_detail(clean):
        pass
    elif typ == 'duel' and issue in DUEL_WON_WORDS:
        clean['issue'] = 'gagne'
    elif typ == 'possession':
        if issue in POSSESSION_LOST_WORDS:
            clean['issue'] = 'perte'
        elif issue in POSSESSION_ISSUE_VARIANTS:
            clean['issue'] = POSSESSION_ISSUE_VARIANTS[issue]
        elif issue in POSSESSION_AMBIGUOUS and not clean.get('_erreur'):
            clean['_erreur'] = (f"possession « {clean.get('_issue_brute') or issue} » : {POSSESSION_AMBIGUOUS[issue]} — "
                                "préciser l'issue (but, tir_rate, perte, exclusion_obtenue, penalty_obtenu, fin_30s, "
                                "fin_periode)")
        elif issue in ('rate', 'ratee', 'manque', 'loupe', 'echec') and not clean.get('_erreur'):
            clean['_erreur'] = (f"possession « {clean.get('_issue_brute') or issue} » : perte de balle ou tir raté ? — "
                                "préciser l'issue (perte, tir_rate)")


# P2-741 : action ET issue dans la case type (« Passe réussie », « Duel gagné », « Relance manquée », « Contre réussi ») :
# avant « type inconnu ». Même lecture que type + issue (contradiction avec la colonne issue listée, P2-54). « Passe
# ratée / manquée » reste une perte (P2-396 / P2-737).
for _k, _v in {
        **{k: ('passe', 'reussie', '') for k in ('passe_reussie', 'passes_reussies', 'passe_completee', 'bonne_passe',
                                                'bonnes_passes', 'completed_pass', 'completed_passes')},
        **{k: ('duel', 'gagne', '') for k in ('duel_gagne', 'duels_gagnes', 'duel_remporte', 'duels_remportes', 'duel_won',
                                             'duels_won')},
        **{k: ('duel', 'perdu', '') for k in ('duel_perdu', 'duels_perdus', 'duel_lost', 'duels_lost')},
        **{k: ('relance', 'reussie', '') for k in ('relance_reussie', 'relances_reussies')},
        **{k: ('relance', 'ratee', '') for k in ('relance_ratee', 'relances_ratees', 'relance_manquee',
                                                'relances_manquees', 'relance_perdue')},
        **{k: ('contre', '', '') for k in ('contre_reussi', 'contres_reussis', 'bloc_reussi', 'blocs_reussis')},
        **{k: ('interception', '', '') for k in ('interception_reussie', 'interceptions_reussies')}}.items():
    COMPOSITE_TYPES.setdefault(_k, _v)
# P1-740 : tentative ratée d'interception / de contre écrite comme TYPE : refusée avec la raison (jamais comptée réussie).
for _k in ('interception_ratee', 'interceptions_ratees', 'interception_manquee', 'interceptions_manquees',
           "tentative_d'interception", 'tentative_d_interception', 'tentative_interception', 'interception_tentee',
           'failed_steal', 'steal_attempt', 'contre_rate', 'contres_rates', 'contre_manque', 'bloc_rate', 'blocs_rates',
           'tentative_de_contre', 'failed_block', 'block_attempt'):
    UNCOUNTED_TYPES.setdefault(_k, "tentative (ratée ou issue non dite) d'interception / de contre : non comptée — "
                                   "une ligne interception ou contre compte une action RÉUSSIE ; supprimer la ligne, "
                                   "ou coder l'action réussie")


def _known_issue(key):
    return (key in ISSUE_SYNONYMS or key in SHOT_ISSUES or key in set(ISSUE_SYNONYMS.values()) or key in AMBIGUOUS_SHOT_ISSUES
            or _qualified_shot_issue(key) != key)


def _masculine_issue(key):
    """P2-733 : issue accordée au féminin (« balle arrêtée » déjà lue ; « Ratée », « Manquée », « Bloquée », « Parée »,
    « Marquée », « Sauvée », « Non cadrée »… : avant « issue de tir inconnue », sans la raison du refus ni le compte des
    tirs non marqués rejetés). Chaque mot en « -ee » est ramené au masculin, retenu SEULEMENT si la forme masculine est une
    issue connue (canonique, synonyme ou ambiguë) : rien n'est inventé, une issue ambiguë reste refusée avec sa raison."""
    if key in ISSUE_SYNONYMS or 'ee' not in key or key in set(ISSUE_SYNONYMS.values()):
        return key  # « ratee » est l'issue canonique d'une PASSE ratée : gardée (lue « rate » sur un tir, voir plus bas)
    tokens = key.split('_')
    male = '_'.join(t[:-1] if t.endswith('ee') and len(t) > 3 else t for t in tokens)
    return male if male != key and _known_issue(male) else key


def _video_seconds(value):
    """« 95 », « 1:35 » ou « 1:01:35 » -> secondes (texte) ; valeur illisible laissée telle quelle (rejet ensuite)."""
    iso = _iso_seconds((value or '').strip())
    if iso is not None:
        return f"{iso:.3f}".rstrip('0').rstrip('.')
    value = (value or '').strip().replace(',', '.')
    if ':' not in value:
        return value
    try:
        parts = [float(p) for p in value.split(':')]
    except ValueError:
        return value
    if len(parts) > 3 or any(p < 0 for p in parts) or any(p >= 60 for p in parts[1:]):
        return value
    total = 0.0
    for p in parts:
        total = total * 60 + p
    return f"{total:.3f}".rstrip('0').rstrip('.')


PART_COLUMNS = ('partie', 'partie_video', 'part', 'video_part')
# P2-191 : colonne optionnelle de TECHNIQUE de tir (« Shot type », « Type de tir »…) : gardée dans la note du tir (texte
# libre, aucune statistique n'en dépend) ; avant, la colonne était ignorée sans le dire.
# P2-751 : colonne « Sous-type » / « Subtype » / « Qualifier » / « Detail » (exports JSON et CSV : « type: Shot, subtype:
# Penalty », « type: Exclusion, subtype: Brutality ») : avant, colonne non lue — but de penalty compté en jeu placé,
# brutalité comptée comme simple exclusion (penalty perdu). Valeur lue comme situation, sinon comme issue / nature, sinon
# gardée dans la note ; une valeur qui contredit la colonne situation / issue rejette la ligne (jamais tranché).
SUBTYPE_HEADERS = frozenset({'subtype', 'sub_type', 'sous_type', 'soustype', 'event_subtype', 'action_subtype',
                             'subcategory', 'sub_category', 'sous_categorie', 'qualifier', 'detail', 'details',
                             'type_detail'})


def _apply_subtype(clean, value, column):
    if not value or clean.get('_erreur_colonnes'):
        return
    from analytics.json_events import _tag_groups
    situations = set(SITUATION_SYNONYMS.values())
    groups = _tag_groups(value)
    role = None
    if 'situation' in groups and _vocab(value, SITUATION_SYNONYMS) in situations:
        role = 'situation'
    elif 'issue' in groups:
        role = 'issue'
    if role is None:
        if _norm_name(value) not in _norm_name(clean['note']):
            clean['note'] = (value[:40] + (' — ' + clean['note'] if clean['note'] else ''))[:200]
        return
    vocab = SITUATION_SYNONYMS if role == 'situation' else ISSUE_SYNONYMS
    written = clean[role]
    if not written:
        clean[role] = value
    elif _vocab(written, vocab) != _vocab(value, vocab) and _norm_name(written) != _norm_name(value):
        clean['_erreur_colonnes'] = (f"colonnes « {role} » et « {column} » contradictoires (« {written[:20]} » / "
                                     f"« {value[:20]} ») — à corriger")


TECHNIQUE_COLUMNS = ('shot_type', 'shottype', 'type_de_tir', 'technique', 'technique_de_tir', 'shot_technique',
                     'tir_technique', 'technique_tir')


def _relative_to_named_part(label, name, rows, part_spans, conflicts):
    """P2-1394 : un journal par partie vidéo (« Q2.csv » importé avec « Q1.mp4 » + « Q2.mp4 »), SANS colonne « partie » :
    son video_s était lu comme instant de la vidéo assemblée — les actions de la partie 2 tombaient dans la partie 1 (lien
    vidéo, tableau lu et contrôles au mauvais endroit), sans un mot. Seulement quand le nom du fichier de stats est
    EXACTEMENT celui d'UNE partie vidéo (extension à part) et que ses instants ne tiennent QUE relatifs à cette partie
    (tous dans sa durée, au moins un avant son début) : la partie est alors posée sur ses lignes et c'est dit. S'ils tiennent
    des deux façons, rien n'est changé et c'est dit (colonne « partie » à ajouter) ; jamais deviné autrement."""
    spans = list(part_spans or [])
    if len(spans) < 2 or not rows:
        return
    stem = PurePath(str(name or '')).stem.strip().casefold()
    if not stem:
        return
    found = [i for i, span in enumerate(spans) if PurePath(str(span[0] or '')).stem.strip().casefold() == stem]
    if len(found) != 1 or any((row.get('_partie') or '').strip() for _, row in rows):
        return
    index = found[0] + 1
    part_name, offset, length = spans[found[0]]
    if not offset or not length:
        return  # première partie : relatif = absolu ; durée inconnue : rien n'est décidé
    values = []
    for _, row in rows:
        try:
            value = float(str(row.get('video_s') or '').strip().replace(',', '.'))
        except ValueError:
            continue
        if math.isfinite(value):
            values.append(value)
    if not values:
        return
    low, high = min(values), max(values)
    relative = low >= 0 and high <= length + VIDEO_END_TOLERANCE_S
    absolute = low >= offset - VIDEO_END_TOLERANCE_S and high <= offset + length + VIDEO_END_TOLERANCE_S
    if relative and not absolute:
        for _, row in rows:
            if (row.get('video_s') or '').strip():
                row['_partie'] = str(index)
        if conflicts is not None:
            conflicts.append(f"{label} : instants vidéo lus relatifs à la partie vidéo {index} « {str(part_name)[:60]} » "
                             f"(même nom, aucune colonne « partie », tous dans sa durée) — début de la partie "
                             f"({_fmt_video(offset)}) ajouté ; sinon ajouter une colonne « partie »")
    elif relative and absolute and conflicts is not None:
        conflicts.append(f"{label} : instants vidéo lisibles relatifs à la partie vidéo {index} « {str(part_name)[:60]} » "
                         f"(même nom) OU à la vidéo assemblée — gardés comme instants de la vidéo assemblée ; s'ils "
                         f"comptent depuis le début de ce fichier vidéo, ajouter une colonne « partie » = {index}")


def _note_file_times(file_times, name, rows):
    """P2-1395 : étendue des périodes et des instants vidéo d'un fichier (lignes sans colonne « partie » seulement)."""
    for _, row in rows:
        if (row.get('_partie') or '').strip() or row.get('_erreur'):
            continue
        try:
            period = int(str(row.get('periode') or '').strip())
            video = float(str(row.get('video_s') or '').strip().replace(',', '.'))
        except ValueError:
            continue
        if not math.isfinite(video):
            continue
        span = file_times.setdefault(name, [period, period, video, video])
        span[0], span[1] = min(span[0], period), max(span[1], period)
        span[2], span[3] = min(span[2], video), max(span[3], video)


def _part_relative_hint(file_times, conflicts, youtube_links=False):
    """P2-1395 : match en plusieurs parties vidéo, un journal par partie nommé autrement que sa vidéo (« journal_partie2.csv »),
    sans colonne « partie » : ses instants, comptés depuis le début de SA partie, étaient lus comme instants de la vidéo
    assemblée sans un mot. Signalé quand un fichier ne contient QUE des périodes postérieures à celles d'un autre mais
    des instants vidéo qui FINISSENT avant les siens (impossible dans une même vidéo) ; rien n'est changé ni deviné.
    P2-1396 : parties = liens YouTube (aucun nom de fichier vidéo) → le conseil dit « n° du lien YouTube dans la liste des
    parties » et ne propose plus de nommer le fichier comme sa partie (sans effet pour un lien)."""
    if conflicts is None or len(file_times) < 2:
        return
    said = set()
    for late, (p0, p1, v0, v1) in file_times.items():
        for early, (q0, q1, w0, w1) in file_times.items():
            if late == early or late in said or not (p0 > q1 and v1 < w1):
                continue
            said.add(late)
            conflicts.append(
                f"{late} : périodes postérieures à celles de {early} mais instants vidéo ({_fmt_video(v0)}–{_fmt_video(v1)}) "
                f"qui finissent avant les siens ({_fmt_video(w0)}–{_fmt_video(w1)}) — instants comptés depuis le début de leur partie "
                + (f"vidéo ? Gardés comme instants de la suite des liens YouTube (liens vidéo et lecture du tableau à "
                   f"vérifier) : ajouter une colonne « partie » (n° du lien YouTube dans la liste des parties, 1 = premier)"
                   if youtube_links else
                   f"vidéo ? Gardés comme instants de la vidéo assemblée (liens vidéo et lecture du tableau à vérifier) : "
                   f"ajouter une colonne « partie » (n° du fichier vidéo) ou nommer le fichier comme sa partie vidéo"))


def _apply_part_offset(row, part_offsets, part_count=None):
    """Colonne optionnelle « partie » (n° de la partie vidéo, 1 = première) : video_s y est relatif.

    Le décalage de la partie dans la vidéo assemblée du match (manifeste) est ajouté. Renvoie un message
    d'erreur si la partie est inconnue (la ligne est alors rejetée, aucun instant n'est deviné), sinon None.
    P1-317 : ``part_count`` = nombre de parties vidéo du match même non calées (liens YouTube dont les durées des
    parties précédentes ne sont pas encore relevées). Une partie qui EXISTE mais dont le début est inconnu n'invalide
    pas l'événement (daté par période / chrono) : seul son instant vidéo est retiré (``_video_non_calee``), jamais deviné.
    """
    raw = (row.pop('_partie', '') or '').strip()
    if not raw:
        return None
    if _PLACEHOLDER.fullmatch(raw) or _norm_name(raw) in NO_PLAYER_WORDS:
        # P1-457 : partie « non relevée » écrite (« - », « ? », « n/a ») : avant, la ligne entière était rejetée
        # (« partie illisible ») -> le BUT disparaissait du score. L'événement reste daté par période / chrono ; dans un
        # match en plusieurs parties, son instant vidéo (relatif à une partie inconnue) est retiré, jamais deviné.
        if (row.get('video_s') or '').strip() and max(len(part_offsets or []), part_count or 0) > 1:
            row['video_s'] = ''
            row['_video_partie_inconnue'] = 1
        return None
    try:
        index = int(float(raw.replace(',', '.')))
        if index != float(raw.replace(',', '.')) or index < 1:
            raise ValueError
    except (ValueError, OverflowError):  # P1-211 : « inf » / « 1e999 » -> OverflowError, avant erreur 500 de l'import
        return f"partie « {raw[:20]} » illisible (numéro 1, 2, 3…)"
    offsets = list(part_offsets or [])
    if len(offsets) < index <= (part_count or 0):
        row['_video_rel'] = (row.get('video_s') or '').strip()  # P2-1400 : gardé pour un recalage ultérieur
        row['video_s'] = ''
        row['_video_non_calee'] = index
        return None
    if index > max(len(offsets), 1):
        n_off = len(offsets) or 1
        return (f"partie {index} inconnue : le match a {n_off} {'partie vidéo calée' if n_off < 2 else 'parties vidéo calées'}"
                f"{'' if offsets else ' (aucune vidéo assemblée en plusieurs parties)'}"
                " — pour des liens YouTube, ouvrir chaque partie précédente dans la page de codage relève sa durée")
    offset = float(offsets[index - 1]) if offsets else 0.0
    video = (row.get('video_s') or '').strip()
    if video and offset:
        # P1-1391 : instant NÉGATIF dans sa partie (« -10 » en partie 2) : le décalage le rendait positif et l'action
        # tombait à la fin de la partie précédente (lien vidéo et tableau lus au mauvais endroit). Refusé, jamais deviné.
        if re.match(r'-\s*\d', video) and re.search(r'[1-9]', video):
            return (f"video_s négatif ({video[:20]}) dans la partie {index} — instant vidéo relatif au début de la "
                    "partie, à vérifier")
    if video and index < len(offsets):
        # P1-226 : instant relatif plus long que sa partie (durée = écart au décalage suivant) : il tomberait dans la
        # partie suivante (lien vers une autre action, tableau lu au mauvais endroit). Ligne rejetée, rien n'est deviné.
        length = float(offsets[index]) - offset
        try:
            relative = float(video)
        except ValueError:
            relative = None
        if relative is not None and length > 0 and relative > length + VIDEO_END_TOLERANCE_S:
            # P2-1398 : instant qui tombe dans CETTE partie lu comme instant de la vidéo assemblée (colonne « partie »
            # remplie mais instants absolus) : dit, la ligne reste refusée (rien n'est deviné).
            absolute = (f" ; lu comme instant de la vidéo assemblée, il tombe dans cette partie "
                        f"({_fmt_video(offset)}–{_fmt_video(offset + length)}) : si les instants comptent depuis le "
                        f"début de la vidéo assemblée, vider la colonne « partie »"
                        if offset - VIDEO_END_TOLERANCE_S <= relative <= offset + length + VIDEO_END_TOLERANCE_S else "")
            return (f"instant vidéo {_fmt_video(relative)} au-delà de la durée de la partie {index} "
                    f"({_fmt_video(length)}) — numéro de partie ou instant à vérifier{absolute}")
    if video and offset:
        try:
            row['video_s'] = f"{float(video) + offset:.3f}".rstrip('0').rstrip('.')
        except ValueError:
            pass  # valeur illisible : la validation la rejette ensuite
    return None


# En-têtes d'autres outils / langues -> colonnes du codage. Uniquement des équivalences sans ambiguïté :
# « time » / « temps » ne sont PAS repris (temps écoulé ou temps restant ? le chrono du codage est le temps
# restant au tableau) ; le fichier est alors refusé avec la liste des colonnes manquantes.
HEADER_SYNONYMS = {
    'period': 'periode', 'quarter': 'periode', 'quart_temps': 'periode', 'qt': 'periode',
    'clock': 'chrono', 'game_clock': 'chrono', 'time_remaining': 'chrono', 'temps_restant': 'chrono',
    'team': 'equipe', 'player': 'joueur', **{h: 'joueur' for h in ('#', 'no', 'num', 'numero', 'cap_number', 'cap_no',
                                                                   'cap_#', 'numero_de_bonnet', 'n_bonnet', 'n_de_bonnet')}, 'joueuse': 'joueur', 'cap': 'joueur', 'bonnet': 'joueur',
    'action': 'type', 'event': 'type', 'event_type': 'type', 'type_action': 'type',
    'result': 'issue', 'outcome': 'issue', 'resultat': 'issue',
    'game_situation': 'situation',
    'assist': 'joueur2', 'passeuse': 'joueur2', 'passeur': 'joueur2', 'passeuse_decisive': 'joueur2',
    'video_time': 'video_s', 'temps_video': 'video_s', 'video_seconds': 'video_s',
    'comment': 'note', 'commentaire': 'note', 'remarque': 'note',
    # Temps ÉCOULÉ dans la période (P2-52) : converti en chrono restant avec la durée de période du match.
    'elapsed': '_ecoule', 'time_elapsed': '_ecoule', 'elapsed_time': '_ecoule', 'temps_ecoule': '_ecoule',
    'ecoule': '_ecoule', 'chrono_ecoule': '_ecoule',
    # P2-96 : en-têtes d'exports courants. Avant, une colonne « Phase » (6v5, Even…) était ignorée SANS le dire : tous
    # les tirs comptaient en jeu placé ; « Q » et « # » faisaient rejeter le fichier entier.
    'phase': 'situation', 'phase_de_jeu': 'situation', 'situation_de_jeu': 'situation', 'game_phase': 'situation',
    'man_situation': 'situation', 'strength': 'situation', 'game_state': 'situation', 'numerical_situation': 'situation',
    'situation_numerique': 'situation',
    'q': 'periode', 'per': 'periode', 'prd': 'periode', 'qtr': 'periode', 'quart': 'periode',
    'goalie': 'gardienne', 'keeper': 'gardienne', 'goalkeeper': 'gardienne', 'gardien': 'gardienne',
    'gardienne_adverse': 'gardienne', 'opposing_goalie': 'gardienne',
    # P2-102 : avant, « N° » (bonnet), « Assisted by » (passeuse) étaient ignorés SANS le dire (joueuses / passes
    # décisives perdues) et « Remaining », « Event result » faisaient rejeter le fichier.
    'remaining': 'chrono', 'time_left': 'chrono', 'remaining_time': 'chrono', 'clock_remaining': 'chrono',
    'chrono_restant': 'chrono', 'temps_restant_tableau': 'chrono',
    'event_result': 'issue', 'action_result': 'issue', 'shot_result': 'issue', 'resultat_action': 'issue',
    'resultat_du_tir': 'issue', 'issue_action': 'issue',
    # P1-1162 : issue rangée dans l'objet de l'action (JSON « shot: {outcome: Goal} », « pass: {outcome: Complete} ») ou colonne
    # « Shot outcome » / « Pass outcome » : avant, colonne non lue et l'action REJETÉE « issue manquante » (but perdu du score).
    'shot_outcome': 'issue', 'pass_outcome': 'issue', 'pass_result': 'issue', 'event_outcome': 'issue',
    'action_outcome': 'issue', 'shot_outcome_name': 'issue', 'pass_outcome_name': 'issue',
    'assisted_by': 'joueur2', 'assist_by': 'joueur2', 'assists': 'joueur2', 'assist_cap': 'joueur2',
    'assist_#': 'joueur2', 'assist_no': 'joueur2', 'passe_decisive': 'joueur2', 'passe_dec': 'joueur2',
    'passeur_decisif': 'joueur2', 'passeuse_dec': 'joueur2',
    # P1-1120 : colonnes numérotées « Joueur 1 / Joueur 2 », « Player 1 / Player 2 » (et « Joueuse 2 », « Player2 ») : la 2e est la colonne
    # documentée « joueur2 » (passeuse d'un but, receveuse d'une passe, provoqueuse d'une exclusion ; ignorée sur les autres types).
    # Avant : « Joueur 1 » non lue = TOUTES les actions sans joueuse, « Joueur 2 » non lue = passes décisives / provocations perdues.
    **{h: 'joueur' for h in ('joueur_1', 'joueuse_1', 'player_1', 'joueur1', 'joueuse1', 'player1')},
    **{h: 'joueur2' for h in ('joueur_2', 'joueuse_2', 'player_2', 'joueuse2', 'player2')},
    'stat': 'type', 'statistic': 'type', 'action_type': 'type', 'type_d_action': 'type', 'evenement': 'type',
    'team_name': 'equipe', 'nom_equipe': 'equipe',
    # P2-241 : abréviations de feuilles (« Eq », « Éq. », « Res ») ; « Side » / « Play type » en dernier recours (``_CLUB_HEADERS``).
    'eq': 'equipe', 'eq.': 'equipe', 'equ': 'equipe', 'eqp': 'equipe', 'side': 'equipe', 'team_side': 'equipe',
    'play_type': 'type', 'play': 'type', 'res': 'issue', 'res.': 'issue', 'result.': 'issue',
    # P2-106 : « Club » = équipe seulement en DERNIER recours (traité après « Team » / « Équipe », voir ``_header_map``).
    'club': 'equipe', 'club_name': 'equipe', 'nom_club': 'equipe', 'nom_du_club': 'equipe',
    **{h: 'joueur' for h in ('n', 'n_', 'no.', 'n.', 'player_#', 'player_number', 'player_no', 'cap_n', 'numero_joueuse',
                             'numero_joueur', 'n_joueuse', 'n_joueur', 'shirt', 'shirt_number', 'player_cap')},
    # P1-230 : bonnet de la gardienne (JSON « goalkeeper: {cap: 1} » -> « goalkeeper cap ») ; prime sur le nom (P1-54).
    **{h: 'gardienne' for h in ('goalkeeper_cap', 'goalkeeper_number', 'goalie_cap', 'goalie_number', 'keeper_cap',
                                'keeper_number')},
    # P2-234 : nom de la gardienne (JSON « goalkeeper: {cap: 1, name: "Martin"} », colonne « Nom gardienne »).
    **{h: 'nom_gardienne' for h in ('goalkeeper_name', 'goalie_name', 'keeper_name', 'nom_gardien', 'nom_du_gardien',
                                    'nom_de_la_gardienne', 'gardienne_nom', 'gardien_nom', 'goalkeeper_full_name')},
}

# P2-449 : en-têtes anglais encore ignorés SANS le dire (« Jersey », « Comments », « Remarks », « Opp GK ») ou qui
# faisaient rejeter le fichier (« Period # », « Quarter # », « Clock (remaining) »). « Number » seul (bonnet ou numéro
# de ligne ?), « Event name » (nom de la compétition ?), « Location » (lieu ou zone ?), « Squad » restent non lus.
HEADER_SYNONYMS.update({
    **{h: 'joueur' for h in ('jersey', 'jersey_#', 'jersey_number', 'jersey_no', 'shirt_#', 'shirt_no')},
    **{h: 'periode' for h in ('period_#', 'quarter_#', 'period_no', 'quarter_no', 'period_number', 'quarter_number')},
    **{h: 'chrono' for h in ('clock_(remaining)', 'time_(remaining)', 'remaining_clock', 'game_clock_remaining')},
    **{h: 'note' for h in ('comments', 'remarks', 'remark', 'notes', 'commentaires', 'remarques')},
    **{h: 'gardienne' for h in ('opp_gk', 'opp_goalie', 'opp_goalkeeper', 'opponent_goalkeeper', 'opposing_goalkeeper',
                                'opponent_goalie')},
})

# P2-137 : exports espagnols / italiens (Nacsport, feuilles de clubs) — uniquement des équivalences sans ambiguïté.
# « Tiempo » / « Tempo » (restant, écoulé ou vidéo ?), « Penalti » / « Rigore » (tir ou faute ?), « Recuperación » /
# « Recupero » (interception ou rebond ?) restent refusés.
HEADER_SYNONYMS.update({
    'equipo': 'equipe', 'squadra': 'equipe', 'jugador': 'joueur', 'jugadora': 'joueur', 'giocatore': 'joueur',
    'giocatrice': 'joueur', 'cuarto': 'periode', 'periodo': 'periode',
    'resultado': 'issue', 'risultato': 'issue', 'esito': 'issue', 'accion': 'type', 'azione': 'type',
    'asistencia': 'joueur2', 'portero': 'gardienne', 'portera': 'gardienne', 'portiere': 'gardienne',
    'tiempo_restante': 'chrono', 'tempo_rimanente': 'chrono', 'tempo_restante': 'chrono',
    # P3-1271 : « Crono » / « Cronómetro » (feuilles et timelines espagnoles, italiennes, portugaises) = le chronomètre du tableau,
    # comme « Chrono » / « Chronomètre » en français (temps restant). « Tiempo » / « Tempo » seuls restent ambigus (non lus).
    'crono': 'chrono', 'cronometro': 'chrono', 'crono_partido': 'chrono', 'crono_partita': 'chrono',
    'situacion': 'situation', 'situazione': 'situation', 'comentario': 'note', 'commento': 'note',
})
TYPE_SYNONYMS.update({
    'tiro': 'tir', 'tiros': 'tir', 'tiri': 'tir', 'gol': 'but', 'goles': 'but', 'expulsion': 'exclusion',
    'expulsiones': 'exclusion', 'espulsione': 'exclusion', 'espulsioni': 'exclusion', 'perdida': 'perte',
    'perdidas': 'perte', 'palla_persa': 'perte', 'palle_perse': 'perte', 'robo': 'interception', 'robos': 'interception',
    'tiempo_muerto': 'temps_mort', 'tiempos_muertos': 'temps_mort', 'pase': 'passe', 'pases': 'passe',
    'passaggio': 'passe', 'passaggi': 'passe', 'posesion': 'possession', 'possesso': 'possession',
})
ISSUE_SYNONYMS.update({
    'gol': 'but', 'parada': 'arret', 'parado': 'arret', 'parato': 'arret', 'parata': 'arret', 'fuera': 'hors_cadre',
    'fuori': 'hors_cadre', 'poste': 'poteau', 'palo': 'poteau', 'bloqueado': 'contre', 'bloqueo': 'contre',
    'stoppato': 'contre', 'stoppata': 'contre',
    # P2-363 : « rete » / « reti » = but (vocabulaire italien du water-polo : « 2 reti ») ; « traversa » = barre (poteau).
    'rete': 'but', 'reti': 'but', 'traversa': 'poteau',
})
TYPE_SYNONYMS.update({'rete': 'but', 'reti': 'but'})  # P2-363
# P2-668 : feuilles espagnoles / italiennes : contre de la défenseuse (« Bloqueo », « Stoppata », comme « Block »), sprint
# gagné (« Sprint vinto / ganado », comme « Sprint won »), tir sur la barre / le poteau codé comme type (« Larguero »,
# « Traversa », « Palo », comme « Crossbar »), passe décisive (« Asistencia », « Assistenza », comme « Assist »), issue
# « bloccato » (= contré, comme « bloqueado ») et situation « controfuga » (= contre-attaque, comme « contropiede »).
TYPE_SYNONYMS.update({k: 'contre' for k in ('bloqueo', 'bloqueos', 'stoppata', 'stoppate')})
TYPE_SYNONYMS.update({k: 'sprint' for k in ('sprint_vinto', 'sprint_vinti', 'sprint_ganado', 'sprint_ganados')})
COMPOSITE_TYPES.update({k: ('tir', 'poteau', '') for k in ('larguero', 'traversa', 'palo', 'tiro_al_larguero',
                                                           'tiro_alla_traversa', 'tiro_al_poste')})
ASSIST_TYPES.update({'asistencia', 'asistencias', 'assistenza', 'assistenze'})
ISSUE_SYNONYMS.update({'bloccato': 'contre', 'bloccata': 'contre', 'larguero': 'poteau'})
SITUATION_SYNONYMS.update({'controfuga': 'contre_attaque'})
# P2-672 : perte / balle volée espagnoles et italiennes sans ambiguïté (« Perdita », « Balón perdido », « Palla rubata »
# = balle volée = interception). « Recupero » / « Recuperación » restent refusés (P2-137).
TYPE_SYNONYMS.update({
    'perdita': 'perte', 'perdite': 'perte', 'perdita_di_palla': 'perte', 'perdite_di_palla': 'perte',
    'balon_perdido': 'perte', 'balones_perdidos': 'perte', 'perdida_de_balon': 'perte', 'perdidas_de_balon': 'perte',
    'palla_rubata': 'interception', 'palle_rubate': 'interception', 'balon_robado': 'interception',
    'balones_robados': 'interception',
})
SITUATION_SYNONYMS.update({
    'superioridad': 'superiorite', 'inferioridad': 'inferiorite', 'contraataque': 'contre_attaque',
    'contra_ataque': 'contre_attaque', 'superiorita': 'superiorite', 'inferiorita': 'inferiorite',
    'superiorita_numerica': 'superiorite', 'inferiorita_numerica': 'inferiorite', 'contropiede': 'contre_attaque',
    'superioridad_numerica': 'superiorite', 'inferioridad_numerica': 'inferiorite',
})


# P2-327 : exports allemands, hongrois, croates/serbes, néerlandais (pays majeurs du water-polo) et compléments
# espagnols / italiens — mêmes règles que P2-137 : uniquement des équivalences sans ambiguïté, jamais à la place d'une
# entrée existante. « Strafwurf » / « Ötméteres » / « Peterac » / « Strafworp » (tir ou faute ?), « Ballgewinn » /
# « Labdaszerzés » (interception ou rebond ?), « Zeit » / « Idő » / « Vrijeme » / « Tijd » (restant, écoulé ou vidéo ?)
# restent refusés, avec la consigne habituelle.
_P2_327_HEADERS = {
    # allemand
    'mannschaft': 'equipe', 'spieler': 'joueur', 'spielerin': 'joueur', 'viertel': 'periode', 'aktion': 'type',
    'ereignis': 'type', 'ergebnis': 'issue', 'torhuter': 'gardienne', 'torhuterin': 'gardienne',
    'torwart': 'gardienne', 'torfrau': 'gardienne', 'restzeit': 'chrono', 'kommentar': 'note',
    # hongrois
    'csapat': 'equipe', 'jatekos': 'joueur', 'negyed': 'periode', 'esemeny': 'type', 'eredmeny': 'issue',
    'kapus': 'gardienne', 'hatralevo_ido': 'chrono', 'megjegyzes': 'note',
    # croate / serbe (latin)
    'ekipa': 'equipe', 'momcad': 'equipe', 'igrac': 'joueur', 'igracica': 'joueur', 'cetvrtina': 'periode',
    'akcija': 'type', 'ishod': 'issue', 'vratar': 'gardienne', 'vratarka': 'gardienne', 'golman': 'gardienne',
    'preostalo_vrijeme': 'chrono', 'preostalo_vreme': 'chrono',
    # néerlandais
    'ploeg': 'equipe', 'speler': 'joueur', 'speelster': 'joueur', 'kwart': 'periode', 'actie': 'type',
    'resultaat': 'issue', 'doelverdediger': 'gardienne', 'resterende_tijd': 'chrono', 'opmerking': 'note',
    # espagnol / italien : numéro de bonnet
    'gorro': 'joueur', 'dorsal': 'joueur', 'calottina': 'joueur', 'calotta': 'joueur',
}
_P2_327_TYPES = {
    'schuss': 'tir', 'wurf': 'tir', 'torwurf': 'tir', 'tor': 'but', 'hinausstellung': 'exclusion',
    'ballverlust': 'perte', 'auszeit': 'temps_mort', 'zuspiel': 'passe', 'abgefangen': 'interception',
    'loves': 'tir', 'kiallitas': 'exclusion', 'labdavesztes': 'perte', 'idokeres': 'temps_mort', 'passz': 'passe',
    'sut': 'tir', 'udarac': 'tir', 'iskljucenje': 'exclusion', 'izgubljena_lopta': 'perte', 'dodavanje': 'passe',
    'schot': 'tir', 'doelpunt': 'but', 'uitsluiting': 'exclusion', 'balverlies': 'perte',
    'onderschepping': 'interception', 'intercepcion': 'interception', 'intercetto': 'interception',
    'intercettamento': 'interception',
}
_P2_327_ISSUES = {
    'tor': 'but', 'gehalten': 'arret', 'parade': 'arret', 'daneben': 'hors_cadre', 'vorbei': 'hors_cadre',
    'pfosten': 'poteau', 'latte': 'poteau', 'geblockt': 'contre',
    'vedes': 'arret', 'vedett': 'arret', 'melle': 'hors_cadre', 'kapufa': 'poteau', 'blokk': 'contre',
    'blokkolt': 'contre',
    'obrana': 'arret', 'odbrana': 'arret', 'obranjen': 'arret', 'odbranjen': 'arret', 'stativa': 'poteau',
    'precka': 'poteau', 'blokiran': 'contre', 'blokirano': 'contre',
    'doelpunt': 'but', 'redding': 'arret', 'gered': 'arret', 'naast': 'hors_cadre', 'paal': 'poteau', 'lat': 'poteau',
    'geblokt': 'contre', 'geblokkeerd': 'contre',
}
for _src, _dst in ((_P2_327_HEADERS, HEADER_SYNONYMS), (_P2_327_TYPES, TYPE_SYNONYMS), (_P2_327_ISSUES, ISSUE_SYNONYMS)):
    for _k, _v in _src.items():
        _dst.setdefault(_k, _v)
# P2-368 bis : situations allemandes, hongroises, croates / serbes (supériorité, infériorité, contre-attaque) — termes
# usuels du water-polo, sans ambiguïté ; jamais à la place d'une entrée existante.
for _k, _v in {'uberzahl': 'superiorite', 'unterzahl': 'inferiorite', 'konter': 'contre_attaque',
               'konterangriff': 'contre_attaque', 'emberelony': 'superiorite', 'emberhatrany': 'inferiorite',
               'igrac_vise': 'superiorite', 'igrac_manje': 'inferiorite', 'kontranapad': 'contre_attaque'}.items():
    SITUATION_SYNONYMS.setdefault(_k, _v)
# P2-369 : « penalty » dans les autres langues (espagnol penalti / penal, italien rigore, allemand Strafwurf, hongrois
# ötös / ötméteres, croate peterac, néerlandais strafworp). Lu EXACTEMENT comme « penalty » : seul, sans issue, il reste refusé (tir, faute
# concédée ou obtenue ?) ; « Gol de penalti », « Rigore parato », « Strafwurf Tor » deviennent des tirs de penalty.
_P2_369_PENALTY = ('penalti', 'penal', 'rigore', 'strafwurf', 'otos', 'otmeteres', 'peterac', 'strafworp')
for _k in _P2_369_PENALTY:
    TYPE_SYNONYMS.setdefault(_k, 'penalty')
    SITUATION_SYNONYMS.setdefault(_k, 'penalty')
PENALTY_SHOT_TYPES.update({'tiro_de_penalti', 'tiro_penalti', 'tiro_di_rigore', 'tiro_rigore'})
# P2-452 : « Ausschluss » / « Herausstellung » (allemand courant, à côté de « Hinausstellung »), « Pogodak » / « Zgoditak »
# (but, croate / serbe / slovène), « Gol atılan » (but marqué, turc) ; « Fünfmeter(wurf) » lu exactement comme « penalty »
# (refusé seul : tir, faute concédée ou obtenue ?).
for _k, _v in {'ausschluss': 'exclusion', 'ausschlusse': 'exclusion', 'herausstellung': 'exclusion',
               'herausstellungen': 'exclusion', 'pogodak': 'but', 'pogoci': 'but', 'zgoditak': 'but', 'zgoditek': 'but',
               'gol_atilan': 'but', 'funfmeter': 'penalty', 'funfmeterwurf': 'penalty', '5_meter_wurf': 'penalty'}.items():
    TYPE_SYNONYMS.setdefault(_k, _v)
for _k in ('funfmeter', 'funfmeterwurf'):
    SITUATION_SYNONYMS.setdefault(_k, 'penalty')
# P2-673 : hongrois « büntető » / « büntetődobás » (penalty, mot le plus courant des feuilles hongroises) lu exactement
# comme « penalty » (seul : refusé, tir / faute ?) ; néerlandais « gestopt » / « gehouden » = arrêté ; poteau / barre
# seuls en TYPE (« Pfosten », « Latte », « Kapufa », « Paal ») = tir sur le poteau, comme « Barre » / « Palo » ;
# situation hongroise « kontra » / « kontratámadás » (= contre-attaque, comme « Konter »).
for _k in ('bunteto', 'buntetodobas', 'buntetok'):
    TYPE_SYNONYMS.setdefault(_k, 'penalty')
    SITUATION_SYNONYMS.setdefault(_k, 'penalty')
for _k in ('gestopt', 'gehouden'):
    ISSUE_SYNONYMS.setdefault(_k, 'arret')
for _k in ('pfosten', 'latte', 'kapufa', 'paal', 'lattentreffer', 'pfostentreffer'):  # « Lat » seul : latéral ?
    COMPOSITE_TYPES.setdefault(_k, ('tir', 'poteau', ''))
for _k in ('kontra', 'kontratamadas', 'kontratamadasbol'):
    SITUATION_SYNONYMS.setdefault(_k, 'contre_attaque')
# P2-674 : « Pogodak » / « Zgoditak » (but, croate / serbe / slovène, P2-452) lus en TYPE mais pas en ISSUE : « Peterac » +
# « Pogodak » refusé (« penalty issue pogodak ») alors que « Peterac » + « Gol » est lu. Portugais (Brésil) : « Roubo de
# bola » / « Bola roubada » (balle volée = interception, comme « Robo »), « Assistência » (passe décisive, comme
# « Asistencia »). « Defesa » (arrêt ou défense ?), « Finalização », « Promašaj » (raté : arrêté ou hors cadre ?) non lus.
for _k in ('pogodak', 'pogoci', 'zgoditak', 'zgoditek'):
    ISSUE_SYNONYMS.setdefault(_k, 'but')
for _k in ('roubo_de_bola', 'roubos_de_bola', 'bola_roubada', 'bolas_roubadas', 'roubo', 'roubos'):
    TYPE_SYNONYMS.setdefault(_k, 'interception')
ASSIST_TYPES.update({'assistencia', 'assistencias'})
# P2-675 : grec « Κλέψιμο » / « Κλεψίματα » (balle volée = interception, comme « Steal ») et « Τελική πάσα » / « Ασίστ »
# (passe décisive, comme « Assist ») refusés « type inconnu » alors que les autres mots grecs (P2-328) étaient lus.
for _k in ('klepsimo', 'klepsimata'):
    TYPE_SYNONYMS.setdefault(_k, 'interception')
ASSIST_TYPES.update({'teliki_pasa', 'telikes_pases', 'asist'})
ASSIST_TYPES.update({'ast', 'asts'})  # P2-780 : « Ast » (box score NCAA / USA WP)
SAVE_TYPES.update({'sv', 'svs'})  # P2-780 : « Sv » (save)
# P2-370 : penalty / exclusion « commis » ou « provoqué » écrits dans la langue de l'export (« Penalti cometido »,
# « Rigore procurato », « Expulsión provocada », « Strafwurf herausgeholt »). Seuls les participes sans ambiguïté :
# « recibido » (es) et « subito » (it) disent, selon les feuilles, la faute subie OU la sanction reçue -> jamais lus.
_P2_370_BASES = {'penalty_concede': ('penalti', 'penal', 'rigore', 'strafwurf', 'peterac', 'strafworp'),
                 'exclusion': ('expulsion', 'exclusion', 'espulsione', 'hinausstellung', 'iskljucenje', 'uitsluiting')}
_P2_370_COMMITTED = ('cometido', 'cometida', 'commesso', 'commessa', 'verursacht', 'skrivljen', 'skrivljeno',
                     'veroorzaakt')
_P2_370_DRAWN = ('provocado', 'provocada', 'procurato', 'procurata', 'guadagnato', 'guadagnata', 'herausgeholt',
                 'izboren', 'izborena', 'izboreno', 'gekregen')
for _dst, _bases in _P2_370_BASES.items():
    for _b in _bases:
        for _p in _P2_370_COMMITTED:
            TYPE_SYNONYMS.setdefault(f'{_b}_{_p}', _dst)
        for _p in _P2_370_DRAWN:
            EARNED_TYPES.setdefault(f'{_b}_{_p}', _dst)
# Colonne période « Penaltis » / « Rigori » : séance de tirs au but, comme « Penalties » (P2-117).
SHOOTOUT_PERIODS.update({'penaltis', 'rigori', 'tanda_de_penaltis', 'serie_di_rigori'})


# P2-328 : exports serbes (cyrillique), russes et grecs, lus après translittération (analytics/translit.py) : le serbe
# cyrillique retombe sur le vocabulaire latin de P2-327 (« Шут » = « Šut » = sut). Mêmes règles : équivalences sans
# ambiguïté, jamais à la place d'une entrée existante. Restent refusés : penalty (« пенальти », « πέναλτι » : tir ou
# faute ?), « время » / « χρόνος » (temps restant, écoulé ou vidéo ?), « отбит » (arrêt ou contre ?).
_P2_328_HEADERS = {
    # russe
    'komanda': 'equipe', 'igrok': 'joueur', 'cetvert': 'periode', 'dejstvie': 'type', 'sobytie': 'type',
    'rezultat': 'issue', 'vratar': 'gardienne', 'ostavseesja_vremja': 'chrono', 'kommentarij': 'note',
    # grec
    'omada': 'equipe', 'paiktis': 'joueur', 'paiktria': 'joueur', 'periodos': 'periode', 'energeia': 'type',
    'apotelesma': 'issue', 'termatofylakas': 'gardienne', 'sxolio': 'note', 'scholio': 'note',
    # P2-419 : temps RESTANT en grec (sans ambiguïté, contrairement à « Χρόνος » seul)
    'chronos_pou_apomenei': 'chrono', 'ypoloipos_chronos': 'chrono', 'enapomeinas_chronos': 'chrono',
    # serbe cyrillique (forme translittérée absente du latin de P2-327)
    'rezultat_akcije': 'issue',
}
_P2_328_TYPES = {
    'brosok': 'tir', 'udalenie': 'exclusion', 'poterja': 'perte', 'peredaca': 'passe', 'perehvat': 'interception',
    'tajm_aut': 'temps_mort', 'tajmaut': 'temps_mort',
    'sout': 'tir', 'apovoli': 'exclusion', 'apoleia': 'perte', 'pasa': 'passe', 'taim_aout': 'temps_mort',
}
_P2_328_ISSUES = {
    'sejv': 'arret', 'mimo': 'hors_cadre', 'stanga': 'poteau', 'perekladina': 'poteau', 'blok': 'contre',
    'gkol': 'but', 'apokrousi': 'arret', 'aout': 'hors_cadre', 'dokari': 'poteau', 'mplok': 'contre',
}
_P2_328_TYPES['gkol'] = 'but'
for _src, _dst in ((_P2_328_HEADERS, HEADER_SYNONYMS), (_P2_328_TYPES, TYPE_SYNONYMS), (_P2_328_ISSUES, ISSUE_SYNONYMS)):
    for _k, _v in _src.items():
        _dst.setdefault(_k, _v)


# P2-426 : exports PORTUGAIS (Brésil, Portugal — « Equipa / Jogador / Ação / Resultado », « Remate », « Golo »,
# « Defesa ») : fichier entier refusé avant (« colonnes obligatoires absentes : periode, equipe, type »). Mêmes règles
# que P2-327 : équivalences sans ambiguïté, jamais à la place d'une entrée existante. « Time » (équipe au Brésil, mais
# « temps » en anglais) n'est pas lu ; « sofrido » (faute subie ou sanction reçue ?) non plus, comme « recibido ».
_P2_426_HEADERS = {
    'equipa': 'equipe', 'jogador': 'joueur', 'jogadora': 'joueur', 'touca': 'joueur', 'numero_da_touca': 'joueur',
    'quarto': 'periode', 'acao': 'type', 'lance': 'type', 'evento': 'type', 'goleiro': 'gardienne',
    'goleira': 'gardienne', 'guarda_redes': 'gardienne', 'observacao': 'note', 'observacoes': 'note',
    'situacao': 'situation',
}
_P2_426_TYPES = {
    'remate': 'tir', 'chute': 'tir', 'arremesso': 'tir', 'golo': 'but', 'exclusao': 'exclusion',
    'perda_de_bola': 'perte', 'perda_de_posse': 'perte', 'intercecao': 'interception', 'intercepcao': 'interception',
    'interceptacao': 'interception', 'pedido_de_tempo': 'temps_mort', 'tempo_tecnico': 'temps_mort',
    'exclusao_cometida': 'exclusion',
}
_P2_426_ISSUES = {
    'golo': 'but', 'defesa': 'arret', 'defendido': 'arret', 'defendida': 'arret', 'fora': 'hors_cadre',
    'para_fora': 'hors_cadre', 'trave': 'poteau', 'travessao': 'poteau', 'bloqueio': 'contre', 'bloqueada': 'contre',
}
for _src, _dst in ((_P2_426_HEADERS, HEADER_SYNONYMS), (_P2_426_TYPES, TYPE_SYNONYMS), (_P2_426_ISSUES, ISSUE_SYNONYMS)):
    for _k, _v in _src.items():
        _dst.setdefault(_k, _v)
for _k, _v in {'superioridade': 'superiorite', 'superioridade_numerica': 'superiorite', 'inferioridade': 'inferiorite',
               'inferioridade_numerica': 'inferiorite', 'contra_ataque': 'contre_attaque',
               'igualdade_numerica': 'jeu_place', 'ataque_posicional': 'jeu_place'}.items():
    SITUATION_SYNONYMS.setdefault(_k, _v)
for _k in ('penalidade', 'penalidade_maxima'):
    TYPE_SYNONYMS.setdefault(_k, 'penalty')
    SITUATION_SYNONYMS.setdefault(_k, 'penalty')
EARNED_TYPES.setdefault('exclusao_provocada', 'exclusion')

# P2-427 : exports TCHÈQUES / SLOVAQUES (« Družstvo / Hráč / Čtvrtina / Akce / Výsledek », « Střela », « Vyloučení »,
# « Zákrok ») : fichier entier refusé avant. Mêmes règles : sans ambiguïté, jamais à la place d'une entrée existante.
# « Čas » (restant, écoulé ou vidéo ?) et « penalta » (tir ou faute ?) restent refusés.
for _src, _dst in (({'tym': 'equipe', 'druzstvo': 'equipe', 'hrac': 'joueur', 'hracka': 'joueur', 'ctvrtina': 'periode',
                     'akce': 'type', 'udalost': 'type', 'vysledek': 'issue', 'brankar': 'gardienne',
                     'brankarka': 'gardienne', 'poznamka': 'note', 'zbyvajici_cas': 'chrono', 'situace': 'situation',
                     'cislo_hrace': 'joueur', 'cislo': 'joueur', 'cepicka': 'joueur', 'broj': 'joueur',
                     'broj_kape': 'joueur', 'kapa': 'joueur', 'sapka': 'joueur', 'sapkaszam': 'joueur'}, HEADER_SYNONYMS),
                   ({'strela': 'tir', 'vylouceni': 'exclusion', 'vylucenie': 'exclusion', 'ztrata_mice': 'perte',
                     'strata_lopty': 'perte', 'prihravka': 'passe', 'oddechovy_cas': 'temps_mort',
                     'zachyceni': 'interception', 'branka': 'but'}, TYPE_SYNONYMS),
                   ({'branka': 'but', 'zakrok': 'arret', 'chycena': 'arret', 'chyceno': 'arret', 'vedle': 'hors_cadre',
                     'tyc': 'poteau', 'brevno': 'poteau', 'zablokovano': 'contre', 'zablokovana': 'contre'},
                    ISSUE_SYNONYMS),
                   ({'presilovka': 'superiorite', 'oslabeni': 'inferiorite', 'protiutok': 'contre_attaque'},
                    SITUATION_SYNONYMS)):
    for _k, _v in _src.items():
        _dst.setdefault(_k, _v)
# P2-429 : exports ROUMAINS (« Sfert / Echipă / Jucător / Acțiune / Rezultat », « Aruncare », « Apărat », « Pe lângă »,
# « Bară », « Eliminare », « Superioritate ») : fichier entier refusé avant. Mêmes règles ; « Timp » reste ambigu.
for _src, _dst in (({'echipa': 'equipe', 'jucator': 'joueur', 'jucatoare': 'joueur', 'casca': 'joueur',
                     'sfert': 'periode', 'actiune': 'type', 'portar': 'gardienne', 'timp_ramas': 'chrono',
                     'observatii': 'note', 'situatie': 'situation'}, HEADER_SYNONYMS),
                   ({'aruncare': 'tir', 'eliminare': 'exclusion', 'minge_pierduta': 'perte', 'interceptie': 'interception',
                     'minut_de_pauza': 'temps_mort'}, TYPE_SYNONYMS),
                   ({'aparat': 'arret', 'aparata': 'arret', 'parat': 'arret', 'pe_langa': 'hors_cadre', 'afara': 'hors_cadre',
                     'bara': 'poteau', 'blocat': 'contre', 'blocata': 'contre'}, ISSUE_SYNONYMS),
                   ({'superioritate': 'superiorite', 'inferioritate': 'inferiorite', 'contraatac': 'contre_attaque'},
                    SITUATION_SYNONYMS)):
    for _k, _v in _src.items():
        _dst.setdefault(_k, _v)

# P2-431 : exports POLONAIS (« Kwarta / Drużyna / Zawodniczka / Akcja / Wynik », « Rzut », « Bramka », « Obroniony »,
# « Słupek », « Wykluczenie », « Przewaga », « Osłabienie ») : fichier entier refusé avant (et « Słupek » plié en
# « supek » avant P2-430). Mêmes règles que P2-327 ; « Czas » (restant, écoulé ou vidéo ?) reste refusé avec la consigne ;
# « Obrona » (défense en général) n'est pas lu comme un arrêt.
for _src, _dst in (({'kwarta': 'periode', 'czesc': 'periode', 'druzyna': 'equipe', 'zespol': 'equipe',
                     'zawodnik': 'joueur', 'zawodniczka': 'joueur', 'czepek': 'joueur', 'numer_czepka': 'joueur',
                     'akcja': 'type', 'zdarzenie': 'type', 'wynik': 'issue', 'bramkarz': 'gardienne',
                     'bramkarka': 'gardienne', 'uwagi': 'note', 'pozostaly_czas': 'chrono', 'sytuacja': 'situation'},
                    HEADER_SYNONYMS),
                   ({'rzut': 'tir', 'strzal': 'tir', 'bramka': 'but', 'wykluczenie': 'exclusion', 'strata': 'perte',
                     'strata_pilki': 'perte', 'przechwyt': 'interception', 'przechwyt_pilki': 'interception',
                     'czas_dla_druzyny': 'temps_mort', 'podanie': 'passe', 'rzut_karny': 'penalty'}, TYPE_SYNONYMS),
                   ({'bramka': 'but', 'obroniony': 'arret', 'obroniona': 'arret', 'obronione': 'arret',
                     'niecelny': 'hors_cadre', 'niecelna': 'hors_cadre', 'obok': 'hors_cadre', 'aut': 'hors_cadre',
                     'slupek': 'poteau', 'poprzeczka': 'poteau', 'zablokowany': 'contre', 'zablokowana': 'contre'},
                    ISSUE_SYNONYMS),
                   ({'przewaga': 'superiorite', 'oslabienie': 'inferiorite', 'kontratak': 'contre_attaque',
                     'kontra': 'contre_attaque', 'rzut_karny': 'penalty'}, SITUATION_SYNONYMS)):
    for _k, _v in _src.items():
        _dst.setdefault(_k, _v)
# P2-432 : exports TURCS (« Periyot / Takım / Oyuncu / Bone / Aksiyon / Sonuç », « Şut », « Atış », « Kurtarış »,
# « Direk », « İhraç », « Top kaybı », « Sayısal üstünlük ») : fichier entier refusé avant (« Takım » plié « takm »
# avant P2-430). Mêmes règles ; « Süre » (restant, écoulé ou vidéo ?) reste refusé avec la consigne.
for _src, _dst in (({'periyot': 'periode', 'ceyrek': 'periode', 'takim': 'equipe', 'oyuncu': 'joueur',
                     'bone': 'joueur', 'bone_no': 'joueur', 'forma_no': 'joueur', 'aksiyon': 'type', 'olay': 'type',
                     'eylem': 'type', 'sonuc': 'issue', 'kaleci': 'gardienne', 'aciklama': 'note',
                     'kalan_sure': 'chrono', 'durum': 'situation'}, HEADER_SYNONYMS),
                   ({'atis': 'tir', 'ihrac': 'exclusion', 'top_kaybi': 'perte', 'top_calma': 'interception',
                     'mola': 'temps_mort', 'pas': 'passe'}, TYPE_SYNONYMS),
                   ({'kurtaris': 'arret', 'kurtarildi': 'arret', 'disari': 'hors_cadre', 'auta': 'hors_cadre',
                     'direk': 'poteau', 'direkten_dondu': 'poteau', 'bloklandi': 'contre'}, ISSUE_SYNONYMS),
                   ({'sayisal_ustunluk': 'superiorite', 'ustunluk': 'superiorite', 'sayisal_eksiklik': 'inferiorite',
                     'eksik_oyuncu': 'inferiorite', 'kontra_atak': 'contre_attaque', 'hizli_hucum': 'contre_attaque',
                     'esit_oyun': 'jeu_place'}, SITUATION_SYNONYMS)):
    for _k, _v in _src.items():
        _dst.setdefault(_k, _v)


# P2-757 : bonnet de la passeuse décisive (« assist: {number: 8} » -> colonne « assist number ») : avant, colonne non
# lue et la passe décisive perdue ; à côté d'une colonne « assist » (nom), le bonnet l'emporte (même règle que P1-54).
ASSIST_CAP_HEADERS = ('assist_number', 'assist_num', 'assist_no', 'assist_cap', 'assist_#', 'assist_shirt',
                      'assist_jersey', 'assist_cap_number', 'assisted_by_number', 'assisted_by_cap',
                      'assist_player_number', 'assist_player_cap', 'numero_passeuse', 'numero_passeur',
                      'bonnet_passeuse', 'bonnet_passeur', 'passeuse_numero', 'passeur_numero', 'passeuse_bonnet',
                      'passeur_bonnet')
HEADER_SYNONYMS.update({h: 'joueur2' for h in ASSIST_CAP_HEADERS})
_CAP_HEADERS = ('cap', 'bonnet', '#', 'no', 'num', 'numero', 'cap_number', 'cap_no', 'cap_#', 'numero_de_bonnet',
                'n_bonnet', 'n_de_bonnet', 'n', 'n_', 'no.', 'n.', 'player_#', 'player_number', 'player_no', 'cap_n',
                'numero_joueuse', 'numero_joueur', 'n_joueuse', 'n_joueur', 'shirt', 'shirt_number', 'player_cap', 'gorro', 'dorsal', 'calottina', 'calotta', 'touca', 'numero_da_touca',
                'broj', 'broj_kape', 'kapa', 'sapka', 'sapkaszam', 'cislo', 'cislo_hrace', 'cepicka', 'casca',
                'czepek', 'numer_czepka', 'bone', 'bone_no', 'forma_no',
                'goalkeeper_cap', 'goalkeeper_number', 'goalie_cap', 'goalie_number', 'keeper_cap', 'keeper_number',
                'jersey', 'jersey_#', 'jersey_number', 'jersey_no', 'shirt_#', 'shirt_no',  # P2-449
                *ASSIST_CAP_HEADERS)  # P2-757


# P2-241 : « Side » (équipe) et « Play type » (action) traités aussi en dernier : jamais à la place d'une vraie colonne
# « Team » / « Action » du même fichier (un « Side » gauche/droite reste alors « colonne non lue »).
_COLOUR_HEADERS = ('couleur', 'couleurs', 'couleur_bonnet', 'couleur_du_bonnet', 'couleur_de_bonnet', 'couleur_des_bonnets', 'bonnet_couleur', 'cap_color', 'cap_colour')
_CLUB_HEADERS = ('club', 'club_name', 'nom_club', 'nom_du_club', 'side', 'team_side', 'play_type') + _COLOUR_HEADERS  # P2-951 : « Blanc / Bleu »
HEADER_SYNONYMS.update({h: 'equipe' for h in _COLOUR_HEADERS})


_CAMEL = re.compile(r'(?<=[a-z0-9])(?=[A-Z])')


def _canon_header(field):
    """En-tête -> clé normalisée. P2-141 : « gameClock », « teamName », « eventType » (clés camelCase des exports
    JSON / API) sont lus comme « game_clock »… seulement quand la forme découpée est une colonne ou un synonyme connu."""
    key = _norm_name(field).replace(' ', '_')
    if key in HEADER_SYNONYMS or key in COLS:
        return key
    # P1-901 : ponctuation d'un en-tête français connu (« Type d'action », « Per. », « Chrono (restant) », « Bonnet n° ») : avant,
    # fichier entier refusé (« colonnes obligatoires absentes : type ») alors que « Type action » était lu.
    plain = re.sub(r'_+', '_', re.sub(r"[()\[\]'’.:?*]", '_', key)).strip('_')
    for variant in (plain, re.sub(r'^(?:n|no|numero)_(?:de_|du_|de_la_)?|_(?:n|no|numero)$', '', plain)):
        if variant and variant != key and (variant in HEADER_SYNONYMS or variant in COLS):
            return variant
    # P2-1408 : unité ou format écrit derrière un en-tête de TEMPS (« Temps restant (s) », « Chrono (mm:ss) », « Video (sec) »,
    # « Time (s) ») : avant, colonne non lue -> fichier entier refusé (« colonnes obligatoires absentes : chrono »). Seulement les
    # secondes et les formats m:ss / h:mm:ss (ceux que le lecteur du temps attend déjà) ; « (min) » reste non lu (minutes entières).
    unit = _TIME_UNIT_SUFFIX.sub('', plain)
    if unit and unit != plain and (HEADER_SYNONYMS.get(unit, unit) in ('chrono', '_ecoule', 'video_s')
                                   or unit in AMBIGUOUS_TIME_HEADERS):
        return unit
    hinted = _hinted_header(field)
    if hinted:
        return hinted
    split = _norm_name(_CAMEL.sub(' ', str(field))).replace(' ', '_')
    if split != key and (split in HEADER_SYNONYMS or split in COLS or split in NAME_HEADERS):
        return split
    # P1-1121 : bonnet d'un rôle de joueuse (« Shooter number », « Scorer # », « Player2 number » : JSON « shooter: {number: 5} »).
    # Avant : non lu, buts sans tireuse. Seulement si le reste désigne une joueuse : « Event number » n'est jamais le type.
    for stem in (plain, split):
        role = _ROLE_NUMBER.match(stem)
        target = role and HEADER_SYNONYMS.get(role.group(1), role.group(1))
        if role and role.group(1) in RECEIVER_HEADERS:
            return 'receiver_number'  # P1-1140 : bonnet de la RECEVEUSE, jamais celui de la passeuse décisive
        if target in _ROLE_CAP_KEY:
            return _ROLE_CAP_KEY[target]  # colonne de bonnet : prime sur une colonne de nom du même rôle (P1-54)
    return key


# P2-1410 : en-tête de gabarit suivi des valeurs attendues entre parenthèses (« Équipe (A/B) », « Période (1-4) »,
# « Résultat (but/arrêt/raté) », « Cap (1-13) ») : avant, colonne non lue -> fichier entier refusé. L'indication n'est retirée que si
# elle ressemble à une liste / un format (« / », « , », « - », chiffre, « … », « ou », « à », « nom », « n° ») et ne nomme aucune
# AUTRE colonne (« Joueuse (passeuse/receveuse) » reste non lue) ; jamais pour un temps (« Chrono (min) » : minutes, voir P2-1408).
# Parenthèses seulement : « player [2 objets] » est une liste JSON aplatie (P1-230), jamais une indication.
_HINT_RE = re.compile(r'^(?P<base>[^()\[\]]*?)\s*\((?P<hint>[^()\[\]]+)\)\s*$')
_HINT_LIST = re.compile(r'[/,\-–—\d…]|\.\.\.|(?:^|\s)(?:ou|or|a|à|to|et|and)(?:\s|$)')
_HINT_FORMAT_WORDS = {'nom', 'name', 'n', 'no', 'n°', 'numero', 'number', 'num', 'texte', 'text', 'q', 'libre', 'free'}


def _hinted_header(field):
    found = _HINT_RE.match(str(field or ''))
    if not found or not found.group('base').strip():
        return ''
    base = _canon_header(found.group('base'))
    target = HEADER_SYNONYMS.get(base, base if base in COLS else None)
    if not target or target in ('chrono', '_ecoule', 'video_s') or base in AMBIGUOUS_TIME_HEADERS:
        return ''
    hint = _norm_name(found.group('hint'))
    words = [w for w in re.split(r'[^\w°]+', hint) if w]
    if not words:
        return ''
    if not (_HINT_LIST.search(hint) or all(w in _HINT_FORMAT_WORDS for w in words)):
        return ''
    for w in words:
        other = HEADER_SYNONYMS.get(w, w if w in COLS else None)
        if other and other != target and w not in _HINT_FORMAT_WORDS:
            return ''
    return base


_TIME_UNIT_SUFFIX = re.compile(r'_(?:en_|in_)?(?:s|sec|secs|seconde|secondes|second|seconds|mm_ss|m_ss|mmss|min_sec|mn_s'
                               r'|hh_mm_ss|h_mm_ss)$')

_ROLE_NUMBER = re.compile(r'^(.+?)_(?:number|num|nr|no|cap|cap_number|cap_no|#|jersey|jersey_number|shirt|shirt_number|bonnet'
                          r'|numero|n)$')
_ROLE_CAP_KEY = {'joueur': 'player_number', 'joueur2': 'assist_number', 'gardienne': 'goalkeeper_number'}

# P1-901 : en-têtes français courants encore non lus (« Issue du tir » : tous les tirs rejetés ; « Actions », « Fait de jeu »,
# « 1/4 temps » : fichier entier refusé). « Temps de jeu », « Position », « Poste », « Supériorité » (oui / non ?) restent non lus.
for _dst, _words in {
        'periode': ('1/4_temps', '1/4_tps', '1/4', 'quart_tps', 'periode_de_jeu', 'periodes', 'quarts_temps'),
        'chrono': ('chronometre', 'horloge', 'tps_restant', 'temps_au_tableau', 'chrono_tableau', 'temps_tableau'),
        '_ecoule': ('tps_ecoule',),
        'equipe': ('equipes', 'camp', 'equipe_concernee', 'nom_de_l_equipe'),
        'joueur': ('maillot', 'auteur', 'auteure', 'autrice', 'joueuse_concernee', 'joueur_concerne', 'bonnets', 'joueuses'),
        'type': ('actions', 'evenements', 'type_d_evenement', 'type_evenement', 'type_de_l_action', 'fait_de_jeu', 'faits_de_jeu',
                 'nature', 'nature_de_l_action', 'libelle', 'libelle_action', 'action_de_jeu'),
        'issue': ('issue_du_tir', 'issue_tir', 'issue_de_l_action', 'resultat_tir', 'resultat_de_l_action', 'finalite', 'conclusion',
                  'resultats'),
        'situation': ('contexte', 'type_d_attaque', 'type_attaque', 'rapport_numerique', 'sup/inf', 'situation_du_tir',
                      'configuration'),
        'gardienne': ('gardien_adverse', 'gardienne_n', 'n_gardienne'),
        'video_s': ('minutage_video', 'temps_de_la_video', 'chrono_video'),
        'note': ('observation', 'observations', 'precision', 'precisions', 'details', 'detail')}.items():
    for _k in _words:
        HEADER_SYNONYMS.setdefault(_k, _dst)
_CAP_HEADERS += ('maillot', 'bonnets')
# Mots vagues : dernier recours, jamais comparés à une vraie colonne « Type » / « Résultat » déjà présente.
WEAK_HEADERS = ('nature', 'nature_de_l_action', 'libelle', 'libelle_action', 'conclusion', 'finalite', 'resultats', 'contexte',
                'configuration', 'type_d_attaque', 'type_attaque', 'camp', 'auteur', 'auteure', 'autrice', 'actions',
                'evenements', 'fait_de_jeu', 'faits_de_jeu', 'action_de_jeu', 'type_d_evenement', 'type_evenement',
                # P2-1409 : « Play » (exports play-by-play) = type SEULEMENT sans autre colonne de type (souvent un n° d'action
                # à côté de « Event ») ; avant, fichier entier refusé (« colonnes obligatoires absentes : type »).
                'play')
# P2-228 : colonne « receveuse » d'un export (passe : joueur = passeuse, joueur2 = receveuse). Avant : listée « non lue »,
# réseau de passes et passes reçues perdus. Lue seulement sur les lignes « passe » (une receveuse n'a pas de sens sur un
# tir, où joueur2 = passeuse décisive) ; ailleurs, la valeur n'est jamais recopiée.
RECEIVER_HEADERS = {'receveuse', 'receveur', 'receptrice', 'recepteur', 'receiver', 'pass_receiver', 'pass_recipient',
                    'recipient', 'receveuse_passe', 'receveur_passe'}
# P1-1140 : autres noms de la colonne receveuse (« Pass to », « Passe à », « Destinataire », « Receiving player »,
# « Receiver name », « Receptor », « Ricevitore ») : avant, colonne non lue et réseau de passes perdu. Bonnet de la
# receveuse (« Receiver # », « Receiver number ») : avant, rangé avec « assist number » (P1-1121) et lu comme PASSEUSE
# DÉCISIVE sur les tirs. Lus, comme « Receiver », seulement sur les lignes « passe ». « To » / « Target » seuls : trop vagues.
RECEIVER_HEADERS |= {'pass_to', 'passed_to', 'pass_to_player', 'passe_a', 'passe_vers', 'passe_pour', 'destinataire',
                     'destinataire_passe', 'destinataire_de_la_passe', 'receiving_player', 'recipient_player', 'receiver_name',
                     'pass_receiver_name', 'receptor', 'receptora', 'ricevitore', 'ricevente', 'receiver_number'}
HEADER_SYNONYMS.update({h: 'joueur2' for h in RECEIVER_HEADERS})
# P1-1150 : colonnes « 2e joueuse » neutres (sens selon le type : receveuse d'une passe, passeuse décisive d'un tir).
NEUTRAL_SECOND_PLAYER_HEADERS = {'joueur2', 'joueur_2', 'joueuse_2', 'player_2', 'joueuse2', 'player2'}
# P1-1160 : « Passer », « Pass from », « Passing player » (anglais de « Passeur ») : avant, colonnes non lues (sens jugé
# ambigu tant qu'une colonne passeuse sur une ligne « passe » devenait la receveuse). Depuis P1-1150, lues comme
# « Passeur » : passeuse décisive sur un tir ; sur une passe, la passeuse (même joueuse ou joueuse vide) ou ligne
# rejetée « qui a passé à qui ? » si elle diffère de la joueuse — jamais tranché.
PASSER_EN_HEADERS = {'passer', 'passer_number', 'passer_no', 'passer_name', 'passer_player', 'pass_from', 'passed_from',
                     'pass_from_player', 'passing_player', 'passing_player_number', 'passing_player_name'}
HEADER_SYNONYMS.update({h: 'joueur2' for h in PASSER_EN_HEADERS})


def _passer_on_pass(clean, mains):
    """P1-1150 : valeur d'une colonne PASSEUSE sur une ligne « passe ». Même joueuse que la colonne joueuse : rien à
    ajouter (pas de receveuse) ; joueuse vide : c'est la passeuse ; autre joueuse : qui a passé à qui ? ligne rejetée avec
    la raison, jamais tranché (« Joueuse 5 » + « Passeur 4 » peut être « 4 passe à 5 » comme « 5 passe à 4 »)."""
    value, clean['joueur2'] = clean['joueur2'], ''
    if _PLACEHOLDER.fullmatch(value) or _norm_name(value) in NO_PLAYER_WORDS or _assist_flag(value) is not None:
        return
    if not clean['joueur']:
        clean['joueur'] = value
        return

    def ident(text):
        cap, name = split_cap_name(text)
        label = _cap_label(cap or text)
        return (label if label.isdecimal() else '', person_key(name) if name else ('' if label.isdecimal() else person_key(text)))
    (cap_a, name_a), (cap_b, name_b) = ident(value), ident(clean['joueur'])
    same = cap_a == cap_b if cap_a and cap_b else (name_a == name_b if name_a and name_b else False)
    if not same:
        clean['_erreur_colonnes'] = (f"passe : colonne « {mains['joueur2'].strip()[:20]} » (« {value[:20]} ») différente de la "
                                     f"joueuse (« {clean['joueur'][:20]} ») — qui a passé à qui ? Nommer « Receveuse » la "
                                     f"colonne de la receveuse de la passe — à corriger")
def _penalty_taker(clean, value, column):
    """P2-1171 : tireuse écrite dans une colonne « Penalty taker » sur un tir de penalty. Joueuse vide : c'est la tireuse ;
    même joueuse : rien à faire ; autre joueuse : ligne rejetée (qui a tiré ?), jamais tranché."""
    if not clean['joueur']:
        clean['joueur'] = value
        return

    def ident(text):
        cap, name = split_cap_name(text)
        label = _cap_label(cap or text)
        return (label if label.isdecimal() else '', person_key(name) if name else ('' if label.isdecimal() else person_key(text)))
    (cap_a, name_a), (cap_b, name_b) = ident(value), ident(clean['joueur'])
    same = cap_a == cap_b if cap_a and cap_b else (name_a == name_b if name_a and name_b else False)
    if not same:
        clean['_erreur_colonnes'] = (f"tir de penalty : colonne « {str(column).strip()[:24]} » (« {value[:20]} ») différente de la "
                                     f"joueuse (« {clean['joueur'][:20]} ») — qui a tiré le penalty ? — à corriger")


# P1-964 : joueuse ADVERSE qui a provoqué l'exclusion, le penalty ou la faute de la ligne (« Provoquée par », « Drawn by ») : avant, « colonne non lue ».
DRAWN_BY_HEADERS = {'provoquee_par', 'provoque_par', 'provoque_e_par', 'obtenue_par', 'obtenu_par', 'subie_par', 'subi_par', 'exclusion_provoquee_par',
                    'exclusion_obtenue_par', 'faute_provoquee_par', 'penalty_provoque_par', 'drawn_by', 'earned_by', 'won_by', 'exclusion_drawn_by',
                    'foul_drawn_by', 'kickout_drawn_by', 'ejection_drawn_by'}
# P1-1161 : joueuse VICTIME de la faute (« Fouled », « Fouled player », « Victime », « Faute sur ») = celle qui l'a provoquée ;
# bonnet d'un objet JSON « drawn_by: {number: 3} » (colonne « drawn_by number »). Avant : colonnes non lues.
DRAWN_BY_HEADERS |= {'fouled', 'fouled_player', 'player_fouled', 'victim', 'victime', 'joueuse_victime', 'joueur_victime',
                     'faute_sur'}
DRAWN_BY_HEADERS |= {f'{h}_{suffix}' for h in tuple(DRAWN_BY_HEADERS) for suffix in ('number', 'no', 'cap', 'num', 'numero', '#')}
# P2-1171 : tireuse du PENALTY (« Penalty taker », « Taker », « Tireuse penalty », JSON « penalty: {taker: 5} ») : avant, colonne
# non lue (but de penalty sans tireuse). Lue SEULEMENT sur une ligne devenue tir de penalty ; ailleurs (penalty concédé /
# obtenu : la tireuse est de l'autre équipe) listée non lue. Différente de la joueuse de la ligne = ligne rejetée.
TAKER_HEADERS = {'penalty_taker', 'taker', 'penalty_shooter', 'penalty_player', 'pen_taker', 'tireuse_penalty', 'tireur_penalty',
                 'tireuse_du_penalty', 'tireur_du_penalty', 'tireuse_de_penalty', 'tireur_de_penalty', 'penalty_tireuse',
                 'penalty_tireur', 'penalty_taken_by', 'taken_by_penalty', 'penalty_shot_taker', 'five_meter_taker'}
TAKER_HEADERS |= {f'{h}_{suffix}' for h in tuple(TAKER_HEADERS) for suffix in ('number', 'no', 'cap', 'num', 'numero', '#')}
# P2-237 : nom de la passeuse décisive (« Assist name ») : seule colonne passeuse -> elle l'identifie (« 4 Durand »).
ASSIST_NAME_HEADERS = ('assist_name', 'assisted_by_name', 'nom_passeuse', 'nom_passeur', 'passeuse_nom', 'passeur_nom',
                       'assist_player', 'assist_player_name')
HEADER_SYNONYMS.update({h: 'joueur2' for h in ASSIST_NAME_HEADERS})
# P2-231 : zone de tir écrite (« Centre », « Aile gauche », « 2 m », « Zone 4 ») : avant, « colonne non lue ». Gardée
# telle quelle (jamais convertie en position x/y : le découpage varie d'un outil à l'autre).
HEADER_SYNONYMS.update({h: 'zone' for h in ('zone_tir', 'zone_de_tir', 'zone_du_tir', 'shot_zone', 'shot_area',
                                            'shot_location', 'zone_shot', 'zona', 'zona_tiro', 'zona_de_tiro')})


# P2-87 : en-têtes de temps qui ne disent pas s'il s'agit du temps restant, écoulé ou de la vidéo (jamais devinés).
# « Minute » / « Heure » n'en font pas partie : une colonne « Minute » contient le plus souvent des minutes entières
# (« 5 » = 5 min, lu 5 s comme chrono) et « Heure » l'heure du jour ; elles restent refusées (renommer la colonne).
AMBIGUOUS_TIME_HEADERS = frozenset({'time', 'temps', 'tps', 'tiempo', 'tempo', 'zeit', 'ido', 'vrijeme', 'vreme', 'tijd',
                                    'vremja', 'chronos', 'xronos', 'cas', 'timp', 'czas', 'sure',
                                    # P2-1407 : « Temps match » / « Match time » (temps depuis le début du match ? restant ?
                                    # vidéo ?) : colonne non lue -> journal compté comme feuille de totaux sans chronologie.
                                    'temps_match', 'temps_de_match', 'temps_du_match', 'match_time', 'game_time',
                                    'tps_match', 'chrono_match'})  # P2-427 / P2-429 / P2-431 / P2-432
_TIME_KINDS = {'chrono': 'chrono', 'restant': 'chrono', 'temps_restant': 'chrono', 'remaining': 'chrono',
               'temps_ecoule': '_ecoule', 'ecoule': '_ecoule', '_ecoule': '_ecoule', 'elapsed': '_ecoule',
               'video_s': 'video_s', 'video': 'video_s'}


def normalize_time_column(value):
    """P2-357 : sens DÉCLARÉ par l'utilisateur d'une colonne « Temps » / « Time » ambiguë : 'chrono' (temps restant au
    tableau), '_ecoule' (temps écoulé dans la période) ou 'video_s' (temps de la vidéo) ; None si non précisé. Toute autre
    valeur est refusée (ValueError) plutôt que devinée."""
    clean = _norm_name(value).replace(' ', '_')
    if not clean:
        return None
    if clean not in _TIME_KINDS:
        raise ValueError("Colonne « Temps » des fichiers : choisir temps restant au tableau, temps écoulé dans la "
                         "période ou temps de la vidéo.")
    return _TIME_KINDS[clean]


def _declared_time(out, time_kind):
    """P2-357 : une SEULE colonne de temps ambiguë et aucune colonne de temps explicite -> elle prend le sens déclaré.
    Plusieurs colonnes ambiguës, ou une colonne explicite déjà présente : rien n'est changé (jamais deviné)."""
    if not time_kind:
        return out
    present = set(out.values())
    if present & {'chrono', '_ecoule'} or time_kind in present:
        return out
    ambiguous = [raw for raw, key in out.items() if key in AMBIGUOUS_TIME_HEADERS]
    if len(ambiguous) != 1:
        return out
    return {raw: (time_kind if raw == ambiguous[0] else key) for raw, key in out.items()}


# P2-97 bis : minutes et secondes en deux colonnes (« Min » + « Sec »), réunies en m:ss seulement quand le sens du temps
# est DÉCLARÉ à l'import (P2-357) ; sans déclaration, toujours refusé (restant ou écoulé : jamais deviné).
MINUTE_HEADERS = frozenset({'min', 'mins', 'minute', 'minutes', 'mn', 'minuto', 'minutos', 'minuti', 'minuut'})
SECOND_HEADERS = frozenset({'sec', 'secs', 'second', 'seconds', 'seconde', 'secondes', 's', 'segundo', 'segundos',
                            'secondi', 'seconden'})
MERGED_TIME_COLUMN = '__min_sec__'


def _whole(value):
    """« 5 », « 5.0 » (case Excel) -> 5 ; None si vide ou non entier positif."""
    text = str(value or '').strip().replace(',', '.')
    try:
        number = float(text)
    except ValueError:
        return None
    return int(number) if number >= 0 and number.is_integer() else None


def _min_sec_columns(header, time_kind):
    """(colonne minutes, colonne secondes) à réunir, ou None : sens déclaré, aucune colonne de temps déjà lue, et
    exactement UNE colonne de chaque."""
    if not time_kind:
        return None
    present = set(header.values())
    if present & {'chrono', '_ecoule', time_kind}:
        return None
    mins = [raw for raw, key in header.items() if key in MINUTE_HEADERS]
    secs = [raw for raw, key in header.items() if key in SECOND_HEADERS]
    return (mins[0], secs[0]) if len(mins) == 1 and len(secs) == 1 else None


def _merge_min_sec(records, min_raw, sec_raw):
    """Lignes avec la colonne réunie m:ss (ou None si une valeur n'est pas un nombre entier de minutes / de secondes
    0–59 : le fichier reste alors refusé, rien n'est arrondi ni deviné)."""
    merged = []
    for rec in records:
        m_raw, s_raw = (rec.get(min_raw) or '').strip(), (rec.get(sec_raw) or '').strip()
        if not m_raw and not s_raw:
            merged.append({**rec, MERGED_TIME_COLUMN: ''})
            continue
        m, s = _whole(m_raw), _whole(s_raw)
        if m is None or s is None or s >= 60:
            return None
        merged.append({**rec, MERGED_TIME_COLUMN: f'{m}:{s:02d}'})
    return merged


def _header_map(fieldnames, time_kind=None):
    """En-tête brut -> clé normalisée (accents/casse/espaces ignorés, synonymes traduits si la colonne
    du codage n'est pas déjà présente dans le fichier). ``time_kind`` : voir ``_declared_time`` (P2-357)."""
    canon = {f: _canon_header(f) for f in fieldnames if f}
    present = set(canon.values())
    out = {}
    # P1-54 : « Player » (souvent le nom) ET « Cap » (bonnet) : le bonnet l'emporte, quel que soit l'ordre des colonnes,
    # pour que la joueuse soit la même qu'au codage et que dans la feuille de totaux (sinon « Martin » ≠ « 5 »).
    # P2-106 : « Club » ne devient l'équipe que si aucune autre colonne d'équipe n'existe (traité en dernier).
    # P1-763 : colonne RECEVEUSE placée avant la colonne passeuse (« Receveuse, Passeuse ») : avant, la receveuse prenait
    # joueur2 et la passeuse était listée non lue (passes décisives PERDUES selon l'ordre des colonnes). La receveuse
    # passe après : elle complète les lignes « passe » (P2-228), comme dans l'ordre inverse.
    order = sorted(canon.items(), key=lambda kv: (kv[1] not in _CAP_HEADERS, kv[1] in _CLUB_HEADERS or kv[1] in WEAK_HEADERS,
                                                  kv[1] in RECEIVER_HEADERS, kv[1] != 'receiver_number'))
    for raw, key in order:
        target = HEADER_SYNONYMS.get(key)
        if target and target not in present:
            present.add(target)
            key = target
        elif target == 'gardienne' and 'nom_gardienne' not in present and key not in _CAP_HEADERS:
            present.add('nom_gardienne')  # P2-234 : « Goalkeeper » à côté de « Goalkeeper cap » = nom de la gardienne
            key = 'nom_gardienne'
        elif key in NAME_HEADERS and key not in COLS and 'nom' not in present and key not in _CAP_HEADERS:
            present.add('nom')  # P2-230 : « Player » / « Name » à côté du bonnet = nom de la joueuse
            key = 'nom'
        out[raw] = key
    if 'joueur' not in present and 'nom' in present:
        # seule une colonne de noms : elle identifie la joueuse (comme « Player » seul, P1-54)
        out = {raw: ('joueur' if key == 'nom' else key) for raw, key in out.items()}
    if 'gardienne' not in present and 'nom_gardienne' in present:
        # P2-234 : seul le nom de la gardienne est donné : il l'identifie (même règle que pour la joueuse)
        out = {raw: ('gardienne' if key == 'nom_gardienne' else key) for raw, key in out.items()}
    return _declared_time(out, time_kind)


NAME_HEADERS = {'nom', 'name', 'player', 'joueuse', 'joueur', 'player_name', 'nom_joueuse', 'nom_joueur',
                'nom_de_la_joueuse', 'nom_du_joueur', 'joueuse_nom', 'athlete', 'athlete_name', 'full_name',
                'nom_complet', 'nom_prenom', 'prenom_nom', 'surname', 'player_full_name'}

# P2-236 : « Shooter » / « Tireuse » / « Scorer » (exports de tirs) : avant, « colonne non lue » et la tireuse perdue.
# Seule, la colonne identifie la joueuse ; à côté d'une colonne bonnet, c'est son nom (même règle que « Player », P1-54).
SHOOTER_HEADERS = ('shooter', 'shot_by', 'tireuse', 'tireur', 'scorer', 'goal_scorer', 'buteuse', 'buteur',
                   'shooter_name', 'nom_tireuse', 'nom_tireur',
                   # P2-1132 : « Scored by », « Goalscorer », « Scorer name » : avant, colonne non lue (buts sans
                   # buteuse). « Taken by » / « Goal by » laissés non lus (« Pass from » : lu depuis P1-1160) (tireuse ou lanceuse d'un coup franc ?
                   # passeuse ou joueuse d'une action de passe ? « Goal by: Lyon » = équipe ?).
                   'scored_by', 'goalscorer', 'goal_scorer_name', 'scorer_name', 'goalscorer_name')
HEADER_SYNONYMS.update({h: 'joueur' for h in SHOOTER_HEADERS})
# P2-1132 : « Saved by » (gardienne qui arrête) et « Assister » (passeuse) : avant, colonnes non lues.
HEADER_SYNONYMS.update({'saved_by': 'gardienne', 'save_by': 'gardienne', 'assister': 'joueur2'})
# P1-1163 : gardienne rangée dans un objet « save » d'un tir (JSON « save: {goalkeeper: 1} » -> colonne « save goalkeeper ») ou
# colonne « Save goalkeeper » : avant, non lue (arrêt sans gardienne).
HEADER_SYNONYMS.update({h: 'gardienne' for h in ('save_goalkeeper', 'save_goalie', 'save_keeper', 'saving_goalkeeper',
                                                 'save_goalkeeper_number', 'save_goalie_number', 'save_goalkeeper_name')})
NAME_HEADERS.update(SHOOTER_HEADERS)
# P2-428 : colonne du NOM dans les autres langues lues (« Nombre », « Nome », « Név », « Ime », « Naam », « Jméno »,
# « Имя », « Όνομα ») et « Jugador » / « Giocatore » / « Spieler »… À CÔTÉ d'une colonne bonnet : avant, « colonne non
# lue » et le nom perdu (rapport limité à « #7 ») ; seule, la colonne identifie la joueuse (même règle que « Player »).
NAME_HEADERS.update({
    'nombre', 'nombre_jugador', 'nombre_jugadora', 'nombre_y_apellido', 'nombre_completo', 'apellido', 'nome',
    'nome_giocatore', 'nome_giocatrice', 'nome_atleta', 'nome_e_cognome', 'cognome', 'nome_jogador', 'nome_jogadora',
    'nome_completo', 'spielername', 'spielerinname', 'nachname', 'nev', 'jatekos_neve', 'ime', 'ime_i_prezime',
    'prezime', 'ime_igraca', 'ime_igracice', 'naam', 'naam_speler', 'achternaam', 'jmeno', 'jmeno_hrace', 'prijmeni',
    'imja', 'familija', 'fio', 'onoma', 'onomateponymo', 'eponymo', 'nume', 'nume_jucator', 'prenume',
    'jugador', 'jugadora', 'giocatore', 'giocatrice', 'spieler', 'spielerin', 'jatekos', 'igrac', 'igracica', 'speler',
    'speelster', 'igrok', 'paiktis', 'paiktria', 'jogador', 'jogadora', 'hrac', 'hracka', 'jucator', 'jucatoare',
    # P2-431 / P2-432 : polonais, turc
    'imie', 'imie_i_nazwisko', 'nazwisko', 'zawodnik', 'zawodniczka', 'isim', 'ad_soyad', 'adi_soyadi',
    'oyuncu_adi', 'soyad', 'oyuncu'})
# P2-468 : en-têtes de nom composés encore « colonne non lue » (joueuse perdue, but sans buteuse) : « Nom et prénom »,
# « Prénom et nom », « Nombre y apellidos » (pluriel), « Name of player », « Joueuse (nom) », « Player (name) »…
NAME_HEADERS.update({
    'nom_et_prenom', 'prenom_et_nom', 'nom_prenoms', 'nombre_y_apellidos', 'nombre_apellidos', 'apellidos',
    'name_of_player', 'player_s_name', "player's_name", 'players_name', 'joueuse_(nom)', 'joueur_(nom)', 'player_(name)',
    'name_(player)', 'nom_(joueuse)', 'nom_(joueur)', 'first_and_last_name', 'last_name_first_name'})


# P2-472 : colonnes « Nom » + « Prénom » séparées (« Last name » + « First name », « Nachname » + « Vorname »,
# « Apellido » + « Nombre »…) : avant, seul le nom de famille était lu (« Prénom » listée non lue) — deux sœurs de
# la même équipe confondues en une joueuse. Réunies en « Prénom Nom » (rapprochement insensible à l'ordre, P2-471).
FIRST_NAME_HEADERS = {'prenom', 'prenoms', 'first_name', 'firstname', 'given_name', 'givenname', 'forename', 'vorname',
                      'voornaam', 'prenume', 'imie', 'nombre', 'nome', 'ime', 'jmeno', 'imja', 'isim'}
LAST_NAME_HEADERS = {'nom', 'name', 'last_name', 'lastname', 'surname', 'family_name', 'familyname', 'nachname',
                     'achternaam', 'nume', 'nazwisko', 'apellido', 'apellidos', 'cognome', 'prezime', 'prijmeni',
                     'familija', 'soyad', 'nom_de_famille'}


JOINED_NAME_COLUMN = 'Nom complet'


def first_last_name_columns(canon_by_raw):
    """(colonne prénom, colonne nom de famille) quand le fichier en a EXACTEMENT une de chaque ; None sinon (rien de
    deviné). ``canon_by_raw`` : en-tête brut -> en-tête normalisé."""
    firsts = [raw for raw, key in canon_by_raw.items() if key in FIRST_NAME_HEADERS]
    lasts = [raw for raw, key in canon_by_raw.items() if key in LAST_NAME_HEADERS]
    return (firsts[0], lasts[0]) if len(firsts) == 1 and len(lasts) == 1 else None


def join_first_last(first, last):
    """« Marie » + « Dupont » -> « Marie Dupont » ; prénom vide ou déjà écrit dans le nom -> nom inchangé ; nom vide ->
    prénom seul."""
    first, last = str(first or '').strip(), str(last or '').strip()
    if not first or not last:
        return last or first
    if set(person_key(first).split()) <= set(person_key(last).split()):
        return last
    return f'{first} {last}'


# P2-476 : « Prénom gardienne » + « Nom gardienne » séparés (même idée que P2-472 pour la tireuse) : avant, seul le nom
# de famille de la gardienne était lu (« Prénom gardienne » listée non lue) — deux gardiennes sœurs confondues.
_KEEPER_WORDS = ('gardienne', 'gardien', 'goalkeeper', 'goalie', 'keeper', 'gk', 'torwart', 'torhueterin', 'torhuterin',
                 'portera', 'portero', 'portiere', 'golman', 'vratarka')
KEEPER_FIRST_NAME_HEADERS = frozenset(
    form for first in FIRST_NAME_HEADERS for kw in _KEEPER_WORDS
    for form in (f'{first}_{kw}', f'{kw}_{first}', f'{first}_de_la_{kw}', f'{first}_du_{kw}', f'{first}_de_{kw}',
                 f'{first}_of_{kw}', f'{kw}s_{first}', f'{kw}_s_{first}', f'{kw}_({first})', f'{first}_({kw})'))


def keeper_first_name_column(fieldnames, header):
    """(colonne prénom de la gardienne, colonne nom de la gardienne) quand le fichier en a EXACTEMENT une de chaque ;
    None sinon (rien de deviné). ``header`` : en-tête brut -> colonne lue (``_header_map``)."""
    firsts = [f for f in fieldnames if f and _canon_header(f) in KEEPER_FIRST_NAME_HEADERS]
    lasts = [raw for raw, key in header.items() if key == 'nom_gardienne']
    return (firsts[0], lasts[0]) if len(firsts) == 1 and len(lasts) == 1 else None


REQUIRED_COLUMNS = ('periode', 'chrono', 'equipe', 'type')
# P2-490 : premier en-tête d'un tableau de totaux par équipe (une ligne par indicateur) ; en-têtes de totaux par période.
TEAM_TOTALS_FIRST_HEADERS = frozenset({'indicateur', 'indicateurs', 'statistique', 'statistiques',
                                       'statistic', 'statistics', 'indicator', 'indicators', 'metric', 'metrique'})
TOTAL_STAT_HEADERS = frozenset({'buts', 'tirs', 'encaisses', 'pct_tir', 'goals', 'shots', 'sup_buts', 'arrets'})
MAX_PREAMBLE_LINES = 10


def _header_line(text, time_kind=None):
    """Index de la ligne d'en-tête quand un export commence par des lignes de titre (« Feuille de match »,
    date, lieu…) : première des 10 premières lignes qui contient les colonnes obligatoires ; 0 sinon
    (l'erreur « colonnes obligatoires absentes » reste alors celle de la 1re ligne) (P2-49)."""
    lines = text.splitlines(keepends=True)
    partial = 0  # P0-905 : titre au-dessus d'un journal dont la période / l'équipe est donnée par le nom du fichier (« QT1.csv »)
    for i, line in enumerate(lines[:MAX_PREAMBLE_LINES]):
        try:
            cells = next(csv.reader([line], delimiter=sniff_delimiter(line)), [])
        except csv.Error:
            continue
        line_map = _header_map([c for c in cells if c], time_kind)
        found = set(line_map.values())
        if _min_sec_columns(line_map, time_kind):  # P2-97 bis : Min + Sec déclarés = colonne de temps
            found.add(time_kind)
        if '_ecoule' in found:  # temps écoulé seul : le chrono en est déduit (voir ``_file_rows``)
            found.add('chrono')
        if set(REQUIRED_COLUMNS) <= found:
            return i
        if not partial and i and 'type' in found and ('chrono' in found or set(line_map) and {
                _canon_header(c) for c in cells if c} & AMBIGUOUS_TIME_HEADERS):
            partial = i
    first = lines[0] if lines else ''
    try:
        cells = [c for c in next(csv.reader([first], delimiter=sniff_delimiter(first)), []) if c.strip()]
    except csv.Error:
        return 0
    return partial if len(cells) < 3 else 0  # 1re ligne à trois colonnes ou plus : un en-tête, pas un titre


# P2-401 : marques de COPIE ajoutées par le système, le navigateur ou le drive à un nom de fichier (« Q2 (1).csv » —
# fichier téléchargé deux fois —, « Copie de Q2 », « Copy of Nice », « Q2 - copie ») : avant, « Q2 (1).csv » ne donnait
# plus de période (lignes sans période refusées) ni « Nice (1).csv » d'équipe. Retirées avant de lire le nom.
_COPY_SUFFIX = re.compile(r'\s*\(\s*\d{1,3}\s*\)$')
_COPY_PREFIX = re.compile(r'^(copie de|copy of)\s+', re.I)


def _file_stem(label):
    """Nom d'un fichier / d'une feuille sans dossier de classeur, extension ni marque de copie."""
    name = str(label or '').rsplit(' › ', 1)[-1]
    # .xlsm / .ods (acceptés depuis P2-335) manquaient : « Q2.ods » à une seule feuille ne donnait pas de période.
    name = re.sub(r'\.(csv|tsv|txt|xlsx|xlsm|xls|ods|xml|json)$', '', name.strip(), flags=re.I).strip()
    name = _COPY_PREFIX.sub('', _COPY_SUFFIX.sub('', name)).strip()
    return name


def period_from_name(label):
    """Numéro de période porté par un nom de fichier / de feuille sans ambiguïté (« Q2.csv »,
    « match.xlsx › 3rd », « Période 1 ») ; None sinon (« 2.csv », « Feuil1 », « match_q2 ») (P2-51)."""
    name = _file_stem(label)
    number = _period_number_label(name)
    if number:
        return number
    # P2-396 : nom en segments séparés par un tiret ENTOURÉ d'espaces (« match - 3e periode.csv », « Nice - Lyon - Q2 ») :
    # lu seulement si UN SEUL segment est une période sans ambiguïté et n'est pas un nombre nu (« U17 - 2 » : refusé).
    segments = [seg.strip() for seg in re.split(r'\s+[-–—]\s+', name) if seg.strip()]
    if len(segments) < 2:
        return None
    found = {n for n in (_period_number_label(seg) for seg in segments if not seg.isdecimal()) if n}
    found_segments = [seg for seg in segments if not seg.isdecimal() and _period_number_label(seg)]
    return found.pop() if len(found_segments) == 1 else None


# P1-900 : « 1ère mi-temps.csv » contient les périodes 1 ET 2 : avant, l'explication conseillait de le renommer « 1ère.csv » (tout en
# période 1).
_HALF_TIME_NAME = re.compile(r'\b(?:mi ?temps|half|halftime|mt ?[12])\b')


_NAME_DATE = re.compile(r'(?<!\d)(?:\d{1,4}[-_./ ]\d{1,2}[-_./ ]\d{2,4}|\d{1,2}[-_./ ]\d{1,2})(?!\d)')
_NAME_FILLERS = frozenset({'stats', 'stat', 'statistique', 'statistiques', 'match', 'feuille', 'joueuses', 'joueurs', 'journal', 'actions',
                           'codage', 'totaux', 'equipe', 'de', 'du', 'des', 'la', 'le', 'les', 'd', 'l', 'vs', 'contre'})


def team_and_period_in_name(label, aliases):
    """P1-919 : (équipe, période) d'un nom fait UNIQUEMENT d'un nom d'équipe du match, d'une période, d'une date et de mots neutres
    (« Granville Q1.csv », « Q2_Cherbourg.csv », « Stats Granville 20-12-2026.csv ») ; les deux équipes nommées : période seule. Tout
    autre mot, un numéro nu (« Granville 2 » : réserve ou 2e quart ?) ou une période sans nom d'équipe (« match_q2 », P2-51) : (None, None)."""
    stem = _norm_name(_file_stem(label))
    if not aliases or _HALF_TIME_NAME.search(stem):
        return None, None
    tokens = [t for t in re.split(r'[\s_\-–—.,;+&/()\']+', _NAME_DATE.sub(' ', stem)) if t]
    periods, rest, i = [], [], 0
    while i < len(tokens):
        pair = ' '.join(tokens[i:i + 2])
        size = 2 if i + 1 < len(tokens) and _period_number_label(pair) else 1 if _period_number_label(tokens[i]) else 0
        if size:
            periods.append(_period_number_label(pair if size == 2 else tokens[i]))
        else:
            rest.append(tokens[i])
        i += size or 1
    if len(periods) > 1:
        return None, None
    words = [w for w in rest if w not in _NAME_FILLERS]
    period = periods[0] if periods else None

    def team(part):
        name = ' '.join(part)
        found = (aliases or {}).get(name) if name not in ('', 'a', 'b') else None  # nom exact, jamais un nom court (P2-53)
        if not found and len(part) == 1 and _upper_in(part[0], _file_stem(label)):
            found = team_acronym(part[0].upper(), aliases)  # P2-1315 : « LUC Q1.csv », « Stats GWP.csv »
        return found
    if team(words) in ('A', 'B'):
        return team(words), period
    if words and padded_team_name(' '.join(words), aliases) in ('A', 'B'):  # P2-1295 : « LILLE_UC.csv », « Granville WP Q1.csv »
        return padded_team_name(' '.join(words), aliases), period
    if period and words:  # P2-1223 : « Nous Q1 », « Eux Q4 », « A Q1 », « Équipe B 2e période » : mêmes mots que « nous.csv » / « A.csv »
        said = {' '.join(words), ' '.join(rest)}
        if said & ({'a', 'equipe a'} | OUR_WORDS):
            return 'A', period
        if said & ({'b', 'equipe b'} | THEIR_WORDS):
            return 'B', period
    if any({team(words[:k]), team(words[k:])} == {'A', 'B'} for k in range(1, len(words))):
        return None, period
    return None, None


def period_hint_in_name(label):
    """P2-805 : période CONTENUE dans un nom de fichier / de feuille sans y être lue (« Joueuses P1 », « match_q2 ») :
    numéro de la seule période trouvée (même découpage que `_period_name_hint`), None si aucune ou plusieurs. Sert
    seulement à EXPLIQUER qu'un nom n'est pas lu, jamais à fixer une période (P2-51)."""
    stem = _file_stem(label.split(' › ')[-1])
    if _HALF_TIME_NAME.search(_norm_name(stem)):
        return None
    tokens = [t for t in re.split(r'[\s_\-–—.,;+&/]+', stem) if t and not t.isdecimal()]
    found = {_period_number_label(t) for t in tokens if _period_number_label(t)}
    return found.pop() if len(found) == 1 else None


def _period_name_hint(label, generic=True):
    """P2-492 : colonne période absente et nom de fichier / de feuille qui CONTIENT une période non lue faute d'être sans
    ambiguïté (« Q1 Granville.csv », « match_q2.csv », « P3_stats.csv », « Q1-Q2.csv ») : avant, seulement « colonnes
    obligatoires absentes : periode », sans dire que le nom n'est pas lu ni comment le renommer. La période n'est
    jamais déduite ici (P2-51) : le refus est seulement expliqué. Sinon : rappel des deux façons de la donner."""
    stem = _file_stem(label.split(' › ')[-1])
    if _HALF_TIME_NAME.search(_norm_name(stem)):
        return (" (une mi-temps contient deux périodes : ajouter une colonne periode, ou un fichier par période nommé Q1.csv, "
                "Q2.csv…)")
    tokens = [t for t in re.split(r'[\s_\-–—.,;+&/]+', stem) if t and not t.isdecimal()]
    found = sorted({t for t in tokens if _period_number_label(t)}, key=tokens.index)
    what = 'la feuille' if ' › ' in label else 'le fichier'
    if len(found) > 1:
        shown = ', '.join(f'« {t[:12]} »' for t in found[:3])
        return (f" (le nom contient plusieurs périodes ({shown}) : ajouter une colonne periode, ou un fichier par période "
                f"nommé Q1.csv, Q2.csv…)")
    if found:
        t = found[0][:12]
        ext = '' if ' › ' in label else '.csv'
        return (f" (le nom contient « {t} » mais n'est lu comme période que s'il l'est entièrement ou dans un seul segment "
                f"séparé par « - » entouré d'espaces : renommer {what} « {t}{ext} » ou « match - {t}{ext} », ou ajouter "
                f"une colonne periode)")
    return " (ajouter une colonne periode, ou importer un fichier par période nommé Q1.csv, Q2.csv…)" if generic else ''


def _period_number_label(name):
    number = _period_label(name)
    if number == name or not number.isdecimal() or int(number) < 1:
        return None
    return number


def team_from_name(label, aliases=None):
    """'A'/'B' quand le nom du fichier / de la feuille est EXACTEMENT celui d'une des deux équipes (« Granville.csv »,
    « match.xlsx › Nice », ou « A », « B ») ; None sinon (P2-53)."""
    name = _file_stem(label)
    if name.upper() in ('A', 'B'):
        return name.upper()
    key = _norm_name(name)
    # P1-900 : « nous.csv » + « adversaire.csv », « équipe A.csv » (un fichier par équipe).
    return (aliases or {}).get(key) or ('A' if key in OUR_WORDS or key == 'equipe a' else
                                        'B' if key in THEIR_WORDS or key == 'equipe b' else None) or padded_team_name(
        re.sub(r'[_\-–—]+', ' ', key), aliases) or team_acronym(name, aliases)  # P2-1295 : « LILLE_UC.csv » ; P2-1315 : « LUC.csv »


def _venue_name_hint(label, aliases=None):
    """P2-2461 : feuille ou fichier nommé « Domicile » / « Visiteurs » (« Home », « Away », « Blancs », « Bleus »…) sans colonne
    équipe, importé sans le réglage « Notre équipe » : le refus disait seulement « choisir l'équipe de ces fichiers, ou le nommer
    comme l'équipe », alors que ce nom suffit dès que l'utilisateur dit où jouait / quel bonnet portait son équipe. Jamais deviné."""
    stem = _file_stem(label)
    key = _norm_name(stem)
    if not key or len(key) < 2 or (aliases or {}).get(key):
        return ''
    if key in HOME_WORDS or key in AWAY_WORDS:
        what = "si votre équipe jouait à domicile ou à l'extérieur"
    elif key in WHITE_WORDS or key in DARK_WORDS:
        what = "la couleur de bonnet de votre équipe"
    else:
        return ''
    kind = 'feuille nommée' if ' › ' in str(label) else 'fichier nommé'
    return (f" — {kind} « {stem} » : indiquer {what} (champ « Notre équipe ») pour lire l'équipe dans ce nom — "
            "jamais deviné")


class FileTeams(dict):
    """P2-1220 : équipes DÉCLARÉES fichier par fichier ({nom du fichier: 'A'/'B'}) pour les fichiers sans colonne equipe
    (« feuille1.csv » = notre équipe, « feuille2.csv » = l'adversaire), plus l'équipe commune éventuelle (``default``,
    réglage « Fichiers sans colonne équipe »). Avant, un seul choix valait pour tous les fichiers : deux feuilles d'équipes
    différentes ne pouvaient pas être importées ensemble. Toujours vrai (jamais construit vide)."""

    def __init__(self, mapping, default=None):
        super().__init__(mapping)
        self.default = default

    def __bool__(self):
        return True


def team_for(file_team, label):
    """Équipe déclarée ('A'/'B') pour le fichier ``label`` (« feuille1.csv », « classeur.xlsx › Feuil1 »,
    « match.zip › feuille1.csv ») ; ``file_team`` = 'A' / 'B' / None (choix commun) ou ``FileTeams``."""
    if not isinstance(file_team, FileTeams):
        return file_team
    parts = [x.strip() for x in str(label or '').split('›')]
    for key in (str(label or '').strip(), *parts):
        if key in file_team:
            return file_team[key]
    return file_team.default


def parse_declared_teams(values):
    """P2-1220 : déclarations « nom_du_fichier=A|B » (une par fichier, envoyées par le formulaire) -> {nom: 'A'/'B'}.
    Vide = non déclaré. Autre valeur, ou fichier déclaré deux fois avec deux équipes : ValueError."""
    out = {}
    for item in values if isinstance(values, (list, tuple)) else []:
        item = str(item or '').strip()
        if not item or '=' not in item:
            continue
        name, _, t = item.rpartition('=')
        name, t = name.strip(), t.strip().upper()
        if not name or not t:
            continue
        if t not in ('A', 'B'):
            raise ValueError(f"Équipe déclarée « {t[:10]} » pour {name[:80]} : notre équipe (A) ou l'adversaire (B) attendus.")
        if name in out and out[name] != t:
            raise ValueError(f"{name[:80]} : deux équipes déclarées pour le même fichier.")
        out[name] = t
    return out


def declared_file_teams(common, per_file):
    """Choix commun ('A'/'B'/None, déjà normalisé) + déclarations par fichier -> valeur ``file_team`` de l'import."""
    return FileTeams(per_file, common) if per_file else common


def normalize_file_team(value):
    """'A' / 'B' (équipe déclarée pour les fichiers sans colonne equipe, P2-326), None si non précisée ;
    toute autre valeur est refusée (ValueError) plutôt que devinée. ``FileTeams`` (P2-1220) : rendue telle quelle."""
    if isinstance(value, FileTeams):
        return value
    clean = str(value or '').strip().upper()
    if not clean:
        return None
    if clean not in ('A', 'B'):
        raise ValueError("Équipe des fichiers sans colonne equipe : choisir notre équipe (A) ou l'adversaire (B).")
    return clean


# P2-376 : colonne d'instant VIDÉO des exports (« Timecode », « Video TC », « Temps de la vidéo ») : avant, listée
# « non lue » et aucun lien vers l'instant de la vidéo / du lien YouTube. Synonymes sans ambiguïté.
HEADER_SYNONYMS.update({h: 'video_s' for h in (
    'timecode', 'time_code', 'video_timecode', 'video_tc', 'tc_video', 'temps_de_la_video', 'instant_video',
    'video_timestamp', 'timestamp_video', 'video_position', 'position_video', 'horodatage_video', 'temps_dans_la_video')})
# « Video » / « Vidéo » seule peut contenir un instant (0:45, 1:05:10), un numéro de partie (1, 2) ou un nom de fichier :
# lue comme instant vidéo seulement si TOUTES ses valeurs sont au format h:mm:ss / m:ss.
LOOSE_VIDEO_HEADERS = ('video', 'videos')


def _video_time_column(header, records):
    if 'video_s' in header.values():
        return header
    for raw, key in header.items():
        if key not in LOOSE_VIDEO_HEADERS:
            continue
        values = [(rec.get(raw) or '').strip() for rec in records]
        values = [v for v in values if v]
        if values and all(':' in v and _video_seconds(v) != v.replace(',', '.') for v in values):
            return {**header, raw: 'video_s'}
    return header


# P3-405 : cases « vides » écrites avec un tiret, un point… (jamais lues comme une valeur illisible).
_PLACEHOLDER = re.compile(r'[-–—_./\\|*?…\s]*')
# P1-453 : mots d'une case joueuse / passeuse / gardienne « sans valeur » (aucune joueuse, inconnue).
# P2-779 : mots de RÔLE écrits à la place du bonnet de la gardienne (pas une identité de joueuse).
_KEEPER_ROLE_WORDS = frozenset({'gk', 'g', 'goalie', 'goalkeeper', 'keeper', 'gardien', 'gardienne', 'gardien de but',
                                'gardienne de but', 'gb', 'portero', 'portiere', 'torwart', 'torhuterin', 'kapus'})
NO_PLAYER_WORDS = {'none', 'n/a', 'n.a', 'n.a.', 'nil', 'null', 'unknown', 'inconnu', 'inconnue', 'aucun', 'aucune',
                   'nobody', 'personne', 'no assist', 'sans passe', 'pas de passe', 'non renseigne', 'non renseignee'}
# P1-916 : l'équipe ou le banc à la place d'une joueuse (« Équipe » pour un temps mort) : avant, une joueuse « Équipe » au tableau.
TEAM_AS_PLAYER_WORDS = {'equipe', 'team', 'collectif', 'banc', 'bench', 'coach', 'entraineur', 'entraineuse', 'staff', 'equipo', 'squadra',
                        'mannschaft', 'panchina', 'banquillo'}
_TOTAL_ROW = re.compile(r'^(total|totaux|totals?|sous[- ]total|grand total|sum|somme|cumul)\b', re.I)


def _repeated_headers(records, fieldnames, first_line):
    """P2-404 : en-tête RÉPÉTÉ au milieu d'un fichier (exports collés bout à bout : Q1 puis Q2… dans un seul CSV).

    Avant : la ligne d'en-tête répétée était rejetée « periode illisible « periode » » et, sur une colonne drapeau
    (« PowerPlay » 1 / 0), sa valeur « PowerPlay » empêchait de lire la colonne (situations perdues sans le dire) ; un
    bloc dont les colonnes sont dans un AUTRE ordre était lu avec les valeurs dans les mauvaises colonnes.
    Renvoie (lignes, refus) : la ligne d'en-tête répétée devient une ligne vide (numéros de ligne inchangés) ; un bloc
    dont l'en-tête a les mêmes colonnes dans un autre ordre est remis dans l'ordre du premier en-tête ; un bloc dont
    les colonnes diffèrent est refusé ligne par ligne avec la raison (``refus`` : index -> motif), jamais réaligné au
    hasard. ``first_line`` : numéro (1-based) dans le fichier de chaque ligne de ``records``, pour citer l'en-tête répété.
    """
    names = [f for f in (fieldnames or []) if f]
    canon = [_canon_header(f) for f in names]
    known = set(canon)
    if len(names) < 2 or len(known) != len(canon):
        return records, {}
    out, refused, order, blocked = [], {}, None, None
    for i, rec in enumerate(records):
        vals = [(rec.get(f) or '').strip() for f in names]
        filled = [(j, _canon_header(v)) for j, v in enumerate(vals) if v]
        if (len(filled) >= max(2, (len(names) + 1) // 2) and all(c in known for _, c in filled)
                and len({c for _, c in filled}) == len(filled)):
            if all(canon[j] == c for j, c in filled):
                order, blocked = None, None  # même en-tête, même ordre : simple répétition
            elif len(filled) == len(names):
                order, blocked = {j: names[canon.index(c)] for j, c in filled}, None
            else:
                order, blocked = None, first_line[i]
            out.append({f: '' for f in rec})
            continue
        if order is not None:
            moved = {order[j]: vals[j] for j in range(len(names))}
            out.append({**{f: moved.get(f, rec.get(f)) for f in rec}})
            continue
        first = next((v for v in vals if v), '')
        if _TOTAL_ROW.match(first):
            refused[i] = ("ligne de totaux : non lue (les totaux du rapport sont recalculés à partir des actions, "
                          "jamais repris d'une ligne de total)")
        elif blocked is not None and any(vals):
            refused[i] = (f"en-tête répété ligne {blocked} avec des colonnes différentes du premier en-tête : bloc non lu "
                          "(jamais réaligné au hasard) — mettre ce bloc dans un fichier séparé")
        out.append(rec)
    return out, refused


# P2-408 : feuille « Bilan » d'un classeur (une ligne par équipe : Équipe, Buts…) — pas une liste d'actions.
_TEAM_SHEET_TEAM = {'equipe', 'team', 'club', 'equipes', 'teams'}
_TEAM_SHEET_GOALS = {'buts', 'but', 'goals', 'goal', 'score', 'total_buts', 'buts_marques', 'goals_scored', 'total',
                     'final', 'score_final', 'final_score'}
_TEAM_SHEET_ACTION = {'periode', 'chrono', 'type', 'joueur', 'joueuse', 'bonnet', 'cap', 'player', 'temps', 'time',
                      'action', 'nom', 'name', 'numero', 'no', 'n'}


def team_goal_sheet(text, aliases=None):
    """P2-408 : feuille de totaux PAR ÉQUIPE (« Bilan » : Équipe | Buts [| Tirs…], une ligne par équipe) ->
    {'A': buts, 'B': buts}, sinon None. Jamais importée comme actions (les totaux sont recalculés à partir des actions) :
    elle sert seulement à contrôler le score codé. Équipe non reconnue (ni A / B ni un des deux noms du match),
    buts illisibles, plus de deux lignes d'équipe, colonne de joueuse / chrono / type : None (rien deviné)."""
    from analytics import team_layout, team_periods
    by_period = team_periods.read(text, aliases)  # P0-922 : une colonne, une ligne ou un bloc par quart
    if by_period:
        return {'A': by_period['A']['buts'], 'B': by_period['B']['buts'], **({'periodes': by_period['periodes']} if 'periodes' in by_period else {}),
                # P2-2452 : score par mi-temps (tableau par mi-temps) gardé pour le contrôle de chaque mi-temps
                **({'mi_temps': by_period['mi_temps']} if by_period.get('mi_temps') and 'periodes' not in by_period else {})}
    text = team_layout.normalize(text, aliases)  # P1-917
    lines = [l for l in str(text or '').lstrip('\ufeff').splitlines() if l.strip()]
    try:
        delim = csv.Sniffer().sniff(lines[0], delimiters=',;\t').delimiter if lines else ','
    except csv.Error:
        delim = ','
    if 2 <= len(lines) <= 80:
        table = list(csv.reader(lines, delimiter=delim))
        transposed = _transposed_team_sheet(table, aliases)
        if transposed is None:
            transposed = _period_team_sheet(table, aliases)
        if transposed is not None:
            return transposed
    if len(lines) < 2 or len(lines) > 5:
        return None
    table = list(csv.reader(lines, delimiter=delim))
    head = [_canon_header(h) for h in table[0]]
    if set(head) & _TEAM_SHEET_ACTION:
        return None
    t_col = next((i for i, h in enumerate(head) if h in _TEAM_SHEET_TEAM), None)
    g_col = next((i for i, h in enumerate(head) if h in _TEAM_SHEET_GOALS), None)
    # Colonnes de période (« Q1 », « P2 », « 3e quart », « Prol. ») : score par période, contrôlé lui aussi.
    p_cols = {i: period_from_name(h) for i, h in enumerate(table[0]) if i not in (t_col, g_col)}
    p_cols = {i: int(p) for i, p in p_cols.items() if p and str(p).isdecimal()}
    if len(set(p_cols.values())) != len(p_cols):
        p_cols = {}
    if t_col is None or (g_col is None and not p_cols):
        return None
    out, periods = {}, {}
    for row in table[1:]:
        if not any(c.strip() for c in row):
            continue
        team = (row[t_col] if t_col < len(row) else '').strip()
        goals = (row[g_col] if g_col is not None and g_col < len(row) else '').strip()
        if _TOTAL_ROW.match(team):
            continue
        side = team.upper() if team.upper() in ('A', 'B') else (
            (aliases or {}).get(_norm_name(team)) or short_team_name(team, aliases or {}))
        cells = {p: (row[i] if i < len(row) else '').strip() for i, p in p_cols.items()}
        if (side not in ('A', 'B') or side in out or (g_col is not None and not re.fullmatch(r'\d{1,2}', goals))
                or not all(re.fullmatch(r'\d{1,2}', v) for v in cells.values() if v)):
            return None
        if g_col is None and any(not v for p, v in cells.items() if p <= 4):
            return None  # total déduit des périodes : une période régulière vide le fausserait
        for p, v in cells.items():
            periods.setdefault(p, {})[side] = int(v) if v else None  # case vide (prolongation non jouée) : non lue
        out[side] = int(goals) if g_col is not None else sum(int(v) for v in cells.values() if v)
    if len(out) != 2:
        return None
    periods = {p: v for p, v in periods.items() if v.get('A') is not None and v.get('B') is not None}
    if g_col is None and not periods:
        return None
    if periods:
        out['periodes'] = periods
    return out


def _transposed_team_sheet(table, aliases=None):
    """P2-491 : tableau de totaux par équipe TRANSPOSÉ (une ligne par indicateur, une colonne par équipe : export
    « Tableur équipes » de l'appli, récapitulatif officiel « Statistique | Granville | Lille ») -> même résultat que
    ``team_goal_sheet`` ({'A': buts, 'B': buts[, 'periodes': …]}), sinon None. Seules la ligne des buts et les lignes de
    période (« Q1 », « P2 »…) sont lues ; les autres indicateurs (tirs, exclusions…) ne sont jamais importés. En-tête
    qui n'est pas « indicateur / statistique », deux colonnes d'équipe non reconnues, ligne des buts absente, vide ou
    illisible, deux lignes de buts : None (rien deviné)."""
    if not table or len(table[0]) != 3 or _canon_header(table[0][0]) not in TEAM_TOTALS_FIRST_HEADERS:
        return None
    sides = []
    for team in table[0][1:]:
        team = team.strip()
        sides.append(team.upper() if team.upper() in ('A', 'B') else (
            (aliases or {}).get(_norm_name(team)) or short_team_name(team, aliases or {})))
    if sorted(str(s) for s in sides) != ['A', 'B']:
        return None
    goals, periods = None, {}
    for row in table[1:]:
        label = (row[0] if row else '').strip()
        cells = [(row[i] if i < len(row) else '').strip() for i in (1, 2)]
        period = period_from_name(label)
        key = _canon_header(label)
        if key in _TEAM_SHEET_GOALS and key not in ('total',):
            if goals is not None or not all(re.fullmatch(r'\d{1,2}', c) for c in cells):
                return None
            goals = {sides[0]: int(cells[0]), sides[1]: int(cells[1])}
        elif period and str(period).isdecimal() and all(re.fullmatch(r'\d{1,2}', c) for c in cells):
            if int(period) in periods:
                return None
            periods[int(period)] = {sides[0]: int(cells[0]), sides[1]: int(cells[1])}
    if goals is None:
        return None
    if periods:
        goals['periodes'] = periods
    return goals


_PERIOD_SHEET_OTHER = {'chrono', 'type', 'joueur', 'joueuse', 'bonnet', 'cap', 'player', 'temps', 'time', 'action',
                       'nom', 'name', 'numero', 'issue'}


def _period_team_sheet(table, aliases=None):
    """P2-491 : totaux par période ET par équipe (une ligne par équipe et par période : export
    « statistiques_periodes.csv » de l'appli, feuille « Équipe | Période | Buts | Tirs… ») -> même résultat que
    ``team_goal_sheet`` (buts par période et total = leur somme), sinon None. Seule la colonne des buts est lue. Colonne
    d'action (chrono, type, joueuse…), équipe non reconnue, période illisible ou en double, buts vides ou illisibles,
    période sans ses deux équipes : None (rien deviné, jamais converti en actions)."""
    if not table:
        return None
    head = [_canon_header(h) for h in table[0]]
    if set(head) & _PERIOD_SHEET_OTHER:
        return None
    t_col = next((i for i, h in enumerate(head) if h in _TEAM_SHEET_TEAM), None)
    p_col = next((i for i, h in enumerate(head) if h in ('periode', 'period', 'quart', 'quarter', 'periodo')), None)
    g_col = next((i for i, h in enumerate(head) if h in ('buts', 'but', 'goals', 'goal')), None)
    if None in (t_col, p_col, g_col):
        return None
    periods = {}
    for row in table[1:]:
        if not any(c.strip() for c in row):
            continue
        cell = lambda i: (row[i] if i < len(row) else '').strip()
        team, raw_p, goals = cell(t_col), cell(p_col), cell(g_col)
        side = team.upper() if team.upper() in ('A', 'B') else (
            (aliases or {}).get(_norm_name(team)) or short_team_name(team, aliases or {}))
        p = raw_p if raw_p.isdecimal() else period_from_name(raw_p)
        if (side not in ('A', 'B') or not p or not str(p).isdecimal() or not re.fullmatch(r'\d{1,2}', goals)
                or side in periods.get(int(p), {})):
            return None
        periods.setdefault(int(p), {})[side] = int(goals)
    if not periods or any(set(v) != {'A', 'B'} for v in periods.values()):
        return None
    return {'A': sum(v['A'] for v in periods.values()), 'B': sum(v['B'] for v in periods.values()), 'periodes': periods}


def _inactive_team_note(sheet, coded, active):
    """P3-2735 (sonde 713 `sonde_un_fichier_pause.py --pause 30 --q3-codage --feuilles mt-ecart --tableaux mt-ecart --xlsx
    classeur-equipes --duree 7`) : « buts de la feuille A 3 – 1 B, buts codés A 2 – 0 B : écart pour l'équipe A » taisait l'équipe
    B (aucune action comptée : son seul but rejeté à l'import) — son écart n'était ni dit ni expliqué. Dit comme non comparé."""
    quiet = [T for T in ('A', 'B') if T not in active and isinstance(sheet.get(T), int) and sheet[T] != coded.get(T)]
    if not quiet or len(quiet) == 2:
        return ''
    T = quiet[0]
    return (f" ; équipe {T} : {sheet[T]} but{'s' if sheet[T] > 1 else ''} à la feuille, aucune action comptée au codage "
            "(codage d'une seule équipe, ou ses actions rejetées) : non comparée")


def team_sheet_conflicts(sheets, kept, sheet_periods=None):
    """P2-408 : écart entre le score d'une feuille « Bilan » par équipe et les buts codés (hors tirs au but).
    Rien n'est corrigé : l'écart est dit. Aucun tir codé : rien à contrôler. Équipe sans aucune action codée (codage
    d'une seule équipe) : seule l'autre équipe est contrôlée. P2-798 : feuille d'une période DÉCLARÉE
    (``sheet_periods`` {nom de fichier: période}) : comparée aux seuls buts codés de cette période."""
    if not sheets or not any(r.get('_tir') for r in kept if not r.get('_tab')):
        return []
    def period(r):
        try:
            return int(str(r.get('periode') or '').strip())
        except ValueError:
            return None

    coded = {T: sum(1 for r in kept if r.get('_but') and r.get('_equipe') == T) for T in ('A', 'B')}
    active = {T for T in ('A', 'B') if any(r.get('_equipe') == T and not r.get('_tab') for r in kept)}
    coded_periods = {period(r) for r in kept if not r.get('_tab')}
    out = []
    for label, sheet in sheets:
        only = (sheet_periods or {}).get(str(label)) or (sheet_periods or {}).get(str(label).split(' › ')[0])
        if only:
            # P1-1102 : une MI-TEMPS (tuple de quarts, ex. (1, 2) pour « MT1.csv ») : comparée aux buts codés de ses deux quarts
            periods = tuple(only) if isinstance(only, (tuple, list)) else (only,)
            got = {T: sum(1 for r in kept if r.get('_but') and r.get('_equipe') == T and period(r) in periods)
                   for T in ('A', 'B')}
            gaps = [T for T in sorted(active) if sheet[T] != got[T]]
            if gaps:
                if len(periods) > 1:
                    name = f"MT{1 if min(periods) <= 2 else 2} (P{min(periods)}–P{max(periods)})"
                else:
                    name = f'P{only}' if only <= 4 else f'Prol. {only - 4}'
                if not any(p in coded_periods for p in periods):
                    # P2-2450 : période déclarée sans aucune action codée (codage arrêté avant, partie non filmée) :
                    # ses buts ne sont pas « manquants » — rien à comparer, c'est dit comme tel (pas un écart).
                    out.append(f"{label} : tableau de totaux par équipe déclaré {name} — buts du tableau A {sheet['A']} – "
                               f"{sheet['B']} B ; aucune action codée en {name} : période non codée, buts du tableau "
                               f"non contrôlés (pas un écart du codage)")
                    continue
                # P2-2454 : mi-temps déclarée dont un seul quart est codé, tableau au-dessus du codage : l'écart peut venir
                # du quart non codé (plus « but manquant, en trop ou mal attribué ? » seul).
                unc = [p for p in periods if p not in coded_periods]
                why = (f"P{unc[0]} sans aucune action codée : ses buts ne sont pas dans le codage, l'écart peut en venir"
                       if unc and all(sheet[T] > got[T] for T in gaps) else "but manquant, en trop ou mal attribué ?")
                in_periods = [r for r in kept if period(r) in periods]
                out.append(f"{label} : tableau de totaux par équipe déclaré {name} — buts du tableau A {sheet['A']} – "
                           f"{sheet['B']} B, buts codés en {name} A {got['A']} – {got['B']} B : écart pour l'équipe "
                           f"{' et '.join(gaps)} ({why})"
                           + _sheet_gap_duplicates(in_periods, gaps, sheet, got)  # P3-2821
                           + " — à vérifier")
            continue
        gaps = [T for T in sorted(active) if sheet[T] != coded[T]]
        details = []
        coded_gap = False  # P2-2452 : écart dans une période (ou mi-temps) entièrement codée
        for p, score in sorted((sheet.get('periodes') or {}).items()):
            got = {T: sum(1 for r in kept if r.get('_but') and r.get('_equipe') == T and period(r) == p)
                   for T in ('A', 'B')}
            if any(score[T] != got[T] for T in active):
                name = f'P{p}' if p <= 4 else f'Prol. {p - 4}'
                coded_gap = coded_gap or p in coded_periods
                details.append(f"{name} : feuille A {score['A']} – {score['B']} B, "
                               + (f"codé A {got['A']} – {got['B']} B" if p in coded_periods
                                  else "aucune action codée (période non codée, pas un écart)"))
        if not sheet.get('periodes'):
            # P2-2452 (sonde 685) : tableau par MI-TEMPS (score par quart inconnu) : chaque mi-temps comparée aux buts codés
            # de ses deux quarts — un écart dans une mi-temps entièrement codée n'est pas expliqué par les périodes non codées.
            for h, score in sorted((sheet.get('mi_temps') or {}).items()):
                qs = (1, 2) if int(h) == 1 else (3, 4)
                got = {T: sum(1 for r in kept if r.get('_but') and r.get('_equipe') == T and period(r) in qs)
                       for T in ('A', 'B')}
                if not any(score.get(T) != got[T] for T in active):
                    continue
                unc = [q for q in qs if q not in coded_periods]
                coded_gap = coded_gap or not unc
                details.append(f"MT{int(h)} (P{qs[0]}–P{qs[1]}) : feuille A {score.get('A')} – {score.get('B')} B, "
                               + ("aucune action codée (mi-temps non codée, pas un écart)" if len(unc) == 2 else
                                  f"codé A {got['A']} – {got['B']} B"
                                  + (f" (P{unc[0]} sans action codée)" if unc else "")))
        if gaps or details:
            where = f" ; par période — {' ; '.join(details)}" if details else ''
            # P2-2452 (sonde 685) : codage partiel (périodes réglementaires sans aucune action codée) et feuille au-dessus du
            # codage pour chaque équipe en écart, sans écart dans une période codée : l'écart peut venir des périodes non codées
            # — plus « but manquant, en trop ou mal attribué ? » comme une erreur du codage.
            uncoded = [p for p in range(1, 5) if p not in coded_periods]
            why = (f" (périodes {', '.join(f'P{p}' for p in uncoded)} sans aucune action codée : leurs buts ne sont pas "
                   "dans le codage, l'écart peut en venir)"
                   if uncoded and not coded_gap and all(sheet[T] > coded[T] for T in gaps)
                   else " (but manquant, en trop ou mal attribué ?)")
            if len(uncoded) == 1 and why.startswith(" (périodes"):
                why = why.replace(" (périodes ", " (période ", 1)
            out.append(f"{label} : feuille de totaux par équipe (pas ajoutée aux actions : les totaux du rapport sont recalculés à "
                       f"partir des actions) — buts de la feuille A {sheet['A']} – {sheet['B']} B, buts codés "
                       f"A {coded['A']} – {coded['B']} B"
                       + (f" : écart pour l'équipe {' et '.join(gaps)}{why}"
                          if gaps else " : même score final mais répartition par période différente")
                       + _inactive_team_note(sheet, coded, active)  # P3-2735
                       + _sheet_gap_duplicates(kept, gaps, sheet, coded)  # P3-2820
                       + f"{where} — à vérifier")
    return out


def _sheet_gap_duplicates(kept, gaps, sheet, coded):
    """P3-2820 (lacune 721, sonde `sonde_deux_fichiers.py --chevauchement --chevauchement-variante joueur --doublon
    video-reenc-avant …`) : avis d'import « buts de la feuille A 3 – 1 B, buts codés A 2 – 1 B : écart pour l'équipe A » sans
    rappeler que 2 buts codés de l'équipe A sont au même instant (doublon probable, dit ailleurs sur la page). Même règle que
    les sections (``box_score._duplicate_goals_in_period``) : même équipe, même période, même chrono. Rien n'est retiré."""
    from collections import Counter
    parts = []
    for T in gaps:
        seen = Counter((str(r.get('periode') or '').strip(), str(r.get('chrono') or '').strip()) for r in kept
                       if r.get('_but') and r.get('_equipe') == T and str(r.get('chrono') or '').strip())
        groups = [(p, c, n) for (p, c), n in seen.items() if n > 1 and p]
        if not groups:
            continue
        excess = sum(n - 1 for _, _, n in groups)
        items = ', '.join(f"{n} buts de l'équipe {T} au même instant (P{p} {c})" for p, c, n in sorted(groups))
        if coded[T] - sheet[T] == excess:
            tail = ', qui explique cet écart'
        elif sheet[T] > coded[T]:
            tail = (f" (sans ce doublon, {coded[T] - excess} but{'s' if coded[T] - excess > 1 else ''} codé"
                    f"{'s' if coded[T] - excess > 1 else ''} : l'écart serait de {sheet[T] - coded[T] + excess})")
        else:
            tail = ''
        parts.append(f" ; parmi les buts codés, {items} : doublon probable{tail}")
    return ''.join(parts)


_ASSIST_TRUE_MARKS = {'x', '✓', '✔'}


def _assist_flag(value, digits=False):
    """P1-753 : case passeuse écrite comme un drapeau (« oui », « non », « true », « x », « ✓ ») : True / False ; None
    si c'est une joueuse (bonnet, nom). « 0 » / « 1 » ne sont des drapeaux que si ``digits`` (colonne entière 0 / 1)."""
    from analytics.json_events import _as_bool
    text = (value or '').strip().lower()
    if not text:
        return None
    if text.isdecimal():
        return (text == '1') if digits and text in ('0', '1') else None
    if text in _ASSIST_TRUE_MARKS:
        return True
    return _as_bool(text)


_TWO_CAPS = re.compile(r'\s*#?\d{1,2}\s*(?:[,/&+;|]|-|\bet\b|\band\b|\by\b)\s*#?\d{1,2}\s*'
                       # P1-913 : « 5 (7) », « 7 -> 5 » (buteuse et passeuse ? dans quel ordre ?) : avant, une joueuse « 5 (7) » inventée
                       r'|\s*#?\d{1,2}\s*\(\s*#?\d{1,2}\s*\)\s*|\s*#?\d{1,2}\s*(?:[-=]?>|<[-=]?|[→←])\s*#?\d{1,2}\s*', re.I)
# P1-913 : passeuse écrite dans la case de l'action (« But (passe 7) », « But, passe décisive n°7 », « Goal (assist #7) »).
_ASSIST_IN_CELL = re.compile(r"^(.*?[^\W\d_].*?)[\s,;:(\[+/–—-]+(?:sur\s+|avec\s+)?(?:une\s+)?(?:pd|p\.\s?d\.|passe(?:\s+d[ée]c(?:\.|isive)?)?|"
                             r"passeu(?:se|r)|assist(?:ed|ance)?)\s*(?:de\s+la|du|de|d['’]|par|by|from|:|=)?\s*"
                             r"(?:bonnet\s*)?(?:n\s*[°ºo]?\s*|#\s*)?(\d{1,2})\s*[)\]]?$", re.I)


def _assist_in_cell(clean):
    """P1-913 : avant, « type inconnu » : le BUT était rejeté. Lu seulement si le reste de la case est un but ; la passeuse d'une autre
    colonne prime (même bonnet) ou, si elle diffère, la ligne reste refusée."""
    for key in ('type', 'issue'):
        m = _ASSIST_IN_CELL.match(clean[key] or '')
        if not m:
            continue
        head = m.group(1).strip()
        if _vocab(re.split(r'[\s,;:(]', head)[0], ISSUE_SYNONYMS) != 'but' or re.search(
                r'encaiss|concéd|conced|refus|annul|contra\b|subi|against', head, re.I):
            continue
        cap = str(int(m.group(2)))
        if clean['joueur2'] and clean['joueur2'] != cap or cap == clean['joueur']:  # passeuse = buteuse : incohérent
            continue
        clean[key], clean['joueur2'] = head, cap


# P1-761 : deux joueuses NOMMÉES dans une case (« Dupont / Martin », « Dupont & Martin », « Dupont et Martin »). La
# virgule n'en fait pas partie (« Dupont, M. » = nom, initiale) ni « y » (double nom espagnol « García y López »).
_NAME_SPLIT = re.compile(r'\s*[/&+|;]\s*|\s+(?:et|and)\s+', re.I)


def _two_names(value):
    parts = _NAME_SPLIT.split(value or '')
    return len(parts) == 2 and all(re.search(r'[^\W\d_]{2}', p) for p in parts)


_TEAM_LETTER = re.compile(r'\s*(?:[ée]quipe|team|eq\.?|éq\.?)\s*[-_:]?\s*([ab])\s*', re.I)
IGNORED_PREFIX = 'colonnes non lues'
OVERLAP_MARK = ' : même instant que '  # P2-257 : marque des vrais recouvrements entre fichiers
REFILMED_MARK = ' : même action que '  # P1-1541 : même action codée dans deux parties vidéo qui se recouvrent


_CELL_CAP_FIRST = re.compile(r'^(?:#|n°|nº)?\s*(\d{1,2})(?:\s*[-–:.)]\s*|\s+)(\D.*)$', re.I)
_CELL_CAP_LAST = re.compile(r'^(\D.*?)(?:\s+|\s*(?:#|n°|nº|\())(?:#|n°|nº)?\s*(\d{1,2})\s*\)?$', re.I)
_COUNTS_CELL = re.compile(r'\b\d\s*(?:x|v|vs|c|on|contre|against)\s*\d\b', re.I)


BOTH_TEAMS = 'les deux équipes à la fois'


def _action_and_cap(value):
    """« But 5 », « 5 - But », « But 6c5 n°7 » -> (action, bonnet) ; bonnet '' si aucun numéro de 1 à 15 n'est isolé."""
    value = value.strip()
    first = None if _COUNTS_CELL.match(value) else _CELL_CAP_FIRST.match(value)
    if first and 1 <= int(first.group(1)) <= 15:
        return first.group(2).strip(), first.group(1)
    last = _CELL_CAP_LAST.match(value)
    if last and 1 <= int(last.group(2)) <= 15 and all(m.end() < len(value.rstrip(' )')) for m in _COUNTS_CELL.finditer(value)):
        return last.group(1).strip(' -–:('), last.group(2)
    return value, ''


def _team_columns_header(cells, aliases):
    """(indice, nom) des DEUX colonnes d'équipe d'une ligne d'en-tête, ou None. Reconnues seulement par paire opposée : noms des
    deux équipes, « Nous / Adversaire », « Équipe A / Équipe B », « Blancs / Bleus », « Domicile / Extérieur »."""
    sides = {}
    for i, cell in enumerate(cells):
        key = re.sub(r'^(?:(?:n|no|num|numero|bonnets?|joueuses?|joueurs?|action|actions)\s+)+(?:de\s+|des\s+)?', '',
                     re.sub(r'[°.:()]', ' ', _norm_name(cell))).strip()
        key = ' '.join(key.split())
        if len(key) < 2 and _norm_name(cell) == key:
            continue
        side = (aliases or {}).get(key) or ('A' if key in OUR_WORDS or key == 'equipe a' else
                                            'B' if key in THEIR_WORDS or key == 'equipe b' else None)
        if side is None and ' ' not in key:  # P2-1317 : colonnes « LUC » / « GWP » (sigles du nom complet saisi)
            side = acronym_sides(cell, aliases).get(key.replace('.', ''))
        if side in ('A', 'B') and key not in HOME_WORDS + AWAY_WORDS + WHITE_WORDS + DARK_WORDS:
            sides.setdefault('nom', []).append((side, i, side))
        for pair, (one, two) in (('bonnet', (WHITE_WORDS, DARK_WORDS)), ('lieu', (HOME_WORDS, AWAY_WORDS))):
            if len(key) > 1 and key in one + two:
                sides.setdefault(pair, []).append((key in one, i, key))
    for found in sides.values():
        if len(found) == 2 and found[0][0] != found[1][0]:
            return [(i, name) for _side, i, name in found]
    return None


def _two_team_columns(text, aliases, timeless=False):
    """P1-904 : journal avec UNE COLONNE PAR ÉQUIPE au lieu d'une colonne équipe — feuille de marque officielle (« Temps ; Blancs ;
    Bleus ; Action ; Score », bonnet dans la colonne de l'équipe) ou tableau de club (« Chrono ; Nous ; Adversaire », « But 5 »
    dans la colonne) -> même texte avec les colonnes equipe / bonnet (/ type). Avant : fichier entier refusé. Texte rendu tel
    quel si l'en-tête a déjà une équipe ou une joueuse, ou si les deux colonnes ne contiennent que des nombres sans action
    (score). Une ligne remplie des deux côtés : deux actions simultanées (sans colonne action), sinon laissée sans équipe."""
    lines = text.splitlines()
    for index, line in enumerate(lines[:10]):
        delimiter = sniff_delimiter(line)
        if line.count(delimiter) < 2:
            continue
        head = next(csv.reader([line], delimiter=delimiter), [])
        pair = _team_columns_header(head, aliases)
        if not pair:
            continue
        if timeless and any(c.strip()[:1].isdigit() for c in head):
            continue  # ligne d'action (« 20/12 ; Cherbourg ; 1 ; Granville ; 5 ; But »), pas un en-tête
        others = [_canon_header(c) for i, c in enumerate(head) if i not in (pair[0][0], pair[1][0])]
        kinds = {HEADER_SYNONYMS.get(k, k) for k in others}
        has_type = 'type' in kinds  # ``timeless`` (P1-931) : journal sans temps, reconnu à sa colonne action ou à ses mots d'action
        if kinds & {'equipe', 'joueur'} or not (timeless or kinds & {'chrono', '_ecoule'} or set(others) & AMBIGUOUS_TIME_HEADERS):
            return text
        try:
            body = list(csv.reader(io.StringIO('\n'.join(lines[index + 1:])), delimiter=delimiter))
        except csv.Error:
            return text
        (left, left_name), (right, right_name) = pair
        cells = [r[i].strip() for r in body for i in (left, right) if i < len(r) and r[i].strip()]
        if not has_type and not any(re.search(r'[^\W\d_]{2,}', c) for c in cells):
            return text
        if timeless and (not has_type and not all(re.search(r'[^\W\d_]{2,}', c) for c in cells)
                         or 'equipe' in {HEADER_SYNONYMS.get(_canon_header(head[i]), _canon_header(head[i])) for i in (pair[0][0], pair[1][0])}):
            return text  # tableau de nombres, ou vraie colonne équipe à côté d'une colonne « Adversaire »
        both = sum(1 for r in body if len(r) > max(left, right) and r[left].strip() and r[right].strip())
        if has_type and both * 2 > sum(1 for r in body if any(c.strip() for c in r)):
            return text  # deux nombres sur presque toutes les lignes : score courant, pas des bonnets
        head[left], head[right] = 'equipe', 'bonnet'
        out, extra = [head if has_type else head + ['type']], []
        for row in body:
            if not any(c.strip() for c in row):
                out.append(row)
                continue
            row = row + [''] * (len(head) - len(row))
            sides = [(name, row[i].strip()) for i, name in ((left, left_name), (right, right_name))
                     if not _PLACEHOLDER.fullmatch(row[i].strip())]
            made = []
            if has_type:
                name, cap = sides[0] if len(sides) == 1 else (BOTH_TEAMS if sides else '', '')
                made.append((name, '' if cap.lower() in ('x', '✓', '✔') else cap, None))
            else:
                made.extend((name, *reversed(_action_and_cap(value))) for name, value in sides)
            for n, (name, cap, kind) in enumerate(made or [('', '', '')]):
                new = list(row)
                new[left], new[right] = name, cap
                (extra if n else out).append(new if kind is None else new + [kind])
        buf = io.StringIO()
        csv.writer(buf, delimiter=delimiter, lineterminator='\n').writerows(out + extra)
        return '\n'.join(lines[:index]) + ('\n' if index else '') + buf.getvalue()
    return text


def type_from_name(label):
    """P1-920 : « buts.csv », « exclusions.csv » (un fichier par type d'action, sans colonne action) -> le mot, sinon None. Le nom
    entier doit être UNE action, avec son issue s'il s'agit d'un tir (« tirs.csv » : refusé comme avant)."""
    name = _norm_name(_file_stem(label))
    kind, issue, _sit = _type_with_issue(name, '', '')
    known = _vocab(name, ISSUE_SYNONYMS) == 'but' or _vocab(kind, TYPE_SYNONYMS) in TYPES and (
        _vocab(kind, TYPE_SYNONYMS) != 'tir' or bool(issue))
    return name if known else None


def _file_rows(text, aliases=None, default_period=None, default_team=None, scoreboard=False, ignored=None, refs=None,
               time_kind=None, swapped=None, default_type=None, label='', period_s=None, said=None):
    """Lignes brutes d'un CSV d'événements (séparateur ',' ou ';'), clés normalisées sur COLS.

    ``aliases`` (voir ``team_aliases``) traduit une colonne equipe contenant le nom exact d'une équipe.
    ``refs`` : références des actions d'un export XML / JSON converti (une par ligne de données) ; P1-279, le numéro de
    ligne renvoyé devient « 3 (action n° 5, début 12.4 s) » pour que le rejet désigne l'action du fichier d'origine.
    ``swapped`` (liste) : fichier DÉCLARÉ par l'utilisateur comme codé avec A / B inversées (P2-385) ; seules les lettres
    A / B écrites dans la colonne equipe sont inversées (un nom d'équipe, Home / Away ou l'équipe du nom de fichier
    désignent déjà la bonne équipe), ainsi que la colonne de score « x-y » ; une entrée est ajoutée par ligne inversée.
    """
    from analytics import journal_layout
    text = text.lstrip('﻿')
    table, _delimiter = journal_layout._table(text)
    head, kinds = journal_layout._header(table, time_kind) if table else (None, {})
    several = journal_layout.several_matches(table, head, kinds) if head is not None else ''
    if several:
        raise ValueError(several)
    if refs is None:
        text = journal_layout.side_by_side(text, aliases)  # P1-960
    text = _two_team_columns(text, aliases)
    if refs is None:  # mises en page de tableur ; jamais un export XML / JSON (sa période vide a sa propre explication)
        text = journal_layout.normalize(journal_layout.split_period_clock(text), bool(default_period), time_kind)
        if default_type:
            text = journal_layout.named_action(text, default_type, time_kind)
        text = journal_layout.score_pair(journal_layout.counted(text, time_kind, said), time_kind, aliases)
        text = text if default_period else journal_layout.match_elapsed(text, time_kind, period_s, said)
        if label:  # P1-925 : « 5 Ana.csv »
            from analytics import player_file
            text = player_file.in_journal(text, label, aliases, time_kind)
    skip = _header_line(text, time_kind)
    if skip:
        text = ''.join(text.splitlines(keepends=True)[skip:])
    reader = csv.DictReader(io.StringIO(text), delimiter=sniff_delimiter(text))
    fieldnames = list(reader.fieldnames or [])
    first_last = first_last_name_columns({f: _canon_header(f) for f in fieldnames if f})
    if first_last:  # P2-472 : « Prénom » + « Nom » réunis dans une colonne « Nom complet » (lue comme le nom)
        fieldnames = [JOINED_NAME_COLUMN if f == first_last[1] else f for f in fieldnames if f != first_last[0]]
    header = _header_map(fieldnames, time_kind)
    keeper_first_last = keeper_first_name_column(fieldnames, header)
    if keeper_first_last:  # P2-476 : prénom de la gardienne réuni à son nom (colonne nom gardée, prénom retiré)
        fieldnames = [f for f in fieldnames if f != keeper_first_last[0]]
        header = _header_map(fieldnames, time_kind)
    records, line_numbers = [], []
    for rec in reader:  # les lignes entièrement vides sont sautées par le lecteur CSV : n° de ligne du fichier gardé
        records.append(rec)
        line_numbers.append(skip + reader.line_num)
    records, refused_rows = _repeated_headers(records, reader.fieldnames, line_numbers)
    from analytics.csv_safe import is_missing_cell, unsafe_cell  # P1-617 : CSV exporté (formules neutralisées) réimporté à l'identique
    records = [{k: unsafe_cell(v) for k, v in rec.items()} if isinstance(rec, dict) else rec for rec in records]
    # P1-821 : cases « donnée absente » d'un export pandas / R / Excel (« nan », « NA », « #N/A »…) : avant, joueuse « nan »
    # comptée (but, passe décisive, gardienne) et ligne entière rejetée pour « x illisible ». Une équipe peut s'écrire « NA ».
    team_raws = {raw for raw, key in header.items() if key == 'equipe'}
    records = [{k: '' if is_missing_cell(v) and not (k in team_raws and v.strip() == 'NA') else v for k, v in rec.items()}
               for rec in records]
    if first_last:
        records = [{**rec, JOINED_NAME_COLUMN: join_first_last(rec.get(first_last[0]), rec.get(first_last[1]))}
                   for rec in records]
    if keeper_first_last:
        records = [{**rec, keeper_first_last[1]: join_first_last(rec.get(keeper_first_last[0]),
                                                                 rec.get(keeper_first_last[1]))} for rec in records]
    # P2-97 bis : « Min » + « Sec » avec sens du temps déclaré : réunies en une colonne m:ss de ce sens.
    min_sec, min_sec_raws = _min_sec_columns(header, time_kind), set()
    if min_sec:
        merged = _merge_min_sec(records, *min_sec)
        if merged is not None:
            records, min_sec_raws = merged, set(min_sec)
            header = {**header, MERGED_TIME_COLUMN: time_kind}
    header = _video_time_column(header, records)
    fields = set(header.values())
    # P2-150 : deuxième colonne pour le type ou l'issue (« Issue » ET « Result », exports fusionnés à la main) : avant
    # listée « non lue » et ses valeurs perdues (tir sans issue rejeté, contradiction jamais vue). Elle complète
    # maintenant les cases vides ; deux valeurs différentes sur une ligne = ligne rejetée, jamais tranché.
    mains = {key: raw for raw, key in header.items()}
    receiver_only = 'joueur2' in mains and _canon_header(mains['joueur2']) in RECEIVER_HEADERS
    # P1-1150 : colonne joueur2 nommée PASSEUSE (« Passeur », « Assist », « Assisted by », « Assist # »…) : sur un tir, c'est la
    # passeuse décisive ; sur une ligne « passe », elle désigne la PASSEUSE, jamais la receveuse (avant : « Passeur 4 » sur la
    # passe de la joueuse 5 devenait « 5 passe à 4 » = sens de la passe inventé, réseau de passes faux).
    passer_main = ('joueur2' in mains and not receiver_only
                   and _canon_header(mains['joueur2']) not in NEUTRAL_SECOND_PLAYER_HEADERS)
    # P2-228 : colonne passeuse (joueur2 des tirs) ET colonne receveuse : la receveuse complète les lignes « passe ».
    receiver_extra = None if receiver_only or 'joueur2' not in mains else next(
        (raw for raw, key in sorted(header.items(), key=lambda kv: kv[1] != 'receiver_number') if key in RECEIVER_HEADERS),
        None)  # P1-1151 : bonnet de la receveuse avant son nom
    # P1-964 ; P1-1161 : bonnet (« drawn_by number ») avant le nom quand un objet JSON donne les deux.
    drawn_by = next((raw for raw, key in sorted(header.items(), key=lambda kv: not kv[1].rsplit('_', 1)[-1] in
                                                ('number', 'no', 'cap', 'num', 'numero', '#'))
                     if key in DRAWN_BY_HEADERS), None)
    # P2-1171 : colonnes tireuse de penalty, bonnet d'abord (« penalty: {taker: {number, name}} ») ; 1re valeur écrite par ligne.
    takers = [raw for raw, key in sorted(header.items(), key=lambda kv: not kv[1].rsplit('_', 1)[-1] in
                                         ('number', 'no', 'cap', 'num', 'numero', '#'))
              if key in TAKER_HEADERS and key not in COLS and HEADER_SYNONYMS.get(key) is None]
    twins = {raw: HEADER_SYNONYMS.get(key) for raw, key in header.items()
             if HEADER_SYNONYMS.get(key) in ('type', 'issue') and key != HEADER_SYNONYMS.get(key)
             and key not in WEAK_HEADERS
             and HEADER_SYNONYMS.get(key) in mains}
    # P1-235 : colonnes drapeaux de situation (« PowerPlay », « Counter attack », « Man down » : 1 / 0, oui / non) ;
    # avant, listées non lues et les buts de supériorité comptés en jeu placé. Lues seulement si TOUTES leurs valeurs
    # sont des drapeaux (une colonne « Counter » 1, 2, 3 n'est jamais une contre-attaque) ; contradictions refusées.
    from analytics.json_events import _apply_flags, _as_bool, _flag_key
    flag_raws = {raw for raw, key in header.items() if key not in COLS and _flag_key(raw, penalty=True)
                 and all(_as_bool(rec.get(raw)) is not None for rec in records if (rec.get(raw) or '').strip())
                 and any((rec.get(raw) or '').strip() for rec in records)}
    subtype_raws = [raw for raw, key in header.items() if key in SUBTYPE_HEADERS]  # P2-751
    # P1-745 : colonnes drapeaux d'ISSUE (« Goal » / « isGoal » / « Successful » / « Won » : 1 / 0, oui / non, booléens
    # JSON) : lues sur les types dont l'issue change le compte (voir ``json_events.apply_outcome_flags``).
    from analytics.json_events import apply_outcome_flags, outcome_flag_kind, outcome_flag_reads
    outcome_raws = {raw for raw, key in header.items() if key not in COLS and raw not in flag_raws
                    and outcome_flag_kind(raw)
                    and all(_as_bool(rec.get(raw)) is not None for rec in records if (rec.get(raw) or '').strip())
                    and any((rec.get(raw) or '').strip() for rec in records)}
    # P1-753 : colonne passeuse / receveuse remplie de drapeaux (« Assist: oui / non », « assist: true », « x ») : avant,
    # « oui » / « non » / « true » devenaient une PASSEUSE (passe décisive créditée à « non » dans le tableau des
    # joueuses). Un mot drapeau n'est jamais une joueuse ; « 0 » / « 1 » seulement si toute la colonne est 0 / 1.
    j2_raw = mains.get('joueur2')
    j2_values = [(rec.get(j2_raw) or '').strip() for rec in records] if j2_raw else []
    j2_values = [v for v in j2_values if v]
    # P2-757 : « assist: {name, number} » -> le bonnet identifie la passeuse, le nom est gardé comme nom de la passeuse.
    # P2-768 : idem pour « Passeur » (bonnets seulement) + « Nom passeur » : avant, « colonne non lue », nom perdu.
    j2_caps_only = bool(j2_values) and all(_cap_label(v).isdecimal() or _PLACEHOLDER.fullmatch(v) for v in j2_values)
    j2_name_raw = next((raw for raw, key in header.items() if key not in COLS and HEADER_SYNONYMS.get(key) == 'joueur2'
                        and key not in RECEIVER_HEADERS and (
                            _canon_header(j2_raw) in ASSIST_CAP_HEADERS or (j2_caps_only and key in ASSIST_NAME_HEADERS))),
                       None) if j2_raw and _canon_header(j2_raw) not in RECEIVER_HEADERS else None
    if j2_raw and _canon_header(j2_raw) == 'receiver_number':
        # P1-1151 : « receiver: {name, number} » (colonnes « receiver » + « receiver number ») : le bonnet identifie la receveuse,
        # le nom est gardé comme son nom. Avant : le NOM prenait la place du bonnet (receveuse « Durand » ≠ « 4 » de la feuille,
        # deux joueuses dans le réseau de passes) et le bonnet était listé « non lu ».
        j2_name_raw = next((raw for raw, key in header.items() if key in RECEIVER_HEADERS and key != 'receiver_number'
                            and key not in COLS), None)
    j2_digit_flags = bool(j2_values) and all(v in ('0', '1') for v in j2_values) and '0' in j2_values
    j2_flagged = any(_assist_flag(v, j2_digit_flags) is not None for v in j2_values)
    # P1-756 : même défaut pour la colonne gardienne (« Gardien: oui » -> arrêt crédité à une gardienne « oui »).
    gk_raw = mains.get('gardienne')
    gk_values = [v for v in ((rec.get(gk_raw) or '').strip() for rec in records) if v] if gk_raw else []
    gk_digit_flags = False  # « 1 » est le bonnet habituel de la gardienne : jamais lu comme un drapeau ici
    gk_flagged = any(_assist_flag(v, gk_digit_flags) is not None for v in gk_values)
    # P1-759 : même défaut pour la colonne receveuse SECONDAIRE (passeuse ET receveuse dans le fichier) : « Receveuse:
    # oui / non » devenait une receveuse « oui » (réseau de passes, passes reçues). Mot drapeau jamais copié.
    rx_values = [v for v in ((rec.get(receiver_extra) or '').strip() for rec in records) if v] if receiver_extra else []
    rx_digit_flags = bool(rx_values) and all(v in ('0', '1') for v in rx_values) and '0' in rx_values
    rx_flagged = any(_assist_flag(v, rx_digit_flags) is not None for v in rx_values)
    status_raws, cancelled_rows = _cancelled_columns(header, records)
    if ignored is not None:
        if j2_flagged:
            ignored.append(f"{j2_raw.strip()[:20]} (oui / non ≠ joueuse)")
        if rx_flagged:
            ignored.append(f"{receiver_extra.strip()[:20]} (oui / non ≠ joueuse)")
        if gk_flagged:
            ignored.append(f"{gk_raw.strip()[:20]} (oui / non ≠ gardienne)")
        # P2-103 : colonnes dont aucune statistique n'est tirée (avant : ignorées sans le dire, ex. « Assisted by »).
        # P3-69 : colonne de technique de tir (« Shot type ») gardée dans la note des tirs (P2-191) : plus listée non lue.
        known = (set(COLS) | {'_ecoule', 'goalkeeper', 'gardien'} | set(PART_COLUMNS) | set(SCORE_COLUMNS)
                 | set(TECHNIQUE_COLUMNS))
        from analytics.json_events import _is_shot
        type_raw = mains.get('type')
        # Drapeau « penalty » sur une faute / exclusion (provoqué ou concédé ?) : non lu (P2-143), colonne toujours listée.
        unread_penalty = {raw for raw in flag_raws if not _flag_key(raw) and any(
            _as_bool(rec.get(raw)) and not _is_shot({'type': rec.get(type_raw) or ''}) for rec in records)}
        # Drapeau d'issue sur un type qui ne le lit pas (faute, exclusion…) : colonne toujours listée (P1-745).
        unread_outcome = {raw for raw in outcome_raws if any(
            (rec.get(raw) or '').strip() and not outcome_flag_reads(rec.get(type_raw) or '', raw) for rec in records)}
        # P1-1161 : provocatrice écrite sur un type qui ne la lit pas (tir, passe…) : colonne listée (avant : ignorée sans le dire).
        drawn_read = drawn_by and not any((rec.get(drawn_by) or '').strip() and _vocab(rec.get(type_raw) or '', TYPE_SYNONYMS)
                                          not in ('exclusion', 'penalty_concede', 'faute') for rec in records)
        # P2-1171 : tireuse de penalty écrite sur un type qui n'est pas un tir de penalty : colonne listée non lue.
        taker_read = bool(takers) and not any(any((rec.get(t) or '').strip() for t in takers)
                                              and _vocab(rec.get(type_raw) or '', TYPE_SYNONYMS) not in PENALTY_SHOT_TYPES
                                              for rec in records)
        ignored.extend(raw.strip() for raw, key in header.items() if raw.strip() and key not in known and raw not in twins
                       and (raw not in flag_raws or raw in unread_penalty)
                       and (raw not in outcome_raws or raw in unread_outcome) and raw != receiver_extra
                       and not (raw == drawn_by and drawn_read)
                       and not (raw in takers and taker_read)
                       and raw not in min_sec_raws and raw not in status_raws and key not in SUBTYPE_HEADERS and raw != j2_name_raw)
    if default_period and 'periode' not in fields:
        fields.add('periode')  # fichier / feuille « Q2 » sans colonne période : la période est celle du nom
    else:
        default_period = None
    if default_team and 'equipe' not in fields:
        fields.add('equipe')  # un fichier / une feuille par équipe, nommé exactement comme elle
    else:
        default_team = None
    if aliases and 'equipe' not in fields and 'type' in mains:
        # P2-367 bis : AUCUNE colonne équipe mais le nom d'équipe du match dans la case de type (« Lille Goal ») pour au
        # moins la moitié des actions : lignes lues une par une (`_team_in_type`), les autres refusées et listées.
        named = [rec.get(mains['type']) for rec in records if (rec.get(mains['type']) or '').strip()]
        if named and 2 * sum(1 for value in named if _team_in_type(value, aliases)[0]) >= len(named):
            fields.add('equipe')
    if aliases and 'equipe' not in fields and 'joueur' in mains:
        # P2-1270 : AUCUNE colonne équipe mais l'équipe dans la case joueuse (« LILLE UC #7 », « Granville 4 ») pour au moins la
        # moitié des actions : lignes lues une par une (`team_in_player`), les autres refusées et listées.
        named = [rec.get(mains['joueur']) for rec in records if (rec.get(mains['joueur']) or '').strip()]
        if named and 2 * sum(1 for value in named if team_in_player(value, aliases)) >= len(named):
            fields.add('equipe')
    elapsed_only = '_ecoule' in fields and 'chrono' not in fields
    if elapsed_only:
        fields.add('chrono')
    # P2-66 : ni chrono (ni temps écoulé) mais un temps vidéo : période/chrono lus au tableau à cet instant.
    from_board = bool(scoreboard) and 'chrono' not in fields and 'video_s' in fields
    if from_board:
        fields |= {'chrono', 'periode'}
    missing = [c for c in REQUIRED_COLUMNS if c not in fields]
    if missing:
        hint = ''
        temps_cols = fields & {'time', 'temps', 'heure', 'minute', 'tiempo', 'tempo', 'zeit', 'ido', 'vrijeme', 'vreme',
                               'tijd', 'minuto', 'minuti', 'minuut', 'vremja', 'chronos', 'xronos', 'cas', 'timp', 'czas', 'sure'} | (
                                   fields & AMBIGUOUS_TIME_HEADERS)
        temps_hint = ("une colonne « temps » existe mais ne dit pas lequel : la renommer « chrono » si c'est le temps "
                      "RESTANT au tableau, « temps_ecoule » si c'est le temps écoulé dans la période (ou depuis le début "
                      "du match, ramené à chaque période), « video_s » si c'est "
                      "le temps de la vidéo" + (" — ou choisir à l'import le sens de la colonne « Temps »"
                                                if fields & AMBIGUOUS_TIME_HEADERS else ""))
        if 'chrono' in missing and 'video_s' in fields:
            hint = (" (le fichier a un temps vidéo : une fois l'analyse vidéo du match terminée avec lecture du tableau, "
                    "la période et le chrono y sont lus à chaque instant" + (
                        # P3-382 : colonne « Temps » ambiguë À CÔTÉ du temps vidéo : la piste la plus directe était tue.
                        " ; " + temps_hint if temps_cols else "") + ")")
        elif 'chrono' in missing and fields & {'min', 'mins', 'minute', 'minutes', 'mn'} and fields & {
                'sec', 'secs', 'second', 'seconds', 'seconde', 'secondes', 's'}:
            # P2-97 : minutes et secondes en deux colonnes : temps restant ou écoulé ? jamais deviné.
            hint = (" (minutes et secondes sont dans deux colonnes : " + (
                "une valeur n'est pas un nombre entier de minutes ou de secondes 0–59, rien n'est arrondi"
                if min_sec else "choisir à l'import le sens du temps (restant au tableau ou écoulé dans la période), "
                "ou les réunir en une colonne « chrono » m:ss si c'est le temps RESTANT au tableau, ou "
                "« temps_ecoule » si c'est le temps écoulé dans la période") + ")")
        elif 'chrono' in missing and temps_cols:
            # P2-87 : « Time » / « Temps » ne dit pas si c'est le temps restant, écoulé ou de la vidéo : jamais deviné.
            hint = " (" + temps_hint + ")"
        keys = list(header.values())
        if not hint and 'type' in missing and keys and keys[0] in TEAM_TOTALS_FIRST_HEADERS:
            # P2-490 : tableau de totaux PAR ÉQUIPE (une ligne par indicateur, une colonne par équipe), ex. l'export
            # « Tableur équipes » de l'appli ou un récapitulatif officiel : avant, refus muet sur les colonnes manquantes.
            hint = (" (tableau de totaux par équipe — une ligne par indicateur, une colonne par équipe — : ce n'est pas "
                    "un fichier action par action ; l'application importe les actions datées (période, chrono, équipe, "
                    "type) ou une feuille de totaux par joueuse (une ligne par joueuse : équipe, bonnet, buts, tirs…))")
        elif not hint and 'type' in missing and 'periode' in keys and 'equipe' in keys and set(keys) & TOTAL_STAT_HEADERS:
            # P2-490 : totaux par période et par équipe (ex. l'export « statistiques_periodes.csv ») : pas des actions.
            hint = (" (totaux par période et par équipe (buts, tirs…) : ce n'est pas un fichier action par action ; "
                    "l'application importe les actions datées (période, chrono, équipe, type) ou une feuille de totaux "
                    "par joueuse (une ligne par joueuse : équipe, bonnet, buts, tirs…))")
        if 'periode' in missing and not hint and {'mi_temps', 'mi-temps', 'mitemps', 'mt', 'half'} & set(keys):  # P2-949
            hint = (" (la mi-temps ne dit pas le quart : ajouter une colonne « quart » de 1 à 4 ; ou retirer la colonne de temps pour que les actions soient "
                    "comptées sans être datées)")
        codes = [c for c in (re.sub(r'^(?:n°|nº|no|n|num|bonnets?)[\s.:]+', '', str(f or '').strip(), flags=re.I)
                             for f in (reader.fieldnames or [])) if 2 <= len(c.replace('.', '')) <= 6
                 and c.replace('.', '').isalpha() and c.replace('.', '').isupper()]
        if missing == ['equipe'] and not hint and len(codes) == 2:
            # P2-1318 : deux colonnes « LUC » / « GWP » (une par équipe, P1-904) refusées pour un match saisi avec des noms courts : avant,
            # « fichier d'une seule équipe », faux. Rien n'est deviné : le sigle n'est lu qu'avec le nom complet du club (P2-1317).
            hint = (f" (colonnes « {codes[0]} » et « {codes[1]} » : une par équipe ? un sigle de club n'est lu que si le nom COMPLET "
                    "du club est saisi pour le match (« Lille Université Club » pour LUC) ; sinon déclarer à l'import l'équipe de chaque "
                    "sigle, ou renommer ces colonnes avec les noms d'équipe saisis pour le match)")
        if missing == ['equipe'] and not hint:
            # P2-326 : fichier d'une seule équipe sans colonne equipe : l'équipe peut être déclarée à l'import.
            hint = (" (fichier d'une seule équipe : choisir à l'import l'équipe de ces fichiers, ou le nommer comme "
                    "l'équipe, ex. A.csv)")
        raise ValueError('colonnes obligatoires absentes : ' + ', '.join(missing) + hint)
    fieldnames = list(reader.fieldnames or [])
    read_cols = (set(COLS) - {'note'}) | {'_ecoule', 'goalkeeper', 'gardien'} | set(PART_COLUMNS) | set(SCORE_COLUMNS)
    free_last = bool(fieldnames) and header.get(fieldnames[-1], fieldnames[-1]) not in read_cols
    out = []
    for i, r in enumerate(records):
        n = line_numbers[i]
        if refs and not skip and i < len(refs):
            n = f'{n} ({refs[i]})'
        row, doubled = {}, None
        for k, v in r.items():
            if not k:
                continue
            key, v = header.get(k, k), (v or '').strip()
            if row.get(key) and v and _norm_name(v) != _norm_name(row[key]):
                doubled = doubled or (key, row[key], v)
            if v or key not in row:
                # P1-232 : deux colonnes du même nom (« joueur » et « Joueur », fichiers recollés) : avant, la DERNIÈRE
                # écrasait la première, même vide (bonnet perdu sans le dire). Première valeur non vide gardée ; deux
                # valeurs différentes = ligne rejetée, jamais tranché.
                row[key] = row.get(key) or v
        if not any(row.get(c) for c in COLS):
            continue  # ligne vide
        clean = {c: row.get(c, '') for c in COLS}
        if receiver_only and clean['joueur2'] and _vocab(clean['type'], TYPE_SYNONYMS) != 'passe':
            clean['joueur2'] = ''  # P2-228 : receveuse hors ligne « passe » : jamais prise pour une passeuse décisive
        if drawn_by and not clean['joueur2'] and _vocab(clean['type'], TYPE_SYNONYMS) in ('exclusion', 'penalty_concede', 'faute'):
            extra = (r.get(drawn_by) or '').strip()
            if extra and _assist_flag(extra, False) is None:  # « oui » / « non » ne désignent personne
                clean['joueur2'] = extra
        # P2-1171 : appliquée après la lecture du penalty, seulement sur un type penalty (même règle que la colonne listée)
        taker_col = next((t for t in takers if (r.get(t) or '').strip()), None)
        taker_value = ((r.get(taker_col) or '').strip() if taker_col and _vocab(clean['type'], TYPE_SYNONYMS) in PENALTY_SHOT_TYPES
                       else '')
        passer_on_pass = passer_main and _vocab(clean['type'], TYPE_SYNONYMS) == 'passe'
        if passer_on_pass and clean['joueur2']:
            _passer_on_pass(clean, mains)
        if receiver_extra and _vocab(clean['type'], TYPE_SYNONYMS) == 'passe':
            extra = (r.get(receiver_extra) or '').strip()
            flag = _assist_flag(extra, rx_digit_flags) if rx_flagged and extra else None
            if flag is not None:  # P1-759 : drapeau, jamais une receveuse ; « oui » gardé dans la note, non crédité
                extra = ''
                if flag:
                    clean['note'] = ('receveuse signalée (non notée)' + (' — ' + clean['note'] if clean.get('note')
                                                                        else ''))[:200]
            if extra and not clean['joueur2']:
                clean['joueur2'] = extra
            elif extra and _norm_name(extra) != _norm_name(clean['joueur2']):
                clean['_erreur_colonnes'] = (f"colonnes « {mains['joueur2'].strip()} » et « {receiver_extra.strip()} » "
                                             f"contradictoires pour la receveuse de la passe (« {clean['joueur2'][:20]} » / "
                                             f"« {extra[:20]} ») — à corriger")
        for raw, role in twins.items():
            extra = (r.get(raw) or '').strip()
            if not extra:
                continue
            if not clean[role]:
                clean[role] = extra
            else:
                vocab = TYPE_SYNONYMS if role == 'type' else ISSUE_SYNONYMS
                if _vocab(extra, vocab) != _vocab(clean[role], vocab):
                    clean['_erreur_colonnes'] = (f"colonnes « {mains[role].strip()} » et « {raw.strip()} » "
                                                 f"contradictoires (« {clean[role][:20]} » / « {extra[:20]} ») — à corriger")
        for raw in subtype_raws:
            _apply_subtype(clean, (r.get(raw) or '').strip(), raw.strip())
        if flag_raws:
            probe = {'type': clean['type'], 'situation': clean['situation']}
            problem = _apply_flags({raw: r.get(raw) for raw in flag_raws}, probe, 'situation', flag_raws)
            if problem and not clean.get('_erreur_colonnes'):
                clean['_erreur_colonnes'] = problem + ' — à corriger'
            elif not problem:
                clean['situation'] = probe['situation']
        if outcome_raws and not clean.get('_erreur_colonnes'):
            issue, problem = apply_outcome_flags({raw: r.get(raw) for raw in outcome_raws}, clean['type'], clean['issue'])
            if problem:
                clean['_erreur_colonnes'] = problem + ' — à corriger'
            else:
                clean['issue'] = issue
        if doubled and not clean.get('_erreur_colonnes'):
            clean['_erreur_colonnes'] = (f"deux colonnes « {doubled[0]} » contradictoires (« {doubled[1][:20]} » / "
                                         f"« {doubled[2][:20]} ») — à corriger")
        surplus = [v.strip() for v in (r.get(None) or []) if v and v.strip()]
        if i in cancelled_rows:
            clean['_erreur_colonnes'] = cancelled_rows[i]
        if i in refused_rows:
            clean['_erreur_colonnes'] = refused_rows[i]  # P2-404 : prime sur tout autre motif (cause première)
        if surplus and free_last:
            # Dernière colonne = texte libre (note ou colonne non lue) : le surplus en est la suite (« lob, en extension »),
            # les colonnes statistiques sont à leur place -> rien de décalé ; la note est recomposée.
            if header.get(fieldnames[-1]) == 'note':
                clean['note'] = ', '.join([clean['note'], *surplus]) if clean['note'] else ', '.join(surplus)
            surplus = []
        if surplus and not clean.get('_erreur_colonnes'):
            # P1-229 : plus de valeurs que d'en-têtes (virgule non protégée dans un nom ou une note : « Dupont, M. ») ->
            # les colonnes suivantes sont décalées (l'issue lue dans la colonne situation…). Avant : surplus ignoré sans le
            # dire et la ligne comptée telle quelle. Ligne rejetée et listée, jamais réalignée au hasard.
            clean['_erreur_colonnes'] = (f"{len(surplus)} valeur{'s' if len(surplus) > 1 else ''} de plus que d'en-têtes "
                                         f"(« {surplus[0][:20]} ») : colonnes décalées (séparateur dans un nom ou une "
                                         "note ?) — mettre la valeur entre guillemets")
        if default_period:
            clean['periode'] = default_period
        if default_team:
            clean['equipe'] = default_team
        # P1-152 : unité écrite (« 3,5 m », « 95 s ») retirée pour stocker un CSV canonique ; seule l'unité attendue.
        clean['video_s'] = _video_seconds(clean['video_s']) if _iso_seconds(clean['video_s']) is not None else clean['video_s']
        for key, unit in (('x', 'm'), ('y', 'm'), ('video_s', 's')):
            clean[key] = re.sub(rf'(?<=\d)\s*{unit}\.?$', '', clean[key] or '', flags=re.I)
        clean['video_s'] = _video_seconds(clean['video_s'])
        # P1-148 : « 3,5 » (virgule décimale des tableurs français) dans x / y -> 3.5 ; avant, la ligne entière était
        # rejetée avec un message Python brut (« could not convert string to float »).
        for key in ('x', 'y'):
            if re.fullmatch(r'\s*-?\d+,\d+\s*', clean[key] or ''):
                clean[key] = clean[key].strip().replace(',', '.')
        if clean.get('situation') and (_norm_name(clean['situation']) in NO_PLAYER_WORDS
                                       or set(clean['situation'].strip()) == {'?'}):
            # P2-455 : situation « ? » / « n/a » / « unknown » = non codée (P1-345 : jamais « jeu placé ») ; avant, la
            # ligne était rejetée « situation inconnue » (but perdu du score). « - » reste lu comme une case vide.
            clean['situation'] = NOT_CODED
        if gk_flagged and clean.get('gardienne') and _assist_flag(clean['gardienne'], gk_digit_flags) is not None:
            clean['gardienne'] = ''  # P1-756 : drapeau, jamais une gardienne (arrêt non crédité, jamais deviné)
        if j2_flagged and clean.get('joueur2'):
            assisted = _assist_flag(clean['joueur2'], j2_digit_flags)
            if assisted is not None:  # P1-753 : drapeau, jamais une joueuse ; « oui » gardé dans la note, non crédité
                clean['joueur2'] = ''
                if assisted:
                    mention = ('receveuse signalée (non notée)' if receiver_only
                               else 'passe décisive signalée (passeuse non notée)')
                    clean['note'] = (mention + (' — ' + clean['note'] if clean.get('note') else ''))[:200]
        for key in ('joueur', 'joueur2', 'gardienne', 'nom', 'nom_gardienne', 'x', 'y', 'video_s', 'zone'):  # P1-454 / P2-455
            # P1-453 : case « vide » écrite (« - », « — », « ? », « / », « n/a », « none », « inconnu »…) = joueuse INCONNUE.
            # Avant, « - » / « none » devenaient une joueuse : passe décisive créditée à « none », buteuse « - » dans le
            # tableau des joueuses, but « avec passe décisive » alors qu'aucune n'était codée.
            if clean.get(key) and (_PLACEHOLDER.fullmatch(clean[key]) or _norm_name(clean[key]) in NO_PLAYER_WORDS
                                   or key in ('joueur', 'joueur2', 'gardienne', 'nom') and _norm_name(clean[key]) in TEAM_AS_PLAYER_WORDS):
                clean[key] = ''
        if aliases and not clean['equipe'].strip() and team_in_player(clean['joueur'], aliases):
            # P2-1270 : aucune équipe, case joueuse « LILLE UC #7 » / « Granville 4 » -> équipe + bonnet (avant : ligne refusée).
            clean['equipe'], clean['joueur'], named = team_in_player(clean['joueur'], aliases)
            clean['nom'] = clean['nom'] or named
        elif aliases and clean['equipe'].strip() and team_in_player(clean['joueur'], aliases):
            # P2-1272 : colonne équipe remplie ET équipe répétée dans la case joueuse (« LILLE UC #7 », « Granville 4 ») : avant, nom
            # « LILLE UC » donné à la joueuse 7, joueuse « Granville 4 » distincte du bonnet 4. Même équipe -> bonnet (et nom) ;
            # équipe CONTRAIRE (« Lille 5 » sur une ligne Granville) : action gardée, joueuse non attribuée, dit (jamais tranché).
            side, cap, named = team_in_player(clean['joueur'], aliases)
            own = team_side(clean['equipe'], aliases)
            if own == side:
                clean['joueur'], clean['nom'] = cap, (named if not clean['nom'] or _norm_name(clean['nom']) == _norm_name(clean['joueur']) else clean['nom'])
            elif own in ('A', 'B'):
                mention = f"joueuse « {clean['joueur'][:30]} » d'une autre équipe que la colonne équipe : non attribuée"
                clean['note'] = (mention + (' — ' + clean['note'] if clean.get('note') else ''))[:200]
                clean['joueur'] = ''
        if aliases and clean['equipe'].strip():
            # P2-1272 (suite) : passeuse (même équipe) et gardienne écrites « Lille 3 », « Granville #1 » : avant, joueuse « Lille 3 »
            # à part du bonnet 3, nom « Granville » donné à la gardienne 1. Gardienne attendue : équipe ADVERSE (face au tir), sauf
            # sur une ligne d'arrêt / de but encaissé codée du côté de la gardienne (P2-94 / P2-107) : même équipe. Gardienne d'une
            # équipe inattendue : case laissée telle quelle (lecture d'avant) ; passeuse de l'équipe adverse : non attribuée, dit.
            own = team_side(clean['equipe'], aliases)
            raw_type = _norm_name(clean['type']).rstrip('!. ').replace(' ', '_')
            keeper_row = bool({raw_type, _vocab(clean['type'], TYPE_SYNONYMS)} & (SAVE_TYPES | GOAL_AGAINST_TYPES | PENALTY_SAVE_TYPES))
            found = team_in_player(clean.get('joueur2'), aliases) if own in ('A', 'B') else None
            if found and found[0] == own:
                clean['joueur2'] = f'{found[1]} {found[2]}'.strip()  # nom repris plus bas (P2-237)
            elif found:
                mention = f"passeuse « {clean['joueur2'][:30]} » de l'équipe adverse : non attribuée"
                clean['note'] = (mention + (' — ' + clean['note'] if clean.get('note') else ''))[:200]
                clean['joueur2'] = ''
            found = team_in_player(clean.get('gardienne'), aliases) if own in ('A', 'B') else None
            if found and (found[0] == own) == keeper_row:
                clean['gardienne'] = found[1]
                clean['nom_gardienne'] = clean.get('nom_gardienne') or found[2]
        clean['gardienne'] = clean['gardienne'] or row.get('goalkeeper', '') or row.get('gardien', '')
        # P2-464 : bonnet vide / non relevé (« - », « ? ») mais nom écrit : la joueuse est désignée par son nom, comme
        # dans un fichier sans colonne bonnet (avant : le nom était effacé — buteuse perdue, but compté sans joueuse).
        if not clean['joueur'] and clean['nom']:
            clean['joueur'], clean['nom'] = clean['nom'], ''
        if not clean['gardienne'] and clean['nom_gardienne'] and not _cap_label(clean['nom_gardienne']).isdecimal():
            clean['gardienne'], clean['nom_gardienne'] = clean['nom_gardienne'], ''
        if not clean['nom']:
            clean['nom'] = split_cap_name(clean['joueur'])[1]  # P2-230 : « 7 Dupont » -> nom gardé
        cap_g, name_g = split_cap_name(clean['nom_gardienne'])
        if cap_g.isdecimal() and name_g:
            # P2-770 : colonne « nom gardienne » écrite « (13) Martin » : avant, lue comme un bonnet seul (nom perdu, et un
            # bonnet contradictoire avec la colonne gardienne écarté sans mention). Accord / contradiction : voir P2-767.
            if not clean['gardienne']:
                clean['gardienne'], clean['nom_gardienne'] = cap_g, name_g
        elif _cap_label(clean['nom_gardienne']).isdecimal():
            # deuxième colonne gardienne qui porte un bonnet, pas un nom : ancien repli (bonnet si absent ailleurs)
            _note_cap_clash(clean, _cap_label(clean['gardienne']), _cap_label(clean['nom_gardienne']), 'gardienne')
            clean['gardienne'] = clean['gardienne'] or clean['nom_gardienne']
            clean['nom_gardienne'] = ''
        if not clean['nom_gardienne']:
            clean['nom_gardienne'] = split_cap_name(clean['gardienne'])[1]  # P2-234 : « 1 Martin » -> nom gardé
        if not clean['joueur2'] and j2_name_raw and not passer_on_pass and not (
                receiver_only and _vocab(clean['type'], TYPE_SYNONYMS) != 'passe'):
            # P1-1131 : bonnet de la passeuse vide mais nom écrit (colonnes « assist number » + « assist ») : la passeuse
            # est désignée par son nom, comme la joueuse (P2-464) et la gardienne. Avant : passe décisive perdue sans le dire.
            alone = ' '.join(str(r.get(j2_name_raw) or '').split())
            if (alone and not alone.isdecimal() and not _PLACEHOLDER.fullmatch(alone)
                    and _norm_name(alone) not in NO_PLAYER_WORDS and _norm_name(alone) not in TEAM_AS_PLAYER_WORDS
                    and _assist_flag(alone) is None):
                clean['joueur2'] = alone
        clean['_nom_joueur2'] = split_cap_name(clean['joueur2'])[1]  # P2-237 : passeuse « Durand (4) » -> nom gardé
        named = ' '.join(str(r.get(j2_name_raw) or '').split()) if j2_name_raw and clean['joueur2'] else ''
        if named and not clean['_nom_joueur2'] and not named.isdecimal() and not _PLACEHOLDER.fullmatch(named):
            clean['_nom_joueur2'] = named  # P2-757
        elif named and _cap_label(named).isdecimal() and not split_cap_name(named)[1]:
            _note_cap_clash(clean, _cap_label(clean['joueur2']), _cap_label(named), 'passeuse')
        if (not _two_names(clean['nom']) and _cap_label(clean['nom']).isdecimal() and not split_cap_name(clean['nom'])[1]
                and _cap_label(clean['joueur']).isdecimal()):
            if _note_cap_clash(clean, _cap_label(clean['joueur']), _cap_label(clean['nom']), 'joueuse'):
                clean['nom'] = ''
        for key in ('joueur', 'joueur2', 'gardienne'):
            if (_TWO_CAPS.fullmatch(clean[key] or '') and not re.fullmatch(r'\s*\d{1,2},0+\s*', clean[key])
                    or _two_names(clean[key])):
                # P1-758 : deux bonnets dans une case (« 7/8 », « 7, 8 », « 7 et 8 ») : avant, une joueuse « 7/8 »
                # inventée (buteuse du tableau des joueuses, passe décisive créditée à « 8, 9 »). L'action est gardée
                # (score juste), la case n'est attribuée à personne (jamais tranché) et la note le dit.
                role = {'joueur': 'joueuse', 'joueur2': 'passeuse', 'gardienne': 'gardienne'}[key]
                what = 'deux joueuses' if _two_names(clean[key]) else 'deux bonnets'  # P1-761
                mention = f"{what} « {clean[key][:24]} » : {role} non attribuée"
                clean['note'] = (mention + (' — ' + clean['note'] if clean.get('note') else ''))[:200]
                clean[key] = ''
                clean[{'joueur': 'nom', 'joueur2': '_nom_joueur2', 'gardienne': 'nom_gardienne'}[key]] = ''
                if ignored is not None and mains.get(key):
                    label = f"{mains[key].strip()[:20]} ({'2 noms' if what == 'deux joueuses' else '2 bonnets'} / case)"
                    if label not in ignored:
                        ignored.append(label)
            clean[key] = _cap_label(clean[key])
        for cap_key, name_key, role in (('joueur', 'nom', 'joueuse'), ('gardienne', 'nom_gardienne', 'gardienne'),
                                        ('joueur2', '_nom_joueur2', 'passeuse')):
            name = ' '.join(str(clean.get(name_key) or '').split())
            if not name or not clean.get(cap_key):
                continue
            kept, mention = check_cap_name(clean[cap_key], name, role)
            if kept != name:
                clean[name_key] = kept
            if mention:
                clean['note'] = (mention + (' — ' + clean['note'] if clean.get('note') else ''))[:200]
        if _cap_label(clean['nom']) == clean['joueur'] or clean['nom'] == clean['joueur']:
            clean['nom'] = ''  # colonne « nom » qui répète le bonnet : pas un nom
        if _cap_label(clean['nom_gardienne']) == clean['gardienne'] or clean['nom_gardienne'] == clean['gardienne']:
            clean['nom_gardienne'] = ''
        clean['_partie'] = next((row[k] for k in PART_COLUMNS if row.get(k)), '')
        if from_board:
            clean['_tableau'] = True
        clean['_score'] = next((row[k] for k in SCORE_COLUMNS if row.get(k)), '')
        lettered = _TEAM_LETTER.fullmatch(clean['equipe'] or '')
        # P2-765 : « Équipe A », « Team B », « Eq. A » : avant, ligne rejetée (« ni A / B ni le nom »). Un nom d'équipe
        # saisi pour le match qui s'écrirait ainsi reste prioritaire (traduit plus bas par ``aliases``).
        if lettered and _norm_name(clean['equipe']) not in (aliases or {}):
            clean['equipe'] = lettered.group(1).upper()
        if swapped is not None and not default_team and clean['equipe'].strip().upper() in ('A', 'B'):
            clean['equipe'] = {'A': 'B', 'B': 'A'}[clean['equipe'].strip().upper()]  # P2-385 : inversion déclarée
            pair = _SCORE.match(clean['_score'] or '')
            if pair:
                clean['_score'] = f'{pair.group(2)}-{pair.group(1)}'
            swapped.append(1)
        if aliases and not clean['equipe'].strip():  # P2-367
            clean['equipe'], clean['type'] = _team_in_type(clean['type'], aliases)
        # P2-655 : lieu de la faute lu AVANT la situation entre parenthèses (« Exclusion (Centre) » = « Exclusion - Centre »,
        # lieu en note ; avant, « centre » / « contre-attaque » était posé comme situation de l'exclusion).
        _assist_in_cell(clean)
        clean['type'] = _type_without_brackets(clean['type'])
        clean['type'], place = _exclusion_place(clean['type'])
        clean['type'], clean['situation'] = _type_situation(clean['type'], clean['situation'])
        if place:  # P2-651 : « Centre Exclusion », « Exclusion - Centre », « Field Exclusion » (catégories World Aquatics)
            clean['note'] = (place + (' — ' + clean['note'] if clean['note'] else ''))[:200]
        type_cell, issue_cell = clean['type'], clean['issue']
        cell_conflicts = []
        clean['type'], clean['issue'], clean['situation'] = _type_with_issue(  # P2-362 / P2-364
            clean['type'], clean['issue'], clean['situation'], conflicts=cell_conflicts)
        if (not str(issue_cell or '').strip() and clean['issue'] and clean['type'] != type_cell
                and _vocab(clean['type'], TYPE_SYNONYMS) == 'perte'):
            clean['_raison_case_type'] = True  # P2-650 : raison de la perte lue dans la case type (« Turnover - Steal »)
        raw_type, raw_issue = clean['type'].strip(), clean['issue'].strip()
        clean['_issue_brute'] = raw_issue  # P2-477 : raison écrite (« mauvaise passe ») reprise telle quelle en note
        clean['type'] = _vocab(clean['type'], TYPE_SYNONYMS)
        clean['issue'] = _vocab(clean['issue'], ISSUE_SYNONYMS)
        clean['situation'] = _vocab(clean['situation'], SITUATION_SYNONYMS)
        if clean['situation'] in _AMBIGUOUS_SITUATIONS and not clean.get('_erreur'):  # P2-777 : jamais devinée
            clean['_erreur'] = (f"situation {_AMBIGUOUS_SITUATIONS[clean['situation']]} jamais devinée — écrire la "
                                "situation en toutes lettres (superiorite, inferiorite, penalty…) puis réimporter")
        if clean['type'] == 'perte':  # P2-661 : raison « 30 s » d'une perte toujours lue comme fin_30s
            clean['issue'] = _turnover_shot_clock(type_cell, clean['issue'])
            if clean['issue'] in TURNOVER_DIRECTION_WORDS and not clean.get('_erreur'):  # P1-736
                clean['_erreur'] = (f"perte « {raw_issue or clean['issue']} » : ballon perdu par l'équipe de la ligne ou "
                                    "récupéré par elle ? — coder « perte » sur l'équipe qui perd le ballon, ou "
                                    "« interception » sur celle qui le récupère")
        _binary_issue_variants(clean)  # P2-737
        type_key = _norm_name(raw_type).rstrip('!. ').replace(' ', '_')
        if clean['type'] == 'exclusion' and not clean.get('_erreur'):  # P1-743 : nature dite par la case type
            if type_key in EXCLUSION_PLUS_PENALTY_TYPES:
                clean['_plus_penalty'] = True
            elif type_key in EXCLUSION_DEFINITIVE_TYPES:
                _note_head(clean, 'exclusion définitive')
        if (clean['type'] in ('faute', 'exclusion') and clean['situation'] == 'penalty' and not clean.get('_plus_penalty')
                and not clean.get('_erreur')):
            # P1-746 : faute / exclusion en situation « penalty » (étiquettes JSON « Exclusion, Penalty », colonne
            # situation) : avant, comptée comme simple faute / exclusion, le penalty perdu sans le dire. Même ambiguïté
            # que l'issue « Penalty » (P1-743) : refusée avec la raison.
            clean['_erreur'] = ("exclusion en situation « penalty » : exclusion ET penalty concédé, ou penalty concédé à "
                                "la place ? — coder « exclusion + penalty » (ou deux lignes), ou le type penalty_concede "
                                "seul" if clean['type'] == 'exclusion' else
                                "faute en situation « penalty » : penalty concédé, ou faute ordinaire ? — coder le type "
                                "penalty_concede, ou la faute sans situation penalty")
        if raw_type and not clean['type'] and not _PLACEHOLDER.fullmatch(raw_type) and not clean.get('_erreur'):
            # P3-405 : type écrit en symbole / émoji (« ⚽ », « ✓ ») : avant « type inconnu '' » (valeur effacée du message).
            clean['_erreur'] = (f"type illisible « {raw_type[:20]} » (symbole : écrire l'action en toutes lettres, "
                                "ex. tir, exclusion, perte)")
        if not clean.get('_erreur'):
            _described_shot(clean)  # P0-956 : « But 6m », « But poste 2 », « Tir pivot hors cadre »
        goal_shot = _goal_as_shot_type(clean['type'])
        if goal_shot and clean['issue'] in ('', 'but'):  # P2-402 : « But de loin » = « Tir de loin » + issue but
            clean['type'], clean['issue'] = goal_shot, 'but'
        if clean['type'] in ('tir', *SITUATION_SHOT_TYPES, *PENALTY_SHOT_TYPES, *FAILED_PENALTY_TYPES, *FAILED_SHOT_TYPES):
            # P2-240 (technique de tir exclue : « Lob » + « Réussi » reste refusé, décision P2-188)
            if (clean['issue'] == 'reussie' and _norm_name(clean.get('_issue_brute') or '').rstrip('!. ').replace(' ', '_')
                    in ('complete', 'completed', 'completee', 'complet')):
                # P1-1165 : « Complete » est un mot de PASSE ; sur un tir (colonne décalée ? tir cadré ?) il était compté
                # BUT (but inventé au score). Refusé avec l'issue écrite, jamais deviné.
                clean['issue'] = 'complete'
            clean['issue'] = _qualified_shot_issue(clean['issue'])
            if clean['issue'] and clean['issue'] not in SHOT_ISSUES:  # P2-365
                clean['issue'], clean['situation'] = _issue_with_situation(clean['issue'], clean['situation'])
            if clean['issue'] and clean['issue'] not in SHOT_ISSUES:  # P2-366
                _issue_with_cap(clean)
            if clean['issue'] and clean['issue'] not in SHOT_ISSUES:  # P2-373 / P2-374
                _issue_with_blocker_or_technique(clean)
        if clean['type'] == 'faute' and clean['issue']:
            _foul_kind_from_issue(clean)
        if clean['type'] in FAILED_PENALTY_TYPES and clean['situation'] in ('', 'penalty'):
            # P2-187 : « Penalty raté / manqué » : arrêté, hors cadre, contré ou poteau ? L'issue de la ligne le dit, sinon refus.
            if clean['issue'] in SHOT_ISSUES - {'but'}:
                clean['type'], clean['situation'] = 'tir', 'penalty'
            else:
                clean['_erreur'] = ("penalty raté : arrêté, hors cadre ou poteau ? — préciser l'issue (attendu : arret, "
                                    "hors_cadre, contre, poteau)")
        if clean['type'] in FAILED_SHOT_TYPES:  # P2-396
            if clean['issue'] in SHOT_ISSUES - {'but'}:
                clean['type'] = 'tir'
            else:
                clean['_erreur'] = ("tir raté : arrêté, hors cadre, contré ou poteau ? — préciser l'issue (attendu : "
                                    "arret, hors_cadre, contre, poteau)")
        if clean['type'] in SITUATION_SHOT_TYPES:
            sit = SITUATION_SHOT_TYPES[clean['type']]
            label = clean['type'].replace('_', ' ')
            if clean['situation'] not in ('', sit):
                clean['_erreur'] = (f"« {label} » ({sit}) contredit la situation « {clean['situation']} » — à corriger")
            elif clean['issue'] in SHOT_ISSUES:
                clean['type'], clean['situation'] = 'tir', sit
            else:
                got = f"issue « {clean['issue']} »" if clean['issue'] else 'sans issue'
                if clean['type'] in SITUATION_ONLY_TYPES:
                    clean['_erreur'] = (f"« {label} » {got} : situation de jeu sans action — coder le tir (issue : arret, "
                                        "but, contre, hors_cadre, poteau) ou l'action (perte, possession…) avec cette "
                                        "situation")
                else:
                    clean['_erreur'] = (f"« {label} » {got} — préciser l'issue du tir (attendu : arret, but, contre, "
                                        "hors_cadre, poteau)")
        if clean['type'] in SHOT_TECHNIQUE_TYPES:
            technique = SHOT_TECHNIQUE_TYPES[clean['type']]
            if clean['issue'] in SHOT_ISSUES:
                clean['type'] = 'tir'
                if technique not in (clean['note'] or ''):
                    clean['note'] = (technique + (' — ' + clean['note'] if clean['note'] else ''))[:200]
            else:
                got = f"issue « {clean['issue']} »" if clean['issue'] else 'sans issue'
                clean['_erreur'] = (f"tir ({technique}) {got} — préciser l'issue du tir (attendu : arret, but, contre, "
                                    "hors_cadre, poteau)")
        if clean['type'] in SHOT_ZONE_TYPES:
            zone = SHOT_ZONE_TYPES[clean['type']]
            declared = ' '.join(str(clean.get('zone') or '').split())
            if declared and _norm_name(declared) != _norm_name(zone):
                clean['_erreur'] = (f"tir ({zone}) contredit la zone « {declared[:40]} » — à corriger")
            elif clean['issue'] in SHOT_ISSUES:
                clean['type'], clean['zone'] = 'tir', declared or zone
            else:
                got = f"issue « {clean['issue']} »" if clean['issue'] else 'sans issue'
                clean['_erreur'] = (f"tir ({zone}) {got} — préciser l'issue du tir (attendu : arret, but, contre, "
                                    "hors_cadre, poteau)")
        if clean['type'] in ON_TARGET_TYPES:
            if clean['issue'] in ('but', 'arret'):
                clean['type'] = 'tir'
            else:
                got = f"issue « {clean['issue']} » non cadrée" if clean['issue'] else 'sans issue'
                clean['_erreur'] = (f"tir cadré {got} : but ou arrêt ? — préciser l'issue (attendu : but ou arret)")
        if clean['type'] in COMPOSITE_TYPES:
            c_type, c_issue, c_sit = COMPOSITE_TYPES[clean['type']]
            if clean['issue'] in ('', c_issue) and (not c_sit or clean['situation'] in ('', c_sit)):
                clean['type'], clean['issue'] = c_type, c_issue
                clean['situation'] = clean['situation'] or c_sit
            elif clean['issue'] not in ('', c_issue):  # P2-678 : « Tir - Hors cadre » + « Arrêt » : motif du refus
                cell_conflicts.append(('issue', c_issue, clean['issue']))
            else:
                cell_conflicts.append(('situation', c_sit, clean['situation']))
        # P2-403 : sur un tir de PENALTY, seule la gardienne défend (règlement : aucune défenseuse entre la tireuse et le
        # but) : « sauvé », « stoppé », « repoussé » n'y ont qu'un sens, l'arrêt. Ailleurs, toujours refusés (contré ?).
        if (_qualified_shot_issue(clean['issue']) in PENALTY_KEEPER_ONLY_ISSUES
                and ((clean['type'] in PENALTY_SHOT_TYPES and clean['situation'] in ('', 'penalty'))
                     or (clean['type'] == 'tir' and clean['situation'] == 'penalty'))):
            clean['issue'] = 'arret'
        # P2-88 : « Penalty » + issue de tir (« Goal », « Saved », « Missed ») = tir de penalty. Sans issue de tir, le mot
        # reste ambigu (penalty concédé ? obtenu ?) : rejeté et listé, jamais deviné.
        if (clean['type'] in PENALTY_SHOT_TYPES and clean['issue'] in SHOT_ISSUES
                and clean['situation'] in ('', 'penalty')):
            clean['type'], clean['situation'] = 'tir', 'penalty'
        elif clean['type'] in PENALTY_SHOT_TYPES and clean['issue'] in (
                COMMITTED_ISSUES | DRAWN_ISSUES | {'penalty_obtenu'}) and not clean['joueur2']:
            # P2-130 : « Penalty » + « Concédé / Committed » = penalty concédé par l'équipe de la ligne ; + « Obtenu /
            # Drawn / Won » = penalty obtenu (faute de l'autre équipe, traduite plus bas comme P1-139). Sans ambiguïté.
            clean['type'] = 'penalty_concede'
        elif clean['type'] in PENALTY_SHOT_TYPES and _qualified_shot_issue(clean['issue']) in AMBIGUOUS_SHOT_ISSUES:
            # P2-372 : « Penalty » / « Tir 5m » + « Raté », « Cadré »… : l'issue ne qualifie qu'un tir, c'est donc un tir
            # de penalty (pas la faute concédée / obtenue) dont l'issue reste ambiguë -> refus avec CETTE raison.
            issue = _qualified_shot_issue(clean['issue'])
            clean['_erreur'] = (f"tir de penalty, issue « {issue} » ambiguë ({AMBIGUOUS_SHOT_ISSUES[issue]}) — préciser "
                                "l'issue (attendu : arret, but, contre, hors_cadre, poteau)")
        elif clean['type'] in PENALTY_SHOT_TYPES:
            # P2-130 : avant « type inconnu 'penalty' » alors que le mot est connu : dire pourquoi il est refusé.
            got = f"issue « {clean['issue']} »" if clean['issue'] else 'sans issue'
            clean['_erreur'] = (f"« penalty » {got} : tir de penalty, penalty concédé ou obtenu ? — préciser l'issue du "
                                "tir (attendu : arret, but, contre, hors_cadre, poteau), ou « concede » / « obtenu » pour "
                                "la faute")
            # P2-290 : sans issue, le tir de penalty codé au MÊME instant dans les fichiers importés peut trancher
            # (voir ``_resolve_bare_penalties``) ; sinon la ligne reste rejetée avec ce motif.
            clean['_penalty_nu'] = not clean['issue'] and not clean['joueur2']
        if (taker_value and clean['type'] == 'tir' and clean['situation'] == 'penalty' and not clean.get('_erreur')
                and _assist_flag(taker_value, False) is None and not _PLACEHOLDER.fullmatch(taker_value)):
            _penalty_taker(clean, taker_value, taker_col)
        technique = next((row[k] for k in TECHNIQUE_COLUMNS if row.get(k)), '')[:40]
        if clean['type'] == 'tir' and technique and _norm_name(technique) not in _norm_name(clean['note']):
            clean['note'] = (technique + (' — ' + clean['note'] if clean['note'] else ''))[:200]
        if clean['type'] == 'tir' and not clean.get('_erreur'):
            clean['issue'] = _qualified_shot_issue(clean['issue'])
            if clean['issue'] in AMBIGUOUS_SHOT_ISSUES:
                # P2-130 : « Raté », « Cadré », « Off »… : arrêté ou hors cadre ? but ou arrêt ? jamais deviné, dit clairement.
                clean['_erreur'] = (f"issue de tir « {clean['issue']} » ambiguë ({AMBIGUOUS_SHOT_ISSUES[clean['issue']]}) — "
                                    "préciser l'issue (attendu : arret, but, contre, hors_cadre, poteau)")
            elif clean['issue'] in _BINARY_SHOT_ISSUES:
                # P2-776 : colonne issue en oui / non, 1 / 0 (« marqué ? ») : avant « issue de tir inconnue '0' ».
                clean['_erreur'] = (f"issue de tir « {raw_issue[:20]} » ({_BINARY_SHOT_ISSUES[clean['issue']]}) — "
                                    "préciser l'issue (attendu : arret, but, contre, hors_cadre, poteau)")
            elif not clean['issue'] and raw_issue and not _PLACEHOLDER.fullmatch(raw_issue):
                # P3-405 : issue en symbole (« ✓ », « ✗ ») : avant « issue du tir manquante » alors qu'elle est écrite ;
                # jamais traduite (un ✓ peut vouloir dire but ou tir cadré selon la feuille).
                clean['_erreur'] = (f"issue du tir illisible « {raw_issue[:20]} » (symbole : écrire l'issue en toutes "
                                    "lettres — attendu : arret, but, contre, hors_cadre, poteau)")
            elif not clean['issue']:
                clean['_erreur'] = "issue du tir manquante (attendu : arret, but, contre, hors_cadre, poteau)"
        elif (clean['type'] in ('sprint', 'possession') and not clean.get('_erreur') and raw_issue
              and not _PLACEHOLDER.fullmatch(raw_issue) and not _norm_name(raw_issue)):
            # P1-450 : issue en symbole (« ✗ », « ❌ », « ✓ ») sur un sprint / une possession : vidée sans le dire, un sprint
            # PERDU (« ✗ ») était compté GAGNÉ par l'équipe de la ligne. Jamais traduite (comme le tir, P3-405).
            attendu = ("issue vide ou « gagne » sur la ligne de l'équipe qui GAGNE, « perdu » sur celle qui perd"
                       if clean['type'] == 'sprint' else 'attendu : ' + ', '.join(sorted(POSSESSION_ISSUES)))
            quoi = 'du sprint' if clean['type'] == 'sprint' else 'de la possession'
            clean['_erreur'] = (f"issue {quoi} illisible « {raw_issue[:20]} » (symbole : écrire l'issue en "
                                f"toutes lettres — {attendu})")
        clean['periode'] = _period_label(clean['periode'])
        # Lacune P2-144 : chrono ET temps écoulé en colonnes (JSON aux clés variables selon l'action) : une ligne sans
        # chrono prend son temps écoulé (avant : « chrono invalide ») ; une ligne qui porte les deux garde le chrono.
        if elapsed_only or ('_ecoule' in fields and not clean['chrono'] and row.get('_ecoule')):
            clean['_ecoule'] = _clock_label(row.get('_ecoule', ''))
        clean['chrono'] = _clock_label(clean['chrono'])
        # « 7.30 » / « 7,30 » : m.ss ou minutes décimales ? Lu avant comme 7,3 secondes restantes sans le dire (P2-47).
        clean['_chrono_ambigu'] = bool(re.match(r'^\d{1,2}[.,]\d{2}$', clean['chrono']))
        # P2-1178 : « T.A.B. » (points) en période : avant « periode illisible ».
        if _norm_name(clean['periode']).replace('.', '').strip().replace(' ', '_') in SHOOTOUT_PERIODS:
            clean['periode'], clean['situation'] = SHOOTOUT_PERIOD_NUMBER, SHOOTOUT
            clean['chrono'] = clean['chrono'] or '0:00'  # pas de chrono pendant la séance
        elif ((clean['situation'] == SHOOTOUT
               or _norm_name(clean['situation']).replace('.', '').strip().replace(' ', '_') in SHOOTOUT_PERIODS)
              and not clean['chrono'] and not clean.get('_ecoule')):
            # P2-1178 : séance écrite dans la colonne SITUATION (« Tirs au but », « TAB », « Shootout », « PSO »), période
            # vide (ou « 5 ») et sans chrono : avant « periode manquante » / « chrono manquant », toute la séance rejetée.
            # Même lecture que « TAB » en période (pas de chrono pendant une séance). Avec un chrono écrit : inchangé.
            clean['periode'], clean['situation'] = SHOOTOUT_PERIOD_NUMBER, SHOOTOUT
            clean['chrono'] = '0:00'
        elif clean['situation'] == SHOOTOUT and clean['periode'] == SHOOTOUT_PERIOD_NUMBER:
            # P1-264 : séance écrite « 9 » + situation tirs_au_but (export de l'application) : même règle, pas de chrono.
            clean['chrono'] = clean['chrono'] or '0:00'
        if clean['type'] == 'but' and clean['issue'] not in ('', 'but'):
            # P2-100 : « Goal » + situation écrite dans la colonne issue (« Penalty », « Man up », « 6x5 »…) = but dans cette
            # situation, seulement si la colonne situation est vide ou dit la même chose (sinon ligne rejetée et listée).
            sit = _vocab(clean['issue'], SITUATION_SYNONYMS)
            sit = {'pp': 'superiorite', 'ca': 'contre_attaque', 'pen': 'penalty'}.get(sit, sit)
            if sit in SITUATIONS and clean['situation'] in ('', sit):
                clean['issue'], clean['situation'] = '', sit
        if clean['type'] == 'but' and clean['issue'] in ('', 'but'):
            clean['type'], clean['issue'] = 'tir', 'but'  # « but » codé comme type = tir réussi
        elif clean['type'] == 'but' and not clean.get('_erreur'):
            # P2-148 : « Goal » + issue contradictoire (« Saved », « Missed »…) ou inconnue : avant « type inconnu 'but' »
            # (trompeur : le type est connu). Jamais tranché : un but arrêté n'existe pas, la ligne reste rejetée.
            issue = clean['issue']
            clean['_erreur'] = (f"but codé avec l'issue de tir « {issue} » contradictoire — coder soit un tir d'issue "
                                f"{issue}, soit un but sans issue" if issue in SHOT_ISSUES else
                                f"but codé avec l'issue « {issue} » inconnue — un but n'a pas d'issue (la situation va "
                                f"dans la colonne situation)")
        if clean['equipe'].upper() not in ('A', 'B'):
            clean['equipe'] = ((aliases or {}).get(_norm_name(clean['equipe']))
                               or short_team_name(clean['equipe'], aliases) or team_acronym(clean['equipe'], aliases, prefix=True)
                               or clean['equipe'])
        if (clean['type'] in EARNED_TYPES and clean['equipe'].upper() in ('A', 'B') and not clean['joueur2']
                and not clean['issue']):
            clean['type'] = EARNED_TYPES[clean['type']]
            clean['equipe'] = 'B' if clean['equipe'].upper() == 'A' else 'A'
            clean['joueur'], clean['joueur2'] = '', clean['joueur']
            clean['_nom_role'] = 'joueur2_adverse'
            clean['_obtenue'] = True
        if clean['type'] == 'sprint' and clean['issue'] in _SPRINT_LETTER_ISSUES:
            # P2-782 : sprint codé « W / L » (won / lost) ou « G / P » (gagné / perdu) : avant, refus « coder l'équipe qui
            # GAGNE ». Pour un sprint, chaque lettre n'a qu'une lecture (seulement sur le type sprint).
            clean['issue'] = _SPRINT_LETTER_ISSUES[clean['issue']]
        # P2-132 : « Sprint » + issue « Lost / Perdu » = sprint perdu par l'équipe de la ligne (avant : rejeté).
        lost_sprint = clean['type'] == 'sprint' and clean['issue'] == 'perdu'
        if (clean['type'] in SPRINT_LOST_TYPES and not clean['issue'] or lost_sprint) and clean['equipe'].upper() in ('A', 'B'):
            clean['issue'] = ''
            clean['type'] = 'sprint'
            clean['equipe'] = 'B' if clean['equipe'].upper() == 'A' else 'A'
            clean['note'] = ('sprint perdu par ' + (clean['joueur'] or 'adverse') + (' — ' + clean['note'] if clean['note'] else ''))[:200]
            clean['joueur'] = ''
            clean['_nom_role'] = ''
            clean['_sprint_perdu'] = True
        if clean['type'] in FOUL_TYPES and clean['equipe'].upper() in ('A', 'B'):
            if clean['issue'] in COMMITTED_ISSUES:
                clean['issue'] = ''
            elif clean['issue'] in DRAWN_ISSUES | DRAWN_ISSUE_BY_TYPE[clean['type']]:
                if clean['joueur2']:
                    clean['_erreur'] = (f"{clean['type']} d'issue « {clean['issue']} » (obtenue) avec une provocatrice "
                                        f"({clean['joueur2']}) : impossible de savoir quelle équipe est fautive — coder la "
                                        f"faute sur l'équipe FAUTIVE, provocatrice en joueur2, issue vide")
                else:
                    clean['equipe'] = 'B' if clean['equipe'].upper() == 'A' else 'A'
                    clean['joueur'], clean['joueur2'], clean['issue'] = '', clean['joueur'], ''
                    clean['_nom_role'] = 'joueur2_adverse'
                    clean['_obtenue'] = True
        if clean['type'] in PENALTY_SAVE_TYPES and clean['situation'] in ('', 'penalty'):  # P1-899
            clean['type'], clean['situation'] = 'save', 'penalty'
        keeper_issue = ('arret' if clean['type'] in SAVE_TYPES else 'but' if clean['type'] in GOAL_AGAINST_TYPES else None)
        if (keeper_issue and clean['equipe'].upper() in ('A', 'B') and clean['issue'] in ('', keeper_issue)
                and not clean['joueur2'] and not clean['gardienne']):
            clean['type'], clean['issue'] = 'tir', keeper_issue
            clean['equipe'] = 'B' if clean['equipe'].upper() == 'A' else 'A'
            clean['joueur'], clean['gardienne'] = '', clean['joueur']
            clean['_nom_role'] = 'gardienne_adverse'
            clean['_arret_gardienne'] = True
            if clean['situation'] in ('superiorite', 'inferiorite'):
                what = 'arrêt' if keeper_issue == 'arret' else 'but encaissé'
                shot = 'le tir arrêté' if keeper_issue == 'arret' else 'le but'
                clean['_erreur'] = (f"{what} codé avec une situation de supériorité / infériorité : impossible de savoir si "
                                    f"elle est vue de la gardienne ou de la tireuse — coder {shot} de l'équipe "
                                    f"tireuse (type tir, issue {keeper_issue}, gardienne) avec sa situation")
        if _norm_name(clean.get('gardienne')) in _KEEPER_ROLE_WORDS:
            # P2-779 : « GK » / « Goalie » / « Gardienne » écrit à la place du bonnet de la gardienne : avant, une gardienne
            # nommée « GK » apparaissait à part de la gardienne 1 (deux gardiennes pour un même poste). Rôle, pas une
            # identité : gardienne non notée (arrêt compté à l'équipe), mention gardée en note, jamais devinée.
            role = clean['gardienne'].strip()[:20]
            clean['gardienne'] = ''
            clean['note'] = (f"gardienne non identifiée (« {role} » écrit au lieu du bonnet)"
                             + (' — ' + clean['note'] if clean.get('note') else ''))[:200]
        if clean['type'] in UNCOUNTED_TYPES:
            clean['_erreur'] = UNCOUNTED_TYPES[clean['type']]
        if clean['type'] in EWS_TYPES and not clean['issue']:
            clean['type'] = 'exclusion'
            clean['note'] = ('exclusion avec remplacement' + (' — ' + clean['note'] if clean['note'] else ''))[:200]
        if clean['type'] == 'exclusion' and re.fullmatch(r'(?:20|18)_?(?:s|sec|secs|seconds|secondes)?', clean['issue']):
            clean['issue'] = ''  # P2-131 : « 20s » dans la colonne issue = durée réglementaire, pas une issue
        if clean['type'] in OFFENSIVE_FOUL_TYPES and not clean['issue']:
            extra = f" (provoquée par {clean['joueur2']})" if clean['joueur2'] else ''
            clean['type'], clean['joueur2'] = 'perte', ''
            clean['note'] = ('faute offensive' + extra + (' — ' + clean['note'] if clean['note'] else ''))[:200]
        elif clean['type'] in OFFENSIVE_EXCLUSION_TYPES and not clean['issue']:
            clean['type'] = 'exclusion'
            clean['note'] = ('exclusion offensive' + (' — ' + clean['note'] if clean['note'] else ''))[:200]
        if cell_conflicts and clean['type'] not in TYPE_LABEL and not clean.get('_erreur'):
            # P2-678 : « Tir - Hors cadre » + issue « Arrêt », « Tir 6c5 - But » + « Hors cadre », « Shot - Goal - Counter »
            # + situation « 6c5 » : avant « type inconnu », alors que la ligne est lisible mais contradictoire. Refus motivé,
            # jamais tranché (seulement si le type reste inconnu à la fin de la lecture).
            kind, in_cell, in_column = cell_conflicts[0]
            clean['_erreur'] = (f"case type « {type_cell.strip()[:40]} » ({kind} {in_cell}) contredit la colonne {kind} "
                                f"« {in_column} » — à corriger")
        if clean.get('_erreur_colonnes'):
            clean['_erreur'] = clean.pop('_erreur_colonnes')  # P2-150 : prime sur les autres motifs (cause première)
        if clean.pop('_plus_penalty', False) and clean['type'] == 'exclusion' and not clean.get('_erreur'):
            out.append((n, clean))  # P1-743 : « Exclusion + penalty » : les deux fautes comptées
            clean = dict(clean, type='penalty_concede')
        if clean['type'] in BRUTALITY_TYPES and not clean['issue'] and not clean.get('_erreur'):
            # Ligne refusée (équipe, chrono…) : non dédoublée, sinon motif écrit et ligne comptée deux fois (P2-1412).
            note = ('brutalité' + (' — ' + clean['note'] if clean['note'] else ''))[:200]
            clean['type'], clean['note'] = 'exclusion', note
            out.append((n, clean))
            clean = dict(clean, type='penalty_concede')
        out.append((n, clean))
    return _merge_assists(_merge_saves(out))


_TYPE_WITH_SITUATION = re.compile(r'^(.+?)\s*[(\[]\s*([^()\[\]]+?)\s*[)\]]\s*$')
_TYPE_WITH_COUNTS = re.compile(r'^([A-Za-zÀ-ÿ][^\d]*?)[\s_-]+(\d\s*(?:x|v|vs|c|on|contre|against)\s*\d)\s*$', re.I)
# P2-402 : effectifs écrits AVANT le type (« 6v5 Goal », « 6x5 Shot », « 5v6 Goal ») : boutons d'applis anglophones.
_COUNTS_THEN_TYPE = re.compile(r'^(\d\s*(?:x|v|vs|c|on|contre|against)\s*\d)[\s_-]+([A-Za-zÀ-ÿ][^\d]*?)\s*$', re.I)


_KEEPER_TYPE_DASH_SITUATION = re.compile(r'^(.+?)\s+[-–—]\s+([^-–—]+?)\s*$')
_TYPE_CONNECTOR_END = re.compile(r'[\s_-]+(?:à|a|en|in|at|during|pendant)$', re.I)
_TYPE_CONNECTOR_START = re.compile(r'^(?:à|a|en|in|at|during|pendant)\s+', re.I)
_TYPE_ISSUE_SEPARATORS = re.compile(r'[:/|>()\[\].–—]+')


def _known_type_word(key):
    """Type déjà compris tel quel (vocabulaire de l'appli ou mots reconnus des exports) : jamais redécoupé."""
    from analytics.events import TYPE_LABEL
    return key in TYPE_LABEL or any(key in words for words in (
        COMPOSITE_TYPES, SITUATION_SHOT_TYPES, SHOT_TECHNIQUE_TYPES, SHOT_ZONE_TYPES, ON_TARGET_TYPES, FAILED_PENALTY_TYPES,
        FAILED_SHOT_TYPES, PENALTY_SHOT_TYPES, UNCOUNTED_TYPES, SAVE_TYPES, GOAL_AGAINST_TYPES, ASSIST_TYPES, EWS_TYPES, EARNED_TYPES,
        BRUTALITY_TYPES, OFFENSIVE_FOUL_TYPES, OFFENSIVE_EXCLUSION_TYPES, SPRINT_LOST_TYPES))


_SHOOTOUT_TYPE_WORDS = {'shootout', 'shoot_out', 'penalty_shootout', 'penalty_shoot_out', 'pso', 'tirs_au_but',
                        'tir_au_but', 'tab'}
# P2-672 : mots qui ne font que redire « perte » après le type (« de balle », « of possession », « di palla »).
_TURNOVER_BALL_WORDS = {'balle', 'ballon', 'ball', 'balon', 'palla', 'pelota', 'posesion', 'possession', 'possesso'}
_TYPE_LINK_WORDS = {'en', 'in', 'de', 'di', 'del', 'della', 'al', 'au', 'on', 'sur', 'par', 'from', 'im', 'su', 'da',
                   'dal', 'with', 'con', 'avec', 'the', 'le', 'la', 'el', 'il', 'alla', 'allo'}  # P2-668 : « Tiro alla traversa »


def _zone_after_shot(head, rest, row_issue):
    """P2-656 : ZONE du tir écrite après le tir / le but (« Goal - Outside », « Shot - Outside - Saved », « Goal -
    Perimeter », « Shot (Wing) - Missed ») -> tir de zone (« Outside Shot ») + issue. Seulement une zone déjà connue
    (SHOT_ZONE_TYPES, forme « <zone> shot ») suivie d'une issue de tir connue (ou rien pour un but) ; issue
    contradictoire avec la colonne = None (rien n'est réécrit). Sinon None."""
    for n in range(len(rest), 0, -1):
        words = rest[:n]
        zone = '_'.join(words) + ('' if words[-1] == 'shot' else '_shot')
        # P2-659 : technique aussi (« Goal - Lob », « Shot - Skip - Saved », « Goal - Backhand »)
        if zone not in SHOT_ZONE_TYPES and zone not in SHOT_TECHNIQUE_TYPES:
            continue
        tail = [t for t in rest[n:] if t not in _TYPE_LINK_WORDS]
        found = ''
        if tail:
            found = next((f for f, sit in _issue_situation_words(tail) if f and not sit), '')
            if not found:
                return None
        if head == 'but':
            if found not in ('', 'but'):
                return None
            found = 'but'
        if found and row_issue and row_issue != found:
            return None
        if not found and row_issue and row_issue not in SHOT_ISSUES:
            return None
        return zone, found or row_issue  # sans issue : refus « tir (extérieur) sans issue » de la validation
    return None


# P2-661 : dépassement des 30 s écrit dans la case type ou comme raison de la perte (« Turnover - 30s », « Perte (30 s) »,
# « Pérdida - 30 segundos », « Shot clock violation », « 30 secondes ») : avant, la raison était lue comme fin_30s pour
# certaines écritures (« Turnover (30s) »), gardée en note pour d'autres, perdue pour d'autres encore (« Turnover - 30s »).
_SHOT_CLOCK_RE = re.compile(r'(?:^|_)(?:(?:30|28)_?(?:s|sec|secs|seconds?|secondes?|segundos?|secondi|sekunden)|shot_?clock'
                            r'|possession_?time|temps_de_possession|trenta_secondi|treinta_segundos|posesion_agotada|fin_des_(?:30|28)_?s(?:econdes)?|fin_(?:30|28)_?s)(?:_|$)')


def _turnover_shot_clock(type_cell, issue):
    """Issue d'une PERTE : fin_30s quand la raison (issue) ou, issue vide, la case type ne parle que des 30 s ; sinon
    l'issue est rendue telle quelle (une autre raison écrite n'est jamais remplacée)."""
    issue = str(issue or '')
    if issue == 'fin_30s':
        return issue
    norm = lambda v: _norm_name(_TYPE_ISSUE_SEPARATORS.sub(' ', str(v or ''))).replace(' ', '_')
    if issue.strip() and _SHOT_CLOCK_RE.search(norm(issue)):
        return 'fin_30s'
    if norm(issue) in ('', 'violation', 'violations', 'expired', 'expiry', 'violacion', 'violazione') and \
            _SHOT_CLOCK_RE.search(norm(type_cell)):
        return 'fin_30s'  # « 30 sec violation » : « violation » redit le dépassement
    return issue


def _type_with_issue(type_value, issue, situation='', conflicts=None):
    """P2-362 : tir et issue écrits dans la MÊME case de type (« Shot - Goal », « Shot (Goal) », « Tir : arrêt »,
    « Shot / Saved », « Penalty - Missed ») -> type + issue, seulement si la 1ʳᵉ partie est un tir (ou un penalty) et la
    seconde une issue de tir connue, et si la colonne issue est vide ou dit la même chose. Sinon rien n'est réécrit (la
    ligne garde son type et la validation la rejette, listée).

    P2-364 : la case peut aussi dire la SITUATION (« Shot - Man up » + issue « Goal », « Shot - Goal - Counter »,
    « Tir / 6c5 / but ») ; colonne situation vide ou identique, sinon rien n'est réécrit."""
    raw = str(type_value or '')
    if not raw.strip() or _known_type_word(_vocab(raw, TYPE_SYNONYMS)):
        return type_value, issue, situation
    tokens = _norm_name(_TYPE_ISSUE_SEPARATORS.sub(' ', raw)).replace(' ', '_').split('_')
    row_issue = _issue_head(issue) if issue else ''
    row_sit = _vocab(situation, SITUATION_SYNONYMS) if situation else ''
    for cut in range(1, len(tokens)):
        head = _vocab('_'.join(tokens[:cut]), TYPE_SYNONYMS)
        if head == 'perte' and cut < len(tokens) and not str(issue or '').strip():
            # P2-646 : perte et sa RAISON dans la même case (« Turnover - Bad Pass », « Perte (mauvaise passe) ») ->
            # perte + issue (raison gardée en note, P2-477, ou issue reconnue comme fin_30s). Une situation seule après
            # la perte n'est pas une raison : rien n'est réécrit.
            rest_words = [t for t in tokens[cut:] if t]
            # P2-672 : « Perte de balle (mauvaise passe) », « Pérdida de balón », « Perdita di palla » : le complément
            # « de balle / de posesión » redit l'action, ce n'est pas la raison (avant : note « raison : de balon »).
            # Le mot « balle » n'est retiré qu'après « de / of / di » ou seul (« Perte - Balle tenue » garde sa raison).
            filler = 0
            while filler < len(rest_words) and rest_words[filler] in _TYPE_LINK_WORDS | {'du', 'of'}:
                filler += 1
            if filler < len(rest_words) and rest_words[filler] in _TURNOVER_BALL_WORDS and \
                    (filler or len(rest_words) == 1):
                rest_words = rest_words[filler + 1:]
            if not rest_words:
                return head, '', situation
            if rest_words and not (_vocab('_'.join(rest_words), SITUATION_SYNONYMS) in SITUATIONS):
                return head, ' '.join(rest_words), situation
            continue
        if head in _SHOOTOUT_TYPE_WORDS:
            # P1-647 : « Shootout Goal », « PSO Missed », « Tir au but arrêté » = tir de la séance + issue ; la situation
            # tirs_au_but n'est acceptée qu'avec la période TAB (sinon ligne rejetée par load_events, jamais déplacée).
            rest = [t for t in tokens[cut:] if t not in _TYPE_LINK_WORDS]
            found = next((f for f, sit in _issue_situation_words(rest) if f and not sit), '')
            if found and (not row_issue or row_issue == found) and row_sit in ('', SHOOTOUT):
                return 'tir', found, SHOOTOUT
            continue
        technique_head = head in SHOT_TECHNIQUE_TYPES or head in SHOT_ZONE_TYPES
        if (head in SITUATION_SHOT_TYPES and head not in PENALTY_SHOT_TYPES) or technique_head:
            # P2-646 : tir QUALIFIÉ par sa situation et son issue dans la même case (feuilles de match World Aquatics :
            # « Action Shot Missed », « Centre Shot Saved », « Extra Player Shot - Blocked ») -> type qualifié + issue ;
            # la situation est ensuite posée (et sa contradiction refusée) par la règle P2-189. Issue de tir obligatoire.
            rest = [t for t in tokens[cut:] if t not in _TYPE_LINK_WORDS]
            sit_of_head = SITUATION_SHOT_TYPES.get(head, '')  # technique / poste (« Backhand Shot Saved ») : issue seule
            for found, sit in _issue_situation_words(rest):
                if not found or sit not in ('', sit_of_head):
                    continue
                if row_issue and row_issue != found:
                    if conflicts is not None:
                        conflicts.append(('issue', found, row_issue))  # P2-678 : motif du refus
                    return type_value, issue, situation  # contradiction : jamais tranchée
                return head, found, situation
            ambiguous = _vocab('_'.join(rest), ISSUE_SYNONYMS) if rest else ''
            if ambiguous in _FAILED_SHOT_WORDS and row_issue:
                # P2-676 : « Tir (revers) - Raté » + issue : issue non-but = tir de revers avec cette issue (comme P2-667) ;
                # « But » (contradiction) ou issue ambiguë = refus « tir raté : … préciser l'issue » (avant « type
                # inconnu »), comme « Tir - Raté » + « But » (P2-396). Jamais tranché.
                if row_issue in SHOT_ISSUES - {'but'}:
                    return head, issue, situation
                return 'tir_rate', issue, situation
            if ambiguous in AMBIGUOUS_SHOT_ISSUES and not row_issue:
                # P2-664 : « Tir (revers) - Raté », « Tir de revers raté » : avant « type inconnu », alors que « Tir -
                # Raté » et « Tir (revers) » + issue « Raté » sont refusés AVEC la raison (arrêté ou hors cadre ?). L'issue
                # ambiguë est rendue à sa colonne : la ligne reste refusée, motif dit (jamais devinée).
                return head, ambiguous, situation
            continue
        if head != 'tir' and head != 'but' and head not in PENALTY_SHOT_TYPES:
            continue
        zoned = _zone_after_shot(head, [t for t in tokens[cut:] if t], row_issue)
        if zoned is not None:
            return zoned[0], zoned[1], situation
        # P2-368 : mots de liaison entre les parties (« Gol en superioridad », « Tiro al palo », « Rete in superiorità »).
        rest = [t for t in tokens[cut:] if t not in _TYPE_LINK_WORDS]
        for found, sit in _issue_situation_words(rest):
            if head == 'but':  # « Goal - Counter » : but + situation seulement (une autre issue serait contradictoire)
                if found not in ('', 'but') or not sit:
                    continue
                head, found = 'tir', 'but'
            if (found and row_issue and row_issue != found) or (sit and row_sit and row_sit != sit):
                if conflicts is not None:  # P2-678 : motif du refus (avant : « type inconnu »)
                    conflicts.append(('issue', found, row_issue) if found and row_issue and row_issue != found
                                     else ('situation', sit, row_sit))
                return type_value, issue, situation  # contradiction : jamais tranchée
            if not (found or row_issue in SHOT_ISSUES):
                continue  # situation seule sans issue de tir : rien n'est deviné
            return head, found or issue, sit or situation
        if head == 'tir' and rest:
            # P2-666 : « Shot - Missed or saved », « Tir 6c5 - Raté », « Tir - Raté - CA » : avant « type inconnu ». Issue
            # ambiguë (seule ou avec une situation connue) rendue à sa colonne : refusée ensuite AVEC la raison.
            for amb_words, sit_words in [(rest, [])] + [(rest[c:], rest[:c]) for c in range(1, len(rest))] + \
                    [(rest[:c], rest[c:]) for c in range(1, len(rest))]:
                amb = _vocab('_'.join(amb_words), ISSUE_SYNONYMS)
                sit = _vocab('_'.join(sit_words), SITUATION_SYNONYMS) if sit_words else ''
                if amb in AMBIGUOUS_SHOT_ISSUES and (not sit_words or (sit in SITUATIONS and row_sit in ('', sit))):
                    if not row_issue:
                        return 'tir', amb, sit or situation
                    if amb in _FAILED_SHOT_WORDS and row_issue in SHOT_ISSUES - {'but'}:
                        # P2-667 : « Tir 6c5 - Raté » + issue « Arrêté » = tir arrêté en 6c5, comme « Tir - Raté » +
                        # « Arrêté » (P2-396). Seulement un « raté » (jamais « cadré », « off »…) et une issue non-but.
                        return 'tir', issue, sit or situation
                    if amb in _FAILED_SHOT_WORDS:
                        # P2-676 : « Tir 6c5 - Raté » + « But » (contradiction) ou + « Raté » (issue ambiguë) : avant « type
                        # inconnu » ; désormais le refus motivé de « Tir - Raté » + « But » (P2-396), jamais tranché.
                        return 'tir_rate', issue, sit or situation
                    break
    return type_value, issue, situation


def _issue_with_situation(issue, situation):
    """P2-365 : issue ET situation du tir dans la case issue (« Goal - 6x5 », « Goal / Counter », « Saved (man up) »)
    -> issue + situation, seulement si les deux sont reconnues et que la colonne situation est vide ou identique."""
    tokens = _norm_name(_TYPE_ISSUE_SEPARATORS.sub(' ', issue)).replace(' ', '_').split('_')
    for found, sit in _issue_situation_words(tokens):
        if found and sit and situation in ('', sit):
            return found, sit
    return issue, situation


_SAVED_BY_CAP = re.compile(r'(?:saved|save|arret|arrete|parade|stopped)_(?:by_|par_)?((?:the_)?(?:gk|goalkeeper|goalie|'
                           r'keeper|gardien|gardienne|g)_)?(?:n_|no_|nr_)?#?(\d{1,2})')
GOALKEEPER_CAPS = ('1', '13', '15')  # bonnets réglementaires des gardiennes (World Aquatics : 1 et 13 ; 15 en 15 joueuses)
_GOAL_ASSIST_CAP = re.compile(r'(?:goal|but|scored)_(?:assist|assisted_by|ast|passe_decisive|passe_de|passeuse|pd)_'
                              r'(?:by_|de_)?(?:n_|no_|nr_)?#?(\d{1,2})')


def _issue_with_cap(clean):
    """P2-366 : bonnet de la GARDIENNE (« Saved by 1 », « Saved (GK 1) ») ou de la PASSEUSE (« Goal (assist 5) ») écrit
    dans la case issue -> issue + gardienne / passeuse, seulement si la colonne correspondante est vide ou dit le même
    bonnet. Sinon rien n'est réécrit (issue inconnue, ligne refusée et listée)."""
    key = '_'.join(_norm_name(_TYPE_ISSUE_SEPARATORS.sub(' ', clean['issue'])).split())
    for pattern, issue, column in ((_SAVED_BY_CAP, 'arret', 'gardienne'), (_GOAL_ASSIST_CAP, 'but', 'joueur2')):
        m = pattern.fullmatch(key)
        if not m:
            continue
        cap = m.group(m.lastindex)
        if column == 'gardienne' and not m.group(1) and cap not in GOALKEEPER_CAPS:
            return  # « Saved by 7 » sans « GK » : gardienne ou défenseuse qui contre ? jamais deviné
        if column == 'joueur2' and cap == clean['joueur']:
            return  # passeuse = tireuse : incohérent, jamais réécrit
        if clean[column] in ('', cap):
            clean['issue'], clean[column] = issue, cap
        return


_BLOCKED_BY_CAP = re.compile(r'(?:blocked|block|bloque|bloquee|contre|contree)_(?:by_|par_)?(?:the_|le_|la_)?'
                             r'(?:defender_|defenseur_|defenseuse_|joueur_|joueuse_)?(?:n_?|no_?|nr_?|num_?)?#?\(?(\d{1,2})\)?')


def _issue_with_blocker_or_technique(clean):
    """P2-373 : tir CONTRÉ avec le bonnet de la défenseuse dans la case issue (« Blocked by 7 », « Contré par le 4 »,
    « Blocked (7) ») -> issue « contre », le bonnet (équipe adverse) gardé dans la note, sans l'attribuer à personne
    (aucune colonne de contreuse dans le codage). P2-374 : issue + technique (« But (lob) », « Saved - backhand ») ->
    issue + technique dans la note, comme le type « Lob » + issue (P2-188). Sinon rien n'est réécrit (refus listé)."""
    key = '_'.join(_norm_name(_TYPE_ISSUE_SEPARATORS.sub(' ', clean['issue'])).split())
    m = _BLOCKED_BY_CAP.fullmatch(key)
    if m:
        clean['issue'] = 'contre'
        extra = f'contré par le bonnet {m.group(1)} adverse'
    else:
        # P2-374 : technique = mots de ``SHOT_TECHNIQUE_TYPES`` seulement (« Skip » seul reste non traduit, P2-188).
        words = [w for w in key.replace('-', '_').split('_') if w]
        found = set()
        for cut in range(1, len(words)):
            issue = _qualified_shot_issue(_vocab('_'.join(words[:cut]), ISSUE_SYNONYMS))
            technique = SHOT_TECHNIQUE_TYPES.get('_'.join(words[cut:]))
            if issue in SHOT_ISSUES and technique:
                found.add((issue, technique))
        if len(found) != 1:
            return
        clean['issue'], extra = found.pop()
    if extra not in (clean['note'] or ''):
        clean['note'] = (extra + (' — ' + clean['note'] if clean['note'] else ''))[:200]


def _team_in_type(type_value, aliases):
    """P2-367 : colonne équipe VIDE (ou absente) et nom d'équipe écrit dans la case de type (« Lille Goal », « Shot -
    Nice », « Home: Turnover » si le domicile est déclaré) -> équipe + type, comme les boutons de timeline (P2-135),
    seulement si le début ou la fin de la case est EXACTEMENT le nom d'une des deux équipes du match et que la lecture
    est unique. « A » / « B » seuls ne sont pas lus ici (« A shot » : article anglais ?). Sinon rien n'est réécrit."""
    raw = str(type_value or '')
    if not raw.strip() or _known_type_word(_vocab(raw, TYPE_SYNONYMS)):
        return '', type_value
    words = [w for w in _norm_name(_TYPE_ISSUE_SEPARATORS.sub(' ', raw)).split() if w not in ('-', '/')]
    return split_team_words(words, aliases, letters=False, upper=upper_words(raw)) or ('', type_value)


_TEAM_BARE_CAP = re.compile(r'^(?P<name>.*[^\W\d_])[\s\-–—:]+0*(?P<cap>\d{1,2})$')


def team_side(text, aliases):
    """P2-1270 : 'A' / 'B' si ``text`` désigne une équipe du match (A / B, nom exact, nom de club avec sigle P2-1267) ; None sinon."""
    key = _norm_name(text)
    if key in ('a', 'b'):
        return key.upper()
    return (aliases or {}).get(key) or (short_team_name(key, aliases) if aliases else None) or (
        team_acronym(text, aliases) if aliases else None)  # P2-1315 : « LUC #7 », « GWP 4 »


def team_in_player(value, aliases):
    """P2-1270 : case joueuse / bouton de timeline « LILLE UC #7 », « Granville 4 », « 7 - Lille » -> (côté, bonnet, nom) quand le nom
    désigne une équipe du match ; None sinon. Une case qui est déjà un nom d'équipe entier (« Nice 2 » quand c'est l'équipe
    saisie) n'est pas coupée. Un bonnet nu après le nom (« Granville 4 ») n'est lu que parce que le nom est celui d'une équipe."""
    raw = str(value or '').strip()
    if not raw or not aliases or team_side(raw, aliases):
        return None
    cap, name = split_cap_name(raw)
    bare = _TEAM_BARE_CAP.match(raw) if not name else None
    if bare:
        cap, name = str(int(bare.group('cap'))), bare.group('name')
    if not (name and cap and cap.isdecimal()):
        return None
    side = team_side(name, aliases)
    if side:
        return side, cap, ''
    # « Lille - Dupont (9) », « Dupont #9 Granville WP » : équipe + nom + bonnet -> le nom est gardé (lettres seulement).
    words = [w for w in _norm_name(name).replace(':', ' ').replace('|', ' ').split() if w not in ('-', '–', '—', '/')]
    split = split_team_words(words, aliases, letters=False, upper=upper_words(name))
    if not split or not re.fullmatch(r"[^\W\d_][^\W\d_' .-]*", split[1]):
        return None
    kept = ' '.join(w for w in re.split(r'[\s\-–—:/|]+', name) if _norm_name(w) in split[1].split())
    return split[0], cap, kept or split[1]


def split_team_words(words, aliases, letters=True, upper=frozenset()):
    """P2-135 / P2-367 / P2-1270 : mots « <équipe> <action> » ou « <action> <équipe> » -> (côté, action), si le début ou la fin
    désigne UNE équipe du match : nom exact, « A » / « B » (``letters``), ou nom de club avec sigle (« LILLE UC », « Granville
    WP » : ``short_team_name``, P2-1267). Un nom lu en entier l'emporte sur son seul début / sa seule fin (« LILLE UC Shot » :
    « lille uc » + « shot », pas « lille » + « uc shot » ; « Lille Metropole Shot » pour « Lille – Lille Metropole » : B).
    None si aucune lecture ou plusieurs équipes possibles (jamais deviné). P2-1315 : ``upper`` = mots écrits en MAJUSCULES dans la
    case d'origine (``upper_words``) ; un seul de ces mots peut être le sigle d'un club dont le nom COMPLET est saisi (« LUC Shot »)."""
    def side(part):
        if part in ('a', 'b'):
            return part.upper() if letters else None
        found = (aliases or {}).get(part) or (short_team_name(part, aliases) if aliases else None)
        if not found and aliases and part in upper:
            found = team_acronym(part.upper(), aliases)
        return found

    found = set()
    for cut in range(1, len(words)):
        head, tail = ' '.join(words[:cut]), ' '.join(words[cut:])
        team = side(head)
        if team in ('A', 'B'):
            found.add((team, tail, head))
        team = side(tail)
        if team in ('A', 'B'):
            found.add((team, head, tail))
    found = {f for f in found if not any(len(g[2]) > len(f[2]) and (g[2].startswith(f[2] + ' ') or g[2].endswith(' ' + f[2]))
                                         for g in found)}
    if len(found) != 1:
        return None
    team, action, _ = found.pop()
    return team, action


def _issue_head(issue):
    """Issue de tir annoncée en tête de la case issue (« Goal », « Goal (assist 4) », « Saved by 1 », P2-365 / P2-366) ;
    sinon la valeur normalisée telle quelle."""
    whole = _vocab(issue, ISSUE_SYNONYMS)
    if whole in SHOT_ISSUES:
        return whole
    tokens = _norm_name(_TYPE_ISSUE_SEPARATORS.sub(' ', str(issue))).split()
    for cut in range(len(tokens) - 1, 0, -1):
        head = _vocab(' '.join(tokens[:cut]), ISSUE_SYNONYMS)
        if head in SHOT_ISSUES:
            return head
    return whole


def _issue_situation_words(tokens):
    """Lectures possibles de la fin de la case : issue, situation, ou les deux (dans un ordre ou l'autre)."""
    def as_issue(words):
        found = _vocab('_'.join(words), ISSUE_SYNONYMS)
        return found if found in SHOT_ISSUES else ''

    def as_situation(words):
        found = _vocab('_'.join(words), SITUATION_SYNONYMS)
        return found if found in SITUATIONS else ''
    if as_issue(tokens):
        yield as_issue(tokens), ''
    if as_situation(tokens):
        yield '', as_situation(tokens)
    for cut in range(1, len(tokens)):
        first, second = tokens[:cut], tokens[cut:]
        if as_issue(first) and as_situation(second):
            yield as_issue(first), as_situation(second)
        if as_situation(first) and as_issue(second):
            yield as_issue(second), as_situation(first)


# P2-651 : LIEU de l'exclusion écrit avec elle dans la case type (feuilles World Aquatics : « Centre Exclusion », « Field
# Exclusion », « Exclusion - Centre », « Counterattack Exclusion », « Centre Exclusion Drawn ») : l'exclusion est lue comme
# sans ce mot (commise, ou obtenue si la forme l'est) et le lieu va dans la note — jamais dans la colonne situation (la
# situation d'une exclusion n'est pas celle d'un tir).
_EXCLUSION_PLACES = (('au_centre', 'exclusion au centre'), ('a_la_pointe', 'exclusion à la pointe'),
                     ('en_pointe', 'exclusion à la pointe'), ('pointe', 'exclusion à la pointe'),
                     ('en_contre_attaque', 'exclusion en contre-attaque'), ('contre_attaque', 'exclusion en contre-attaque'),
                     ('centre_forward', 'exclusion au centre'), ('center_forward', 'exclusion au centre'),
                     ('centre', 'exclusion au centre'), ('center', 'exclusion au centre'),
                     ('field', 'exclusion dans le champ'), ('counterattack', 'exclusion en contre-attaque'),
                     ('counter_attack', 'exclusion en contre-attaque'), ('counter', 'exclusion en contre-attaque'))


def _is_exclusion_word(key):
    return bool(key) and (TYPE_SYNONYMS.get(key, key) == 'exclusion' or EARNED_TYPES.get(key) == 'exclusion')


def _type_without_brackets(type_value):
    """P2-660 : complément entre parenthèses qui, sans elles, forme un type DÉJÀ connu (« Sprint (Won) » = « Sprint
    Won », « Steal (Ball) » = « Steal Ball », « Exclusion (Drawn) ») : lu comme ce type. Sinon rien n'est réécrit (les
    règles situation / lieu / issue entre parenthèses s'appliquent ensuite)."""
    raw = str(type_value or '')
    if not re.search(r'[(\[]', raw):
        return type_value
    key = _norm_name(re.sub(r'[()\[\]]+', ' ', raw)).replace(' ', '_').strip('_')
    while '__' in key:
        key = key.replace('__', '_')
    head = _norm_name(re.split(r'[(\[]', raw, maxsplit=1)[0]).replace(' ', '_').strip('_')
    if _vocab(head, TYPE_SYNONYMS) == 'perte':
        return type_value  # « Perte (30 s) », « Turnover (30s) » : raison de la perte lue par P2-646, jamais effacée
    if key and (key in TYPE_SYNONYMS or _known_type_word(key) or _goal_as_shot_type(key)):
        return key  # P2-663 : « But (revers) » = « But revers » (but qualifié, P2-402), comme « But (lob) »
    return type_value


def _is_penalty_foul_word(key):
    """P2-655 : faute de penalty (commise ou obtenue) — jamais « penalty » seul (tir ou faute ? non tranché)."""
    return bool(key) and (TYPE_SYNONYMS.get(key, key) == 'penalty_concede' or EARNED_TYPES.get(key) == 'penalty_concede')


def _exclusion_place(type_value):
    key = _norm_name(_TYPE_ISSUE_SEPARATORS.sub(' ', str(type_value or ''))).replace(' ', '_').strip('_')
    while '__' in key:
        key = key.replace('__', '_')
    if not key or _is_exclusion_word(key) or key in TYPE_SYNONYMS or key in COMPOSITE_TYPES:
        return type_value, ''
    if _is_penalty_foul_word(key):
        return type_value, ''
    for word, label in _EXCLUSION_PLACES:
        for rest in ((key[len(word) + 1:] if key.startswith(word + '_') else ''),
                     (key[:-len(word) - 1] if key.endswith('_' + word) else '')):
            if _is_exclusion_word(rest):
                return rest, label
            if _is_penalty_foul_word(rest):  # P2-655 : « Penalty Foul - Centre », « Centre Penalty Foul »
                return rest, label.replace('exclusion', 'penalty concédé', 1)
    return type_value, ''


def _type_situation(type_value, situation):
    """P2-95 : situation écrite entre parenthèses dans le type (« Goal (6x5) », « Tir [CA] », « Exclusion (power play) »)
    -> type + situation, seulement si la parenthèse est une situation connue et que la colonne situation est vide ou dit
    la même chose ; sinon rien n'est réécrit (la ligne est rejetée et listée comme type inconnu)."""
    m = _TYPE_WITH_SITUATION.match(str(type_value or ''))
    if not m:
        # P2-186 : effectifs écrits à la suite du type, sans parenthèses (« Goal 6x5 », « Shot 5v6 », « But 6c5 ») :
        # même lecture que « Goal (6x5) ». Seulement un rapport d'effectifs explicite (chiffre-x/v/c/on-chiffre).
        m = _TYPE_WITH_COUNTS.match(str(type_value or ''))
        if not m:
            m = _COUNTS_THEN_TYPE.match(str(type_value or ''))
            if not m:
                # P2-654 : arrêt / but encaissé de la gardienne suivi de sa situation après un tiret (« Save - Penalty »,
                # « GK Save - 5m », « Goal Against - Penalty ») : même lecture que « Save (Penalty) ». Limité aux types de
                # la gardienne (« Exclusion - Centre » reste lue par P2-651, « Goal - Drive » par P2-364).
                m = _KEEPER_TYPE_DASH_SITUATION.match(str(type_value or ''))
                if not m or _vocab(m.group(1), TYPE_SYNONYMS) not in (SAVE_TYPES | GOAL_AGAINST_TYPES):
                    return type_value, situation
                head, tail = m.group(1), m.group(2)
            else:
                head, tail = m.group(2), m.group(1)  # P2-402 : « 6v5 Goal » = « Goal 6v5 »
        else:
            head, tail = m.group(1), m.group(2)
    else:
        head, tail = m.group(1), m.group(2)
    if re.match(r'^(?:20|18)\s*(?:s|sec|secs|seconds|secondes|")?$', tail.strip().lower()):
        return head, situation  # P2-104 : « Exclusion (20 sec) » = durée réglementaire de l'exclusion, pas une situation
    # P2-371 : connecteur entre le type et la situation (« Tir à 6 contre 5 », « But en 6c5 », « Goal in 6x5 »,
    # « Tir (en supériorité) ») : même lecture que « Tir 6c5 ». Seul le petit mot est retiré, le reste doit être connu.
    base = _TYPE_CONNECTOR_END.sub('', head) or head
    inner = _vocab(_TYPE_CONNECTOR_START.sub('', tail), SITUATION_SYNONYMS)
    inner = {'ca': 'contre_attaque', 'pen': 'penalty', 'pp': 'superiorite', 'ex': 'superiorite'}.get(inner, inner)
    if inner not in SITUATIONS and inner != SHOOTOUT:
        return type_value, situation
    if situation and _vocab(situation, SITUATION_SYNONYMS) != inner:
        return type_value, situation
    return base, inner


def _goal_as_shot_type(type_value):
    """P2-402 : BUT qualifié par sa zone, sa technique ou sa situation, codé comme TYPE (« But de loin », « But à 2 m »,
    « But en lob », « Lob goal », « Wing goal ») = le tir qualifié correspondant (« Tir de loin »…) avec l'issue but.
    Seulement si la forme « tir » / « shot » est déjà connue (SHOT_ZONE_TYPES, SHOT_TECHNIQUE_TYPES,
    SITUATION_SHOT_TYPES) ; sinon rien (la ligne reste « type inconnu »)."""
    key = str(type_value or '')
    if key in TYPE_SYNONYMS or key in COMPOSITE_TYPES:
        return ''
    candidates = []
    if key.startswith('but_'):
        candidates.append('tir_' + key[4:])
    for prefix in ('gol_', 'rete_'):  # P2-665 : « Gol de vaselina », « Rete di rovescio » = « Tiro de vaselina »…
        if key.startswith(prefix):
            candidates.append('tiro_' + key[len(prefix):])
    if key.endswith('_goal'):
        candidates.append(key[:-5] + '_shot')
    for cand in candidates:
        if cand in SHOT_ZONE_TYPES or cand in SHOT_TECHNIQUE_TYPES or cand in SITUATION_SHOT_TYPES:
            return cand
    return ''


def _instant(row):
    return row.get('chrono') or row.get('_ecoule') or ''


def _merge_saves(out):
    """P2-94 : un arrêt codé sur la ligne de la gardienne complète le tir arrêté déjà présent au même instant
    (même équipe tireuse, période, chrono, sans gardienne) au lieu de compter un second tir."""
    if not any(c.get('_arret_gardienne') for _, c in out):
        return out
    kept = []
    for n, clean in out:
        if clean.pop('_arret_gardienne', False):
            same = [c for _, c in out if c['type'] == 'tir' and c['issue'] == clean['issue'] and c is not clean
                    and not c.get('_arret_gardienne') and c['equipe'].upper() == clean['equipe']
                    and c['periode'] == clean['periode'] and _instant(c) and _instant(c) == _instant(clean)]
            match = next((c for c in same if c['gardienne'] in ('', clean['gardienne'])), None)
            if match is not None:
                match['gardienne'] = clean['gardienne']
                continue
            if same:  # tir arrêté déjà attribué à une AUTRE gardienne au même instant : jamais tranché
                what = ('arrêt', "qu'un tir arrêté") if clean['issue'] == 'arret' else ('but encaissé', "qu'un but")
                clean['_erreur'] = (f"{what[0]} de la gardienne {clean['gardienne']} au même instant {what[1]} "
                                    f"attribué à la gardienne {same[0]['gardienne']} — à vérifier")
            else:
                clean['_de_gardienne'] = True  # P1-140 : le tir peut être dans un autre fichier importé
        kept.append((n, clean))
    return kept


def _merge_assists(out):
    if not any(c['type'] in ASSIST_TYPES for _, c in out):
        return out
    kept = []
    for n, clean in out:
        if clean['type'] not in ASSIST_TYPES:
            kept.append((n, clean))
            continue
        if clean['issue'] or not clean['joueur'] or clean['equipe'].upper() not in ('A', 'B'):
            clean['_erreur'] = "passe décisive : renseigner l'équipe (A/B) et la passeuse, sans issue"
            kept.append((n, clean))
            continue
        goals = [c for _, c in out if c['type'] == 'tir' and c['issue'] == 'but' and c['equipe'].upper() == clean['equipe'].upper()
                 and c['periode'] == clean['periode'] and _instant(c) and _instant(c) == _instant(clean)]
        if any(c['joueur2'] == clean['joueur'] for c in goals):
            continue  # passeuse déjà portée par le but : rien à ajouter, jamais comptée deux fois
        free = [c for c in goals if not c['joueur2'] and c['situation'] != 'penalty' and c['joueur'] != clean['joueur']]
        if len(free) == 1:
            free[0]['joueur2'] = clean['joueur']
            continue
        if not goals:
            # P2-105 : le but peut être dans un AUTRE fichier importé (ex. buts.csv + passes.csv) : rattachement tenté
            # après lecture de tous les fichiers (``_attach_orphan_assists``), mêmes règles, sinon rejet expliqué.
            clean['_passe_orpheline'] = True
            kept.append((n, clean))
            continue
        clean['_erreur'] = ("passe décisive : plusieurs buts possibles au même instant — la mettre en joueur2 du but"
                            if len(free) > 1 else
                            "passe décisive pour un but déjà attribué à une autre passeuse, sur penalty ou de la même joueuse")
        kept.append((n, clean))
    return kept


def merge_csv_files(files, conflicts=None, aliases=None, part_offsets=None, period_s=None, overtime_s=None,
                    scoreboard=None, video_duration_s=None, part_count=None, file_team=None, time_column=None,
                    swapped_files=None, sheet_periods=None, known_names=None, prior_forms=None, forms_out=None,
                    part_spans=None, youtube_links=False):
    """Fusionne un ou plusieurs CSV d'événements (ex. un fichier par période).

    ``prior_forms`` / ``forms_out`` (P2-1072) : formes des feuilles d'un quart qui composent le codage (``{'label': source du codage
    existant, 'keys': {forme: situations écrites ?}, 'complete': toutes ses lignes viennent de telles feuilles}``). ``forms_out`` est rempli
    avec celles de cet import (codage existant compris) ; ``prior_forms`` est celui enregistré avec le codage, en mode « Ajouter ».

    ``sheet_periods`` (P2-798) : {nom de fichier: période} des tableaux de totaux par équipe d'UNE période déclarée,
    importés à côté des actions : leur score est contrôlé contre les buts codés de cette période seulement.

    ``files`` : liste de (nom, contenu bytes|str). Renvoie (texte CSV des seules lignes valides,
    lignes analysées, erreurs détaillées par fichier, nombre de doublons ignorés).
    ``known_names`` (P1-952) : {(équipe, bonnet): nom} d'un effectif importé à côté ; un nom écrit dans les actions prime.
    Une ligne invalide n'est jamais comptée : elle est rejetée et signalée. Une ligne strictement
    identique déjà présente dans un AUTRE fichier (même période, chrono, équipe, joueur, type,
    issue…) est comptée une seule fois, pour qu'un recouvrement entre exports ne double pas les stats.
    Si ``conflicts`` (liste) est fourni, il reçoit les recouvrements partiels entre fichiers : même
    période, chrono, équipe et type mais joueur/issue/situation différents. Ces lignes sont conservées
    (rien n'est inventé ni supprimé) mais signalées comme « à vérifier ».
    ``aliases`` : noms d'équipe acceptés dans la colonne equipe à la place de A/B (``team_aliases``).
    ``part_offsets`` : décalages (s) des parties d'une vidéo assemblée ; une colonne « partie » rend alors
    video_s relatif à sa partie (voir ``_apply_part_offset``). ``part_count`` : nombre de parties vidéo du match,
    calées ou non (liens YouTube) ; une ligne d'une partie existante non calée est gardée sans instant vidéo (P1-317).
    ``video_duration_s`` : durée (s) de la vidéo du match si connue ; un instant vidéo au-delà est retiré (voir
    ``_drop_video_beyond``), l'événement restant compté.
    ``file_team`` ('A'/'B') : équipe DÉCLARÉE par l'utilisateur pour les fichiers sans colonne equipe dont le nom ne
    désigne pas une équipe (P2-326) ; jamais devinée : sans déclaration, le refus « colonnes obligatoires absentes : equipe » reste.
    ``time_column`` : sens DÉCLARÉ d'une colonne « Temps » / « Time » ambiguë (voir ``normalize_time_column``, P2-357) ;
    sans déclaration, le refus « colonnes obligatoires absentes : chrono » reste.
    ``swapped_files`` : noms des fichiers DÉCLARÉS codés avec A / B inversées (P2-385, ex. fichier du staff adverse où
    « A » est son équipe) ; leurs lettres A / B sont inversées avant la fusion. Un nom absent de ``files`` est refusé.
    """
    file_team = normalize_file_team(file_team)
    swap_names = {str(n) for n in (swapped_files or ()) if str(n or '').strip()}
    unknown = swap_names - {str(name or 'fichier') for name, _ in (files or ())}
    if unknown:
        raise ValueError('Fichier(s) à inverser absent(s) de l\'import : ' + ', '.join(sorted(unknown))[:300])
    time_kind = normalize_time_column(time_column)
    readings = None
    if scoreboard:
        from analytics.scoreboard_clock import usable_readings
        readings = usable_readings(scoreboard)
        if not readings:
            readings = _readings_without_clock(scoreboard)  # P2-2314
    if not files:
        raise ValueError('Aucun fichier CSV fourni.')
    if len(files) > MAX_IMPORT_FILES:
        raise ValueError(f'Trop de fichiers (max {MAX_IMPORT_FILES}).')
    from analytics.roster_sheet import read as read_roster
    kept, errors, seen, dup, orphans = [], [], set(), [0], []
    team_sheets = []  # P2-408 : feuilles « Bilan » par équipe (nom, {'A': buts, 'B': buts})
    bare_penalties = []  # P2-290 : lignes « penalty » sans issue, tranchées par le tir de penalty au même instant
    roster = {}  # P2-230 : (équipe, bonnet) -> nom lu dans les fichiers
    forms = {}  # P1-963 : feuille d'un quart -> son en-tête
    slots = {}  # (periode, chrono, equipe, type) -> fichier de la 1re occurrence
    file_times = {}  # P2-1395 : fichier -> [période min, période max, instant vidéo min, max] (lignes sans « partie »)
    video_index = {}  # P1-336/P1-320 : action sans colonnes complémentaires -> [(fichier, ligne gardée, valeurs)]
    for name, raw in files:
        label = str(name or 'fichier')[:80]
        if raw is None or len(raw) > MAX_IMPORT_BYTES:
            errors.append(f'{label} : fichier vide ou trop volumineux (max {MAX_IMPORT_BYTES // 1_000_000} Mo).')
            continue
        rejects, refs, notices = [], None, []
        try:
            if is_timeline_xml(raw):  # export XML d'un outil de découpage vidéo (Sportscode, Nacsport…)
                notices, refs = [], []
                parts = [(label, timeline_to_csv(raw, rejects, aliases, notices, refs=refs))]
                errors.extend(f'{label}, {r}' for r in rejects)
                if conflicts is not None:
                    conflicts.extend(f'{label} : {n}' for n in notices)
            elif is_json_events(raw) and json_timeline_xml(raw) is not None:
                # P2-749 : timeline (instances + étiquettes group / text) exportée en JSON : lue comme la timeline XML
                notices, refs = [], []
                parts = [(label, timeline_to_csv(json_timeline_xml(raw), rejects, aliases, notices, refs=refs))]
                errors.extend(f'{label}, {r}' for r in rejects)
                if conflicts is not None:
                    conflicts.extend(f'{label} : {n}' for n in notices)
            elif is_empty_timeline_xml(raw):  # P3-2071 : timeline exportée sans aucune action
                raise ValueError("aucune action (<instance>) dans ce fichier XML : timeline exportée vide, rien n'est "
                                 "importé de ce fichier (l'exporter après y avoir codé les actions)")
            elif is_json_events(raw):  # export JSON d'un outil de codage (liste d'objets) — P2-140
                refs = []
                parts = [(label, json_to_csv(raw, rejects, refs=refs))]
                errors.extend(f'{label}, {r}' for r in rejects)
            else:
                hidden = []
                parts = workbook_parts(label, raw, time_kind, hidden=hidden)
                # P1-391 : feuilles masquées (listes déroulantes, « Exemple » d'un modèle) non lues — dit, jamais compté.
                errors.extend(f'{label} › {n[:40]} : feuille masquée non lue (listes, exemple…) — l\'afficher dans '
                              f'le classeur pour l\'importer' for n in hidden)
        except ValueError as exc:
            # P1-232 : toutes les actions rejetées -> « aucune action lisible » ; avant, les motifs (valeurs
            # contradictoires…) étaient perdus et le fichier refusé sans dire pourquoi.
            errors.extend(f'{label}, {r}' for r in rejects)
            errors.append(f'{label} : {exc}')
            continue
        file_keys = set()
        swapped = [] if str(name or 'fichier') in swap_names else None
        file_start, file_labels = len(kept), set()  # P1-1533
        for label, text in parts:
            form = _quarter_sheet_form(label, text, time_kind, aliases) if refs is None else ''
            if form:
                forms[label] = form
            try:
                ignored, said = [], []
                name_team, name_period = team_and_period_in_name(label, aliases)
                rows = _file_rows(text, aliases, default_period=period_from_name(label) or name_period,
                                  default_team=team_from_name(label, aliases) or name_team or team_for(file_team, label),
                                  default_type=type_from_name(label), scoreboard=bool(readings) or bool(getattr(readings, 'note', '')) or (readings is not None and BOARD_READER.get() is not None), ignored=ignored,
                                  refs=refs, time_kind=time_kind, swapped=swapped, label=label, period_s=period_s, said=said)
                if said and conflicts is not None:
                    conflicts.extend(f'{label} : {s}' for s in said)
                if ignored and conflicts is not None:
                    conflicts.append(f"{IGNORED_PREFIX} — {label} : " + ', '.join(f'« {c[:40]} »' for c in ignored[:12])
                                     + (f' (+{len(ignored) - 12})' if len(ignored) > 12 else ''))
            except (ValueError, csv.Error) as exc:
                if (len(parts) > 1 or len(files) > 1) and team_goal_sheet(text, aliases) is not None:
                    # P2-408 : contrôle du score ; P2-491 : aussi un FICHIER de totaux par équipe importé à côté des
                    # fichiers d'actions (avant : rejeté « colonnes obligatoires absentes »).
                    goal_sheet = team_goal_sheet(text, aliases)
                    if 'periodes' not in goal_sheet and 'mi_temps' not in goal_sheet:
                        # P2-2455 : forme « 1re mi-temps ; 3 ; 1 » (P2-1206, lue par read_team_sheet) : score par mi-temps
                        # gardé pour le contrôle de chaque mi-temps (P2-2453).
                        from analytics.team_sheet import read_team_sheet
                        read = read_team_sheet(text, aliases) or {}
                        if read.get('mi_temps') and not read.get('periodes'):
                            goal_sheet = {**goal_sheet, 'mi_temps': read['mi_temps']}
                    team_sheets.append((label, goal_sheet))
                elif known_names is not None and len(parts) > 1 and read_roster(label, text, aliases, file_team) is not None:
                    pass  # P1-952 : onglet « Effectif » déjà lu (noms), pas une feuille ignorée
                elif len(parts) > 1:  # feuille annexe d'un classeur (Infos, Effectif…) : dite, pas bloquante
                    gone = re.search(r'colonnes obligatoires absentes : ([a-z_, ]+)$', str(exc))
                    gone = set(gone.group(1).replace(' ', '').split(',')) if gone else set()
                    # P2-492 : feuille « Q1 Nice » sans colonne période : nom non lu, expliqué (rien de déduit).
                    tip = _period_name_hint(label, generic=False) if 'periode' in gone and gone <= {'periode', 'equipe'} else ''
                    if re.search(r'colonnes obligatoires absentes : [a-z_, ]*\bequipe\b', str(exc)):
                        tip += _venue_name_hint(label, aliases)  # P2-2461
                    errors.append(f'{label} : feuille ignorée — {exc}{tip}')
                else:
                    hint = ''
                    missing = re.search(r'colonnes obligatoires absentes : ([a-z_, ]+)', str(exc))
                    missing = set(missing.group(1).replace(' ', '').split(',')) if missing else set()
                    if label.lower().endswith('.xml') and missing and not missing & {'periode', 'chrono'}:
                        # P2-134 : seule l'équipe (ou le type) manque : la consigne « Period / Clock » était trompeuse.
                        hint = (" — export XML : ajouter un groupe de libellés « Team » (équipe) dans la timeline, ou "
                                "nommer les boutons « <équipe> <action> » avec les noms d'équipe saisis pour le match "
                                "(« Lyon Shot »), ou un fichier par équipe nommé comme elle (Lyon.xml)"
                                if missing == {'equipe'} else
                                " — export XML : ajouter un groupe de libellés « Action » (type d'action) dans la timeline")
                    elif label.lower().endswith('.xml') and 'periode' in missing and any(
                            n.startswith(UNUSED_MARKERS) for n in notices):
                        hint = ' — ' + next(n for n in notices if n.startswith(UNUSED_MARKERS))  # P2-692
                    elif label.lower().endswith('.xml') and 'colonnes obligatoires' in str(exc):
                        hint = (" — export XML : ajouter des groupes de libellés « Period » et « Clock » (chrono restant "
                                "au tableau) dans la timeline, ou un fichier par période nommé Q1.xml, Q2.xml…, ou lancer "
                                "d'abord l'analyse vidéo du match (lecture du tableau) ; la période et le chrono ne sont "
                                "jamais déduits du temps vidéo par calcul (le chrono s'arrête à chaque sifflet)")
                    elif 'periode' in missing and missing <= {'periode', 'equipe'} and not hint and '(' not in str(exc):
                        hint = _period_name_hint(label, generic=missing == {'periode'})
                    if 'equipe' in missing:
                        hint += _venue_name_hint(label, aliases)  # P2-2461
                    errors.append(f'{label} : {exc}{hint}')
                continue
            rows = list(rows)
            _relative_to_named_part(label, name, rows, part_spans, conflicts)  # P2-1394
            file_labels.add(label)
            _note_file_times(file_times, str(name or 'fichier')[:80], rows)  # P2-1395
            _collect_names(label, rows, roster, conflicts)
            hint = _integer_minutes_hint(label, rows, period_s)
            if hint and conflicts is not None:
                conflicts.append(hint)
            hint = _rising_clock_hint(label, rows)
            if hint and conflicts is not None:
                conflicts.append(hint)
            hint = _part_shift_hint(label, rows, readings, part_offsets)  # P2-2162
            if hint and conflicts is not None:
                conflicts.append(hint)
            _merge_rows(label, rows, errors, conflicts, part_offsets, period_s, overtime_s, seen, file_keys, slots,
                        kept, dup, readings, orphans, part_count=part_count, video_index=video_index,
                        bare_penalties=bare_penalties)
        seen |= file_keys
        if _drop_reimported_file(str(name or 'fichier')[:80], file_labels, kept, file_start, dup, conflicts, video_index):
            continue
        _drop_refilmed_twins(kept, file_start, dup, conflicts, video_index)  # P1-1541
        if swapped is not None and not swapped and conflicts is not None:
            conflicts.append(f"{str(name or 'fichier')[:80]} : inversion A / B demandée mais aucune ligne n'y porte la "
                             "lettre A ou B dans la colonne équipe (noms d'équipe, domicile / extérieur ou équipe du nom "
                             "de fichier : déjà attribués) — rien n'a été inversé")
    if max(len(part_spans or []), len(part_offsets or []), part_count or 0) > 1:
        _part_relative_hint(file_times, conflicts, youtube_links=youtube_links)  # P2-1395 / P2-1396
    for key, known in (known_names or {}).items():
        roster.setdefault(key, known)
    _attach_orphan_assists(orphans, kept, errors, conflicts)
    _resolve_bare_penalties(bare_penalties, kept, errors, conflicts, period_s, overtime_s)
    _merge_cross_file_saves(kept, conflicts)
    _merge_drawn_fouls(kept, conflicts)
    _merge_lost_sprints(kept, conflicts)
    _flag_near_duplicates(kept, conflicts)
    _drop_video_beyond(kept, video_duration_s, conflicts)
    _mark_uncoded_situations(kept, conflicts, forms, prior=prior_forms, out=forms_out)
    _flag_unused_issues(kept, conflicts)
    _flag_swapped_teams(kept, conflicts)
    if conflicts is not None:
        conflicts.extend(score_column_conflicts(kept))
        conflicts.extend(team_sheet_conflicts(team_sheets, kept, sheet_periods))
    _join_name_only_players(kept, roster, conflicts)
    for row in kept:
        team = str(row.get('equipe', '')).upper()
        row['nom'] = roster.get((team, row.get('joueur', '')), '') if row.get('joueur') else ''
        # P2-234 : gardienne = équipe ADVERSE de la tireuse
        keeper_team = {'A': 'B', 'B': 'A'}.get(team)
        row['nom_gardienne'] = (roster.get((keeper_team, row.get('gardienne', '')), '')
                                if row.get('gardienne') and keeper_team else '')
        # P2-237 : passeuse d'un tir / receveuse d'une passe (même équipe) ; P2-1080 : auteure d'une exclusion / d'un penalty provoqués (équipe
        # adverse). Avant, une joueuse seulement « provoqueuse » restait sans le nom de l'effectif importé à côté.
        mate_team = (team if row.get('type') in ('tir', 'passe')
                     else keeper_team if row.get('type') in ('exclusion', 'penalty_concede') else None)
        row['nom_joueur2'] = (roster.get((mate_team, row.get('joueur2', '')), '')
                              if row.get('joueur2') and mate_team else '')
    text = rows_to_csv(kept)
    parsed, _ = load_events(text, period_s=period_s or PERIOD_S, overtime_s=overtime_s)
    return text, parsed, errors, dup[0]


# P3-726 : refus de la fusion qui demandent de DÉCLARER le sens d'une colonne de temps (« Temps » / « Time » seule, ou
# « Min » + « Sec ») ; les mêmes phrases que les refus de `_file_rows`, pour ne signaler que ce que l'import refuserait.
TIME_QUESTION_MARKERS = ("le sens de la colonne « Temps »", "choisir à l'import le sens du temps")


def files_needing_time_column(files):
    """P3-726 : noms des fichiers que l'import REFUSERAIT faute de sens déclaré pour leur colonne de temps.

    Pré-lecture avant l'envoi du formulaire (pour ouvrir le réglage « Temps » au bon moment) : la fusion réelle
    (``merge_csv_files``, sans sens déclaré) est exécutée et seuls ses refus « choisir le sens » sont repris ; rien n'est
    deviné ni enregistré. ``files`` : liste de (nom, contenu bytes|str)."""
    return import_questions(files)['temps']


# P3-727 : refus « fichier d'une seule équipe » (aucune colonne équipe) : l'équipe des fichiers est à déclarer.
# P2-730 : même refus pour une feuille de totaux par joueuse (`box_score.parse_files`, autre tournure).
TEAM_QUESTION_MARKERS = ("choisir à l'import l'équipe de ces fichiers", "choisir l'équipe de ces fichiers à l'import")
# P2-730 : colonne équipe « Home / Away » ou « Blanc / Bleu » sans réglage « Notre équipe » (`venue_hint`).
VENUE_QUESTION_MARKERS = ("(champ « Notre équipe »)",)


# P2-1319 : sigles lus dans les refus P2-1311 (colonne équipe « LUC ») et P2-1318 (colonnes « LUC ; GWP »).
_ACRONYM_REFUSALS = re.compile(r"équipe « ([A-Z. ]{2,12}) » : ni A / B ni le nom d'une des deux équipes saisies pour le match — si c'est le sigle"
                               r"|colonnes « ([A-Z.]{2,12}) » et « ([A-Z.]{2,12}) » : une par équipe")


def _box_sheets_for_questions(name, raw, aliases=None):
    """P2-730 : feuilles de totaux par joueuse d'un fichier, comme le tri de l'import (`_split_box_scores`) ->
    ([(nom, texte)], le fichier va-t-il AUSSI à la fusion d'actions)."""
    from analytics import box_score, journal_layout, player_file
    from analytics.xlsx_import import is_workbook, xlsx_sheets
    try:
        if is_workbook(raw):
            sheets = [(n, t) for n, t in xlsx_sheets(raw) if t.replace(',', '').strip()]
            sheets = [(n, player_file.as_box(n if len(sheets) > 1 else name, t, aliases) or t) for n, t in sheets]
            boxes = [(f"{name} › {n}" if len(sheets) > 1 else name, t) for n, t in sheets if box_score.is_box_score(t)]
            return boxes, len(boxes) < len(sheets)
        text = _decode(raw) if isinstance(raw, (bytes, bytearray)) else str(raw or '')
        text = player_file.as_box(name, text, aliases) or text
        if journal_layout.marks_to_actions(text):  # P1-931 : croix, pas des totaux
            return [], True
    except ValueError:
        return [], True
    return ([(name, text)], False) if box_score.is_box_score(text) else ([], True)


def _box_rows(sheets, aliases, timed=False):
    from analytics import box_score
    try:
        rows, errors = box_score.parse_files(sheets, aliases or {}, timed=timed)
    except ValueError as exc:
        return 0, [f"{sheets[0][0]} : {exc}"]
    return len(rows), errors


def import_questions(files, aliases=None, check_team=False, time_column=None, acronyms=False):
    """P3-726 / P3-727 : réglages d'import à DÉCLARER pour que la fusion accepte les fichiers, lus sur ses refus réels.

    P2-1319 : avec ``acronyms``, clé ``'sigle'`` en plus = sigles de club refusés (« LUC ») dont l'équipe peut être déclarée
    (remplie seulement avec ``check_team``).
    Renvoie ``{'temps': [noms], 'equipe': [noms], 'domicile': [noms]}`` : fichiers refusés faute de sens de la colonne de temps, et (si
    ``check_team``, c.-à-d. noms des deux équipes connus et passés dans ``aliases``) faute d'équipe déclarée. Sans les noms
    d'équipe, la question d'équipe n'est jamais posée (un fichier nommé comme l'équipe serait signalé à tort).
    P3-729 : ``time_column`` = sens déjà choisi dans le formulaire ; la fusion le reçoit comme l'import (le refus
    « équipe » d'un fichier n'apparaît qu'une fois sa colonne de temps comprise).
    P2-730 : ``'domicile'`` = fichiers dont la colonne équipe dit « Home / Away » ou « Blanc / Bleu » sans réglage
    « Notre équipe » (refus `venue_hint`, posé même sans les noms d'équipe) ; feuilles de totaux par joueuse lues par
    ``box_score.parse_files`` comme à l'import (question d'équipe et de domicile)."""
    out = {'temps': [], 'equipe': [], 'domicile': [], **({'sigle': []} if acronyms else {})}
    events, errors, box_venue = [], [], set()
    several = len(files or ()) > 1
    for name, raw in files or ():
        sheets, to_merge = _box_sheets_for_questions(str(name or 'fichier'), raw, aliases)
        if to_merge:
            events.append((name, raw))
        if sheets:
            timed = several or len(sheets) > 1  # P0-953 : « Granville Q1 », « Granville MT2 » : l'équipe est dans le nom
            kept, box_errors = _box_rows(sheets, aliases, timed)
            errors.extend(box_errors)
            # « Home / Away » d'une feuille de totaux : refus sans `venue_hint` -> essai des réglages déclarables
            # (jamais retenus : seule la question est posée).
            if any(_box_rows(sheets, {**(aliases or {}), **team_aliases('', '', venue)}, timed)[0] > kept
                   for venue in VENUES):
                box_venue.add(str(name or 'fichier')[:80])
    try:
        if events:
            from analytics import untimed_journal  # P0-926 : journal sans temps : mêmes questions (équipe, domicile)
            events = (untimed_journal.with_clock(events, aliases) or (events,))[0]
            _, _, merge_errors, _ = merge_csv_files(events, aliases=aliases, time_column=time_column)
            errors.extend(merge_errors)
    except ValueError:
        pass
    if check_team and acronyms:  # P2-1319 : sigles refusés (« LUC », colonnes « LUC ; GWP ») : leur équipe peut être déclarée
        for err in errors:
            for code in (c for found in _ACRONYM_REFUSALS.findall(err) for c in found if c):
                if _acronym_code(code) and code not in out['sigle']:
                    out['sigle'].append(code)
    checks = ([('temps', TIME_QUESTION_MARKERS)] + ([('equipe', TEAM_QUESTION_MARKERS)] if check_team else [])
              + [('domicile', VENUE_QUESTION_MARKERS)])
    for name, _ in files or ():
        label = str(name or 'fichier')[:80]
        own = [err for err in errors if err.startswith((label + ' ', label + ','))]
        for key, markers in checks:
            if any(m in err for err in own for m in markers) or (key == 'domicile' and label in box_venue):
                out[key].extend(_sheet_labels(label, own, markers) if key == 'equipe' else [str(name or 'fichier')])
    return out


def _sheet_labels(label, own, markers):
    """P2-1221 : classeur Excel à plusieurs onglets sans colonne équipe (« Feuil1 » = notre équipe, « Feuil2 » =
    l'adversaire) : la question d'équipe est posée ONGLET par onglet (« classeur.xlsx › Feuil1 »), comme fichier par
    fichier (P2-1220) ; l'import lit déjà ces déclarations (`team_for`). Refus sans onglet nommé : le classeur entier."""
    sheets = []
    for err in own:
        if not any(m in err for m in markers) or not err.startswith(label + ' › '):
            continue
        sheet = re.split(r' : | \(|, ', err[len(label) + 3:], maxsplit=1)[0].strip()
        if sheet and f'{label} › {sheet}' not in sheets:
            sheets.append(f'{label} › {sheet}')
    return sheets if len(sheets) >= 2 else [label]


# P2-732 : même joueuse dans deux feuilles de totaux avec des valeurs différentes (`box_score.parse_files`) : la ligne
# de la 2e feuille est ignorée à l'import — feuilles d'une période chacune, sans période déclarée ?
BOX_CLASH_MARKER = "avec des valeurs différentes"


def box_sheets_needing_period(files, aliases=None, declared=None):
    """P2-732 : noms des fichiers de feuilles de totaux PAR JOUEUSE, sans période déclarée (``declared`` : {nom: période}),
    dont les lignes se contredisent d'un fichier à l'autre (même joueuse, même colonne, valeurs différentes) : l'import
    ignorerait ces lignes. Même tri et même lecture que l'import (``_box_sheets_for_questions``, ``box_score.parse_files``)
    ; rien n'est additionné ni choisi : seule la question de la période est posée. Moins de 2 fichiers : rien."""
    from analytics.bundle import half_pairs
    declared = declared or {}
    named = []
    halves = half_pairs([str(name or 'fichier') for name, _ in files or ()]) if not declared else {}
    for name, raw in files or ():
        label = str(name or 'fichier')
        if label in declared or label in halves:
            continue
        sheets, _ = _box_sheets_for_questions(label, raw, aliases)
        if sheets:
            named.append((label, sheets))
    if len(named) < 2:
        return []
    timed = [label for label, _ in named if ' › ' not in label and all(team_and_period_in_name(label, aliases))]
    if len(timed) > 1:  # P0-953 : « Granville_Q1.csv », « Cherbourg_Q1.csv »… : une feuille par équipe et par quart
        return timed
    _, errors = _box_rows([sheet for _, sheets in named for sheet in sheets], aliases)
    if not any(BOX_CLASH_MARKER in err for err in errors):
        return []
    return [label for label, _ in named]


# P3-451 : types dont l'issue est lue par les statistiques (tir, passe, duel, relance, possession, sprint : contrôlée par
# load_events). Sur les autres (exclusion, faute, perte, interception, contre…), une issue écrite n'est utilisée nulle
# part : l'action est comptée, l'issue seulement affichée. Avant, « exclusion,perte » passait sans un mot.
ISSUE_TYPES = frozenset({'tir', 'passe', 'duel', 'relance', 'possession', 'sprint'})
# P2-477 : codes d'issue reconnus (tous types) ; une issue hors de cette liste sur un type sans issue est une raison écrite.
_KNOWN_ISSUE_CODES = frozenset({'but', 'arret', 'hors_cadre', 'contre', 'poteau', 'tir_rate', 'perte', 'exclusion_obtenue',
                                'penalty_obtenu', 'fin_30s', 'fin_periode', 'reussie', 'ratee', 'gagne', 'perdu',
                                'ordinaire', 'exclusion', 'penalty', 'obtenue'}) | frozenset(ISSUE_SYNONYMS.values())


def _flag_unused_issues(kept, conflicts):
    """P3-451 : issue non vide sur un type sans issue -> avertissement groupé (jamais de rejet : l'action reste comptée)."""
    _issue_reasons_as_note(kept)
    if conflicts is None:
        return
    # « réussie » / « gagné » sur un contre ou une interception redisent l'action : pas d'avertissement.
    # P2-653 : « fin_30s » sur une perte (« Turnover - shot clock », « perte,fin_30s ») = la raison de la perte (temps de
    # possession écoulé), pas une colonne décalée : pas d'avertissement.
    odd = [r for r in kept if str(r.get('issue') or '').strip().lower() not in ('', 'reussie', 'gagne')
           and str(r.get('type') or '').strip().lower() not in ISSUE_TYPES
           and not (str(r.get('type') or '').strip().lower() == 'perte'
                    and str(r.get('issue') or '').strip().lower() == 'fin_30s')]
    if not odd:
        return
    shown = '; '.join(f"{str(r.get('_src') or '').rstrip(' :') or 'ligne ?'} {r.get('type')} « {str(r.get('issue'))[:30]} »"
                      for r in odd[:5])
    more = f" (+{len(odd) - 5})" if len(odd) > 5 else ''
    n = len(odd)
    conflicts.append(f"issue non utilisée : {n} action{'s' if n > 1 else ''} d'un type sans issue ({shown}{more}) — "
                     "l'action est comptée, l'issue n'entre dans aucune statistique : à vérifier (type ou colonne décalée ?)")


def _issue_reasons_as_note(kept):
    """P2-477 : sur un type sans issue (perte, faute déjà interprétée, interception…), une issue de PLUSIEURS mots qui
    n'est aucun code connu (« mauvaise passe », « ballon perdu (marcher) ») est la raison de l'action notée par
    l'export : reprise telle qu'écrite dans la note (« raison : … ») et retirée de l'issue — plus d'avertissement
    « issue non utilisée » pour elle. Un seul mot (« perte » sur une exclusion, « but » sur une interception) reste
    signalé : colonne peut-être décalée."""
    for r in kept:
        typ = str(r.get('type') or '').strip().lower()
        issue = str(r.get('issue') or '').strip().lower()
        raw = str(r.get('_issue_brute') or '').strip()
        from_type_cell = r.pop('_raison_case_type', False)
        if from_type_cell and typ == 'perte' and issue == 'perte':
            r['issue'] = ''  # P2-650 : « Turnover - Lost Ball » : la raison redit l'action
            continue
        if not issue or typ in ISSUE_TYPES or issue in _KNOWN_ISSUE_CODES:
            continue
        words = [w for w in re.split(r'[\s_]+', raw or issue.replace('_', ' ')) if re.search(r'[^\W\d_]', w)]
        if len(words) < 2 and not from_type_cell:
            # P2-650 : un seul mot reste signalé (colonne issue peut-être décalée) SAUF s'il vient de la case type
            # (« Turnover - Contrafault », « 30 sec violation ») : c'est alors la raison écrite par la feuille.
            continue
        reason = 'raison : ' + (raw or issue.replace('_', ' '))
        note = str(r.get('note') or '').strip()
        if reason.lower() not in note.lower():
            # ajoutée APRÈS une note existante : « brutalité » / « exclusion avec remplacement » doivent rester en tête
            # (lues par events.personal_foul_out / consistency, P1-239).
            r['note'] = ((note + ' — ' + reason) if note else reason)[:200]
        r['issue'] = ''


def _quarter_sheet_form(label, text, time_kind=None, aliases=None):
    """P1-963 : en-tête d'une feuille d'UN quart ou d'une mi-temps (d'après son nom), sans colonne situation ; '' sinon. Même en-tête = même feuille découpée.

    P1-1070 : « Granville Q1.csv » … « Cherbourg Q4.csv » (une feuille par équipe ET par quart, P1-919) : la période n'était pas lue faute des vrais
    noms d'équipe (``aliases``), le quart d'une équipe sans contre-attaque devenait « situation non codée » alors que ses autres quarts en codent. La forme
    d'une seule équipe ne devient codée que par une autre feuille de la MÊME équipe (``_mark_uncoded_situations``) : un fichier par équipe sans
    situation reste « non codé » (P1-345), qu'il soit entier, en mi-temps ou en quarts."""
    from analytics.bundle import half_of
    name_period = team_and_period_in_name(label, aliases)[1] if aliases else None
    if not (period_from_name(label) or name_period or team_and_period_in_name(label, {'\x00': 'A'})[1] or half_of(label)[0]):
        return ''
    lines = text.lstrip('\ufeff').splitlines()
    head = lines[_header_line(text, time_kind)] if lines else ''
    try:
        cells = [c.strip().lower() for c in next(csv.reader([head], delimiter=sniff_delimiter(head)), []) if c.strip()]
    except csv.Error:
        return ''
    fields = _header_map(cells, time_kind).values()
    # P2-1071 : mêmes colonnes dans un autre ordre ou sous un synonyme (« Quart » / « Période », « Bonnet » / « N° ») = même feuille découpée.
    return '' if len(cells) < 3 or 'situation' in fields else '|'.join(sorted(fields))


def _mark_uncoded_situations(kept, conflicts, forms=None, prior=None, out=None):
    """P1-345 : tirs d'une source qui ne code AUCUNE situation (colonne absente ou toujours vide), alors qu'une autre
    source du même import en code : situation « non codée », pas « jeu placé » (valeur par défaut d'une cellule vide).
    Avant : fichier P1-P2 avec situations + fichier P3-P4 sans -> tous les tirs de P3-P4 comptés « Jeu placé (6c6) »
    (tableau par situation gonflé, buts listés en jeu placé). Aucune source ne code de situation : rien ne change
    (situations non mesurées dans tout le rapport, P1-315).

    P1-963 : ``forms`` {source: en-tête} des feuilles d'un quart. « Q1.csv » … « Q4.csv » aux mêmes colonnes, situation écrite dans l'action (« But CA ») :
    c'est UNE feuille découpée ; un quart sans contre-attaque ne rend pas ses tirs « non codés ». Avant, le même match donnait d'autres chiffres selon
    qu'il était importé en un fichier ou en quatre.

    P2-1072 : quarts importés un par un (« Ajouter ») : ``prior`` = formes enregistrées avec le codage existant. Un quart sans situation ajouté à un
    codage dont un quart de même forme en écrit est codé (et l'inverse : le codage existant, fait seulement de feuilles de formes désormais codées,
    n'a plus ses tirs « non codés »). Avant, le même match donnait d'autres chiffres selon qu'on importait ses quarts ensemble ou un par un. Sans forme
    enregistrée (ou codage modifié depuis) : rien de supposé, comportement P1-345. ``out`` reçoit les formes du codage obtenu."""
    source = lambda r: str(r.get('_src', '')).rsplit(', ligne', 1)[0]
    forms = forms or {}
    prior = prior or {}
    prior_label, prior_keys = prior.get('label'), dict(prior.get('keys') or {})
    prior_complete = bool(prior.get('complete')) and bool(prior_keys)
    # P1-1070 : feuille d'une seule équipe (« Granville Q1.csv », « Cherbourg MT2.csv », onglet Q2 de « Granville.xlsx ») : sa forme porte l'équipe,
    # pour qu'un quart de Cherbourg ne devienne pas « codé » par les contre-attaques de Granville (fichier par équipe : P1-345).
    sides = collections.defaultdict(set)
    for r in kept if forms else ():
        sides[source(r)].add(str(r.get('equipe') or ''))
    form = lambda r: forms.get(source(r)) and forms[source(r)] + ('#' + next(iter(sides[source(r)])) if len(sides[source(r)]) == 1 else '')
    told = {form(r) for r in kept if not r.get('_sit_open') and forms.get(source(r))
            and str(r.get('situation') or '').strip().lower() not in ('', SHOOTOUT, 'penalty')} if forms else set()
    told |= {k for k, v in prior_keys.items() if v}

    def prior_told(r):  # ligne du codage existant : toutes les formes dont elle peut venir (même équipe ou deux équipes) sont codées
        keys = [k for k in prior_keys if '#' not in k or k.endswith('#' + str(r.get('equipe') or ''))]
        return bool(keys) and all(k in told for k in keys)
    for r in kept if told else ():
        if r.get('_sit_open') and (form(r) in told or (prior_complete and source(r) == prior_label and prior_told(r))):
            r['_sit_open'] = False
        elif (prior_complete and source(r) == prior_label and str(r.get('situation') or '').strip().lower() == NOT_CODED
              and prior_told(r) and not any(prior_keys[k] for k in prior_keys if '#' not in k or k.endswith('#' + str(r.get('equipe') or '')))):
            # « non codée » posé par un import précédent (ses feuilles n'écrivaient aucune situation) : leur forme est maintenant codée.
            r['situation'] = ''
    if out is not None:
        keys = {k: k in told for k in prior_keys}
        keys.update({form(r): form(r) in told for r in kept if forms.get(source(r))})
        out.clear()
        out.update(keys=keys, complete=bool(kept) and all(
            forms.get(source(r)) or (prior_complete and source(r) == prior_label) for r in kept))
    open_rows = [r for r in kept if r.pop('_sit_open', False)]
    coded = any(str(r.get('situation') or '').strip().lower() not in ('', SHOOTOUT, 'penalty') for r in kept
                if r.get('_tir') or str(r.get('type', '')).lower() == 'possession')
    marked = [r for r in open_rows if not str(r.get('situation') or '').strip()]
    if not coded or not marked:
        return
    for r in marked:
        r['situation'] = NOT_CODED
    if conflicts is not None:
        # P1-346 : possessions d'une telle source aussi (avant : « jeu placé », contre-attaques comptées comme mesurées).
        n_shots = sum(1 for r in marked if r.get('_tir'))
        n_poss = len(marked) - n_shots
        what = ' et '.join(x for x in (f"{n_shots} tir{'s' if n_shots > 1 else ''}" if n_shots else '',
                                         f"{n_poss} possession{'s' if n_poss > 1 else ''}" if n_poss else '') if x)
        sources = sorted({str(r.get('_src', '')).split(', ligne')[0] for r in marked} - {''})
        conflicts.append(f"situation : {what} sans situation codée "
                         f"({', '.join(sources[:4])}{'…' if len(sources) > 4 else ''}) alors qu'une autre source en code "
                         "— comptés « situation non codée » (pas « jeu placé »)")


# P2-230 : nom de la joueuse (colonne « Nom » / « Name », « Player » à côté d'une colonne bonnet, ou « 7 Dupont ») :
# avant, toujours « colonne non lue » (P1-54 : le bonnet l'emporte) et le rapport ne montrait que « #7 ». Le nom est
# rattaché au bonnet ET à l'équipe ; deux noms différents pour le même bonnet = le premier gardé, l'écart signalé.
def _collect_names(label, rows, roster, conflicts):
    for _, row in rows:
        role = row.pop('_nom_role', 'joueur')
        name = ' '.join(str(row.get('nom') or '').split())[:60]
        team = str(row.get('equipe') or '').upper()
        if team not in ('A', 'B') or row.get('_erreur'):
            row.pop('_nom_joueur2', None)
            continue
        other = 'B' if team == 'A' else 'A'
        # P2-234 : nom de la gardienne (colonne « gardienne » « 1 Martin » ou « Nom gardienne ») : équipe adverse du tir.
        keeper_name = ' '.join(str(row.get('nom_gardienne') or '').split())[:60]
        if keeper_name and row.get('gardienne'):
            _register_name(label, roster, conflicts, other, row['gardienne'], keeper_name)
        # P2-237 : passeuse décisive d'un tir / receveuse d'une passe = même équipe (seuls cas sans ambiguïté d'équipe).
        mate_name = ' '.join(str(row.pop('_nom_joueur2', '') or '').split())[:60]
        if mate_name and row.get('joueur2') and row.get('type') in ('tir', 'passe') and role == 'joueur':
            _register_name(label, roster, conflicts, team, row['joueur2'], mate_name)
        if not name or not role:
            continue
        if role in ('gardienne_adverse', 'joueur2_adverse'):  # ligne retournée : la joueuse est de l'AUTRE équipe
            cap, team = row.get(role.split('_')[0], ''), other
        else:
            cap = row.get(role, '')
        if cap:
            _register_name(label, roster, conflicts, team, cap, name)


def _name_only_fields(row):
    """(champ, équipe) des joueuses d'un événement : tireuse / auteure, gardienne adverse, 2e joueuse (passeuse de la
    même équipe, ou joueuse adverse pour une exclusion / un penalty provoqués)."""
    other = {'A': 'B', 'B': 'A'}
    team = str(row.get('equipe', '')).upper()
    if team not in other:
        return ()
    mate_team = (team if row.get('type') in ('tir', 'passe')
                 else other[team] if row.get('type') in ('exclusion', 'penalty_concede') else None)
    return (('joueur', team), ('gardienne', other[team]), ('joueur2', mate_team))


def _unify_name_only_spellings(kept, roster, conflicts):
    """P2-471 : une joueuse sans bonnet écrite « Marie Dupont » dans un fichier et « DUPONT Marie » (ou « Dupont,
    Marie ») dans un autre : avant, deux lignes au tableau des joueuses, ses statistiques coupées en deux. Les écritures
    d'un même nom (mêmes mots, ordre / casse / ponctuation de liste ignorés) sont réunies sous la PREMIÈRE rencontrée ;
    chaque réunion est listée « à vérifier ». Aucune initiale n'est devinée (« Dupont M. » reste à part)."""
    first, merged = {}, {}
    for row in kept:
        for field, side in _name_only_fields(row):
            player = str(row.get(field) or '').strip()
            if not side or not player or any(ch.isdecimal() for ch in player) or (side, player) in roster:
                continue
            key = (side, person_key(player))
            if not key[1]:
                continue
            canon = first.setdefault(key, player)
            if canon != player:
                row[field] = canon
                merged.setdefault((side, canon), set()).add(player)
    if conflicts is None:
        return
    for (side, canon), others in sorted(merged.items()):
        spelled = ', '.join(f'« {o[:40]} »' for o in sorted(others))
        conflicts.append(f"{spelled} (équipe {side}, nom sans bonnet) réuni avec « {canon[:40]} » — mêmes mots dans un "
                         "autre ordre ou une autre casse, une seule joueuse, à vérifier")


# P2-771 : « Dupont 7 » (nom PUIS nombre, sans marque « # » / parenthèses) : nombre = bonnet ? âge ? rang ? Jamais deviné
# seul (P1-153). Avant : joueuse « Dupont 7 » comptée à part de « 7 Dupont » sans aucune mention (buts éclatés).
# P2-787 : « Dupont-7 », « Dupont/7 » (séparateur collé) traités pareil : avant, joueuse à part SANS aucune mention.
_NAME_NUMBER = re.compile(r'^(?P<name>[^\W\d_][\w\'’ .-]*?)(?:\s+|\s*[-–/]\s*)0*(?P<cap>\d{1,2})$')


def _join_name_number_players(kept, roster, conflicts):
    """P2-771 : « Dupont 7 » relié au bonnet 7 SEULEMENT si le bonnet 7 de la même équipe porte le nom « Dupont »
    ailleurs dans l'import ; sinon compté à part, signalé « à vérifier » (rien n'est deviné)."""
    other = {'A': 'B', 'B': 'A'}
    joined, unread = {}, set()
    for row in kept:
        team = str(row.get('equipe', '')).upper()
        if team not in other:
            continue
        mate_team = (team if row.get('type') in ('tir', 'passe')
                     else other[team] if row.get('type') in ('exclusion', 'penalty_concede') else None)
        for field, side in (('joueur', team), ('gardienne', other[team]), ('joueur2', mate_team)):
            player = str(row.get(field) or '').strip()
            m = _NAME_NUMBER.match(player) if side else None
            if not m or (side, player) in roster:
                continue
            cap = str(int(m.group('cap')))
            known = roster.get((side, cap))
            if 1 <= int(cap) <= 15 and known and person_key(known) == person_key(m.group('name')):
                row[field] = cap
                joined[(side, player)] = cap
            else:
                unread.add((side, player, cap))
    if conflicts is None:
        return
    for (side, player), cap in sorted(joined.items()):
        conflicts.append(f"« {player[:40]} » (équipe {side}) relié au bonnet {cap}, qui porte ce nom ailleurs dans "
                         "l'import — une seule joueuse, à vérifier")
    for side, player, cap in sorted(unread):
        conflicts.append(f"« {player[:40]} » (équipe {side}) : nom suivi d'un nombre sans marque — bonnet {cap} ? "
                         "Non deviné, compté comme une joueuse à part, à vérifier (écrire « #" + cap + " » ou "
                         "« (" + cap + ") » pour le bonnet)")


def _join_name_only_players(kept, roster, conflicts):
    """P1-470 : une joueuse désignée par son NOM seul dans un fichier (journal sans bonnet, P1-153 / P2-464) et par bonnet
    + même nom dans un autre : avant, deux lignes dans le tableau des joueuses (« Dupont » 1 but, « #7 Dupont » 1 tir),
    ses statistiques coupées en deux. Le nom est relié au bonnet quand UN SEUL bonnet de l'équipe porte ce nom (sinon
    rien n'est deviné, signalé) ; chaque rapprochement est listé « à vérifier »."""
    _unify_name_only_spellings(kept, roster, conflicts)
    _join_name_number_players(kept, roster, conflicts)
    by_name = {}
    for (team, cap), name in roster.items():
        if name and any(ch.isdecimal() for ch in str(cap)):
            by_name.setdefault((team, person_key(name)), set()).add(cap)
    if not by_name:
        return
    joined, ambiguous = {}, set()
    other = {'A': 'B', 'B': 'A'}
    for row in kept:
        team = str(row.get('equipe', '')).upper()
        if team not in other:
            continue
        mate_team = (team if row.get('type') in ('tir', 'passe')
                     else other[team] if row.get('type') in ('exclusion', 'penalty_concede') else None)
        for field, side in (('joueur', team), ('gardienne', other[team]), ('joueur2', mate_team)):
            player = str(row.get(field) or '').strip()
            if not side or not player or any(ch.isdecimal() for ch in player) or (side, player) in roster:
                continue
            caps = by_name.get((side, person_key(player)))
            if not caps:
                continue
            if len(caps) > 1:
                ambiguous.add((side, player, tuple(sorted(caps, key=lambda c: (len(c), c)))))
                continue
            cap = next(iter(caps))
            row[field] = cap
            joined[(side, player)] = cap
    if conflicts is None:
        return
    for (side, player), cap in sorted(joined.items()):
        conflicts.append(f"« {player[:40]} » (équipe {side}, nom sans bonnet dans un fichier) relié au bonnet {cap} "
                         "qui porte ce nom dans un autre fichier — une seule joueuse, à vérifier")
    for side, player, caps in sorted(ambiguous):
        conflicts.append(f"« {player[:40]} » (équipe {side}, nom sans bonnet) : nom porté par plusieurs bonnets "
                         f"({', '.join(caps)}) — non relié, compté à part, à vérifier")


def _register_name(label, roster, conflicts, team, cap, name):
    known = roster.setdefault((team, cap), name)
    if person_key(known) != person_key(name) and conflicts is not None:
        message = f"{label} : bonnet {cap} (équipe {team}) nommé « {known} » puis « {name} » — premier nom gardé, à vérifier"
        if message not in conflicts:
            conflicts.append(message)


def _integer_minutes_hint(label, rows, period_s=None):
    """P1-265 : chronos tous entiers et ≤ durée de période en minutes (« 7 », « 5 », « 2 ») = probablement des MINUTES.

    Ils restent lus comme des secondes restantes (format documenté, jamais converti d'office) : tous les événements
    tomberaient alors dans les 8 dernières secondes de chaque période (frise, temps forts, possessions faussés) sans
    que rien ne le dise. Renvoie un avertissement « à vérifier » (≥ 3 lignes, ≥ 2 valeurs distinctes), sinon None."""
    limit = int((period_s or PERIOD_S) // 60)
    # P2-357 : même contrôle pour un fichier en temps ÉCOULÉ (colonne « temps_ecoule » ou « Temps » déclarée écoulée).
    elapsed = any(not str(r.get('chrono') or '').strip() and str(r.get('_ecoule') or '').strip() for _, r in rows)
    vals = [str(r.get('chrono') or r.get('_ecoule') or '').strip() for _, r in rows
            if r.get('situation') != SHOOTOUT and str(r.get('chrono') or r.get('_ecoule') or '').strip()]
    if len(vals) < 3 or len(set(vals)) < 2:
        return None
    if not all(re.fullmatch(r'\d{1,2}', v) and int(v) <= limit for v in vals):
        return None
    if elapsed:
        return (f"{label} : tous les temps écoulés sont des nombres entiers entre 0 et {limit} — lus comme des "
                f"SECONDES écoulées (tous les événements dans les {limit} premières secondes de leur période). S'il "
                f"s'agit de minutes, écrire m:ss (ex. 1:00 ou 1:30) et réimporter ; rien n'a été converti.")
    return (f"{label} : tous les chronos sont des nombres entiers entre 0 et {limit} — lus comme des SECONDES "
            f"restantes (tous les événements dans les {limit} dernières secondes de leur période). S'il s'agit de "
            f"minutes, écrire m:ss (ex. 7:00 ou 7:30) et réimporter ; rien n'a été converti.")


RISING_CLOCK_MIN_PAIRS = 6
RISING_CLOCK_SHARE = 0.85


def _part_shift_hint(label, rows, readings, part_offsets, min_rows=2):
    """P2-2162 (sonde 656 `sonde_un_fichier_pause.py --reimport-after-parts --position 1 --sans-chrono --dater`) : journal à
    temps vidéo (période sans chrono, daté au tableau) codé sur UN fichier du match, importé alors qu'une partie a été
    placée AVANT lui dans la vidéo assemblée : ses instants sont décalés de la durée de cette partie. Les lignes dont la
    période ne concorde pas sont refusées (« période 2 du fichier ≠ période 1 lue au tableau ») et, pire, une ligne dont la
    période concorde par hasard est datée au mauvais moment, sans un mot. Si, décalés du début d'une autre partie de la
    vidéo, TOUS les instants des lignes à dater (≥ ``min_rows``) tombaient dans la période écrite dans le fichier alors que
    sans décalage au moins une ne concorde pas : avertissement « à vérifier ». Rien n'est décalé d'office."""
    from analytics.scoreboard_clock import clock_at, _fr
    try:
        offsets = [float(o) for o in part_offsets or []]
    except (TypeError, ValueError):
        return None
    if len(offsets) < 2 or not readings:
        return None
    pts = []
    for _, r in rows:
        if not r.get('_tableau') or r.get('_erreur') or (r.get('_partie') or '').strip():
            continue
        given = str(r.get('periode') or '').strip()
        try:
            video = float(str(r.get('video_s') or '').strip().replace(',', '.'))
        except ValueError:
            continue
        if given.isdigit():
            pts.append((video, int(given)))
    if len(pts) < min_rows:
        return None

    def _fits(shift):
        for video, given in pts:
            period, _, reason = clock_at(str(round(video + shift, 3)), readings)
            if reason or period != given:
                return False
        return True
    if _fits(0.0):
        return None
    for k, start in enumerate(offsets[1:], 2):
        if start > 0 and _fits(start):
            return (f"{label} : les instants vidéo de ce journal semblent comptés depuis le début de la partie {k} de la "
                    f"vidéo du match (qui commence à {_fr(start)} s), pas depuis le début de la vidéo entière : décalées de "
                    f"{_fr(start)} s, les {len(pts)} lignes à dater tombent toutes dans la période écrite dans le fichier, "
                    f"alors que sans décalage certaines sont refusées et les autres peuvent être datées au mauvais moment — "
                    f"journal codé sur ce fichier seul ? Le réexporter avec une colonne « partie » (n° {k}) ou avec les "
                    f"instants de la vidéo entière ; rien n'est décalé d'office (à vérifier).")
    return None


def _rising_clock_hint(label, rows):
    """P1-389 : colonne « chrono » (temps RESTANT au tableau) qui AUGMENTE d'une ligne à l'autre dans chaque période d'un
    fichier rangé dans l'ordre du match = probablement un temps ÉCOULÉ nommé « chrono » (« Clock », « Time » déclaré
    restant…). Lu comme restant, chaque période est jouée À L'ENVERS : déroulé du score, temps en tête, buts de fin de
    période, suites d'exclusion et de temps mort, contre-attaques faussés, sans rien dire. Jamais converti d'office
    (un fichier trié par période puis chrono croissant est aussi possible) : avertissement « à vérifier ».

    Lignes considérées : chrono lu (pas un temps écoulé, pas la séance de tirs au but), période entière. Fichier rangé
    dans l'ordre du match : périodes jamais décroissantes d'une ligne à l'autre, et instants vidéo (s'il y en a) jamais
    décroissants. Il faut ≥ RISING_CLOCK_MIN_PAIRS paires consécutives de même période à chronos différents, dont
    ≥ RISING_CLOCK_SHARE croissantes ; sinon None."""
    from analytics.events import parse_clock
    seq = []
    for _, r in rows:
        if r.get('_erreur') or r.get('_erreur_colonnes') or r.get('situation') == SHOOTOUT:
            continue
        raw = str(r.get('chrono') or '').strip()
        sign = 1
        if not raw:
            # Temps ÉCOULÉ (colonne « temps_ecoule » ou « Temps » déclarée écoulée) qui DIMINUE : chrono restant mal
            # nommé, même défaut dans l'autre sens (valeur négée : le même contrôle « croissant » s'applique).
            raw, sign = str(r.get('_ecoule') or '').strip(), -1
        if not raw:
            continue
        try:
            period = int(float(str(r.get('periode') or '').strip().replace(',', '.')))
            clock = parse_clock(raw)
        except (TypeError, ValueError, OverflowError):  # P1-582 : période « 1e309 » / « inf » -> erreur 500 de l'import
            continue
        if clock is None:
            continue
        try:
            video = float(str(r.get('video_s') or '').strip().replace(',', '.'))
        except ValueError:
            video = None
        seq.append((period, sign * clock, video, sign))
    if len(seq) < RISING_CLOCK_MIN_PAIRS + 1:
        return None
    if any(b[0] < a[0] for a, b in zip(seq, seq[1:])):
        return None  # périodes non rangées dans l'ordre du match : l'ordre des lignes ne dit rien du temps
    if len({x[3] for x in seq}) > 1:
        return None  # chronos restants et temps écoulés mêlés dans le fichier : pas de sens unique à contrôler
    elapsed_file = seq[0][3] < 0
    videos = [x[2] for x in seq if x[2] is not None]
    if any(b < a for a, b in zip(videos, videos[1:])):
        return None  # fichier non rangé par instant vidéo croissant
    pairs = [(a, b) for a, b in zip(seq, seq[1:]) if a[0] == b[0] and a[1] != b[1]]
    if len(pairs) < RISING_CLOCK_MIN_PAIRS:
        return None
    rising = sum(1 for a, b in pairs if b[1] > a[1])
    if rising < RISING_CLOCK_SHARE * len(pairs):
        return None
    periods = sorted({a[0] for a, _ in pairs})
    from analytics.events import period_label
    where = ', '.join(period_label(p) for p in periods[:6]) + ('…' if len(periods) > 6 else '')
    proof = " et les instants vidéo avancent dans le même sens" if len(videos) >= 2 else ""
    if elapsed_file:
        return (f"{label} : les temps écoulés DIMINUENT d'une ligne à l'autre ({rising} fois sur {len(pairs)}, {where})"
                f"{proof} — le temps écoulé augmente pendant la période : s'il s'agit du temps RESTANT au tableau, "
                "chaque période est rangée à l'envers (déroulé du score, temps en tête, fins de période faux). Renommer "
                "alors la colonne « chrono » (ou choisir « temps restant » à l'import de la colonne « Temps ») et "
                "réimporter ; rien n'a été converti.")
    return (f"{label} : les chronos AUGMENTENT d'une ligne à l'autre ({rising} fois sur {len(pairs)}, {where}){proof} — "
            "le chrono est lu comme le temps RESTANT au tableau (il diminue pendant la période) : s'il s'agit du temps "
            "ÉCOULÉ, chaque période est rangée à l'envers (déroulé du score, temps en tête, fins de période faux). "
            "Renommer alors la colonne « temps_ecoule » (ou choisir « temps écoulé » à l'import de la colonne « Temps ») "
            "et réimporter ; rien n'a été converti.")


VIDEO_END_TOLERANCE_S = 2.0


def _fmt_video(seconds):
    seconds = int(seconds)
    h, rest = divmod(seconds, 3600)
    return f"{h}:{rest // 60:02d}:{rest % 60:02d}" if h else f"{rest // 60}:{rest % 60:02d}"


# P1-587 : plafond absolu d'un instant vidéo quand la durée de la vidéo du match est inconnue (aucun match filmé ne dure
# 24 h) : « 1e300 », des millisecondes ou un horodatage collés dans video_s donnaient un lien « ▶ » et un instant de
# 300 chiffres dans le rapport et la chronologie.
MAX_VIDEO_S = 24 * 3600


def _drop_video_beyond(kept, duration, conflicts=None, limit=5):
    """P1-225 : instant vidéo au-delà de la fin de la vidéo du match (mauvaise vidéo, partie oubliée, décalage) :
    le lien « ▶ » mènerait dans le vide. L'instant est retiré (l'événement, daté par période/chrono, reste compté) et
    chaque retrait est signalé « à vérifier » — aucun instant n'est deviné. Durée inconnue : seul un instant au-delà de
    24 h (P1-587, impossible pour un match) est retiré ; les autres ne sont pas touchés."""
    try:
        duration = float(duration)
    except (TypeError, ValueError):
        duration = None
    known = duration is not None and math.isfinite(duration) and duration > 0
    ceiling = duration + VIDEO_END_TOLERANCE_S if known else MAX_VIDEO_S
    dropped = []
    for r in kept:
        raw = str(r.get('video_s') or '').strip()
        if not raw:
            continue
        try:
            value = float(raw)
        except ValueError:
            continue
        if value > ceiling:
            r['video_s'] = ''
            dropped.append((r, value))
    end = (f"au-delà de la fin de la vidéo du match ({_fmt_video(duration)})" if known
           else "au-delà de 24 h (aucune vidéo de match n'est aussi longue : millisecondes ?)")
    if conflicts is not None:
        for r, value in dropped[:limit]:
            shown = _fmt_video(value) if value <= 10 * MAX_VIDEO_S else f"« {str(value)[:20]} s »"
            conflicts.append(f"instant vidéo P{r.get('periode')} {r.get('chrono')} {r.get('type')} : {shown} "
                             f"{end} — lien vidéo retiré, événement gardé : vidéo, partie ou décalage à vérifier")
        if len(dropped) > limit:
            n_more = len(dropped) - limit
            conflicts.append(f"instant vidéo : {n_more} {'autre ligne' if n_more < 2 else 'autres lignes'} "
                             f"{'au-delà de la fin de la vidéo' if known else 'au-delà de 24 h'} — lien vidéo retiré, à vérifier")
    return len(dropped)


# Colonne de score courant d'un export (« 3-2 ») : jamais utilisée pour compter, seulement pour contrôler (P1-53).
SCORE_COLUMNS = ('score', 'marque', 'running_score', 'score_courant', 'current_score')
_SCORE = re.compile(r'^\s*(\d{1,2})\s*[-–—:/]\s*(\d{1,2})\s*$')


def score_column_conflicts(kept, limit=5):
    """Compare la colonne « score » d'un export aux buts codés (tirs issue « but », hors tirs au but).

    Le score affiché par l'autre outil ne remplace jamais le comptage : un écart dit qu'un but manque, est en trop
    ou mal attribué. Ordre des équipes inconnu (domicile/extérieur ?) : on retient l'ordre qui explique le plus de
    lignes, et on l'écrit. Une ligne au même instant qu'un but est acceptée avant ou après ce but."""
    goals = sorted((r['_t'], r['_equipe']) for r in kept if r.get('_but'))
    checks = []
    for r in kept:
        m = _SCORE.match(r.get('_score') or '')
        if m and not r.get('_tab') and r.get('_t') is not None:
            checks.append((r, int(m.group(1)), int(m.group(2))))
    # P1-248 : mêmes règles que le rapport (P1-244 / P1-245) — aucun tir codé : buts inconnus, rien à contrôler ;
    # équipe sans aucune action (codage d'une seule équipe) : seule la part du score de l'équipe codée est contrôlée
    # (avant, chaque ligne « 5-3 » sortait en écart parce que les 3 buts adverses ne sont pas codés).
    if not checks or not any(r.get('_tir') for r in kept if not r.get('_tab')):
        return []
    from collections import Counter
    from analytics.events import ONE_TEAM_MIN_EVENTS
    teams = Counter(r.get('_equipe') for r in kept if not r.get('_tab'))
    play = Counter(r.get('_equipe') for r in kept if not r.get('_tab') and r.get('_jeu', True))  # P1-301
    uncoded = next((T for T, O in (('A', 'B'), ('B', 'A')) if not play[T] and teams[O] >= ONE_TEAM_MIN_EVENTS), None)

    def counts(t, inclusive):
        a = sum(1 for gt, eq in goals if (gt <= t if inclusive else gt < t) and eq == 'A')
        b = sum(1 for gt, eq in goals if (gt <= t if inclusive else gt < t) and eq == 'B')
        return a, b

    def fits(pair, ok):
        if uncoded == 'B':
            return pair[0] in {a for a, _ in ok}
        if uncoded == 'A':
            return pair[1] in {b for _, b in ok}
        return pair in ok

    expected = [(r, x, y, {counts(r['_t'], False), counts(r['_t'], True)}) for r, x, y in checks]
    direct = sum(1 for _, x, y, ok in expected if fits((x, y), ok))
    swapped = sum(1 for _, x, y, ok in expected if fits((y, x), ok))
    flip = swapped > direct
    order = 'équipe B en premier' if flip else 'équipe A en premier'
    if uncoded:
        order += f', équipe {uncoded} non codée'
    bad = [(r, x, y, ok) for r, x, y, ok in expected if not fits((y, x) if flip else (x, y), ok)]
    out = []
    for r, x, y, ok in bad[:limit]:
        a, b = max(ok)
        a, b = ('?' if uncoded == 'A' else a), ('?' if uncoded == 'B' else b)
        coded = f'{b}-{a}' if flip else f'{a}-{b}'
        out.append(f"colonne score : P{r.get('periode')} {r.get('chrono')} « {x}-{y} » dans le fichier, buts codés "
                   f"{coded} ({order}) — but manquant, en trop ou mal attribué : à vérifier")
    if len(bad) > limit:
        n_more = len(bad) - limit
        out.append(f'colonne score : {n_more} {"autre ligne" if n_more < 2 else "autres lignes"} en écart avec les buts codés — à vérifier')
    return out


def workbook_parts(label, raw, time_kind=None, hidden=None):
    """(nom, contenu) -> [(libellé, texte)] : un classeur Excel donne une entrée par feuille non vide
    (« fichier.xlsx › Q2 » s'il y en a plusieurs), et les feuilles de totaux par joueuse en sont exclues
    (elles sont lues à part, voir ``box_score``). Un CSV donne une seule entrée. ValueError si illisible."""
    if not is_workbook(raw):  # P2-420 : .xls (Excel 97-2003) lu comme les classeurs .xlsx / .ods
        return [(label, _decode(raw))]
    from analytics import box_score
    sheets = [(n, t) for n, t in xlsx_sheets(raw, time_kind, hidden) if t.replace(',', '').strip()]
    if not sheets:
        raise ValueError('feuille Excel vide')
    events = [(n, t) for n, t in sheets if not box_score.is_box_score(t)]
    if not events:
        raise ValueError('aucune feuille d\'événements (seulement des feuilles de totaux)')
    if len(sheets) == 1:
        if period_from_name(events[0][0]) and not period_from_name(label):  # P0-905 : seule feuille nommée « QT1 »
            return [(f'{label} › {events[0][0]}'[:120], events[0][1])]
        return [(label, events[0][1])]
    return [(f'{label} › {n}'[:120], t) for n, t in events]


def _elapsed_to_clock(row, period_s=None, overtime_s=None):
    """Temps écoulé dans la période -> chrono restant (m:ss) ; message d'erreur ou None (P2-52)."""
    from analytics.events import parse_clock, period_length
    raw = row.pop('_ecoule', '')
    if row.get('situation') == SHOOTOUT:
        return None  # séance de tirs au but : chrono déjà mis à 0:00
    if re.search(r'\b(?:rest|reste|restante?s?|remaining|left)\b', raw, re.I):
        # P2-399 : parse_clock retire « restant » d'un chrono ; ici la colonne est un temps ÉCOULÉ : contradiction.
        return f"temps écoulé « {raw[:20]} » marqué « restant » — le mettre dans une colonne chrono (temps restant)"
    if re.match(r'^\d{1,2}[.,]\d{2}$', raw):
        return f"temps écoulé « {raw} » ambigu (minutes.secondes ou minutes décimales ?) — écrire m:ss, ex. 0:30"
    try:
        spent = parse_clock(raw)
        period = int(row.get('periode') or 0)
    except ValueError as exc:
        if 'non relevé' in str(exc):  # P2-456 : « - » / « ? » / « n/a » = temps non noté, pas une valeur illisible
            return (f"temps écoulé « {raw[:20]} » non relevé : sans temps de jeu l'action ne peut pas être placée dans "
                    "le match — écrire m:ss, ex. 0:30")
        if "heure d'Excel" in str(exc):  # P1-1413 : fraction de journée d'Excel, lecture probable dite
            return str(exc).replace('chrono', 'temps écoulé', 1).replace('ex. 7:30', 'ex. 0:30')
        return f"temps écoulé « {raw[:20]} » illisible — écrire m:ss, ex. 0:30"
    if spent is None or period < 1:
        return 'temps écoulé ou période manquant'
    length = period_length(period, period_s or PERIOD_S, overtime_s)
    if not 0 <= spent <= length:
        return (f"temps écoulé « {raw} » hors de la période ({int(length) // 60}:{int(length) % 60:02d}) — durée de "
                f"période du match à régler ou instant à vérifier")
    # Arrondi au dixième AVANT de découper minutes/secondes : 1:00.03 écoulé -> 6:60.0 sinon (ligne rejetée, P1-110).
    left = round(length - spent, 1)
    secs = f"{left % 60:04.1f}" if left % 1 else f"{int(left % 60):02d}"
    row['chrono'] = f"{int(left // 60)}:{secs}"
    row['_chrono_ambigu'] = False
    return None


class _NoClockReadings(list):
    """P2-2314 : aucune lecture du chrono, mais le tableau est lu (score, période) : la raison du refus le dit."""
    note = ''


def _readings_without_clock(scoreboard):
    """P2-2314 : liste vide portant la raison quand le tableau est lu sans chrono (bandeau sans chrono, chrono coupé ou
    illisible) : « aucune lecture du tableau (période/chrono) » laissait croire qu'aucune lecture n'existait."""
    out = _NoClockReadings()
    rows = [o for o in scoreboard or [] if isinstance(o, dict) and not o.get('is_replay') and not o.get('is_break')]
    scored = [o for o in rows if o.get('home_score') is not None]
    if scored:
        with_period = sum(1 for o in scored if o.get('period') not in (None, ''))
        out.note = (f"le tableau est lu {len(scored)} fois ({'score et période' if with_period else 'score'}) mais aucun "
                    "chrono n'y est lu (chrono absent du bandeau, coupé ou illisible) : rien ne peut être daté au tableau")
    return out


def _board_clock(row, readings, part_offsets=None, period_s=None, overtime_s=None):
    """Période/chrono lus au tableau à l'instant video_s de la ligne (P2-66) ; message d'erreur ou None."""
    from analytics.scoreboard_clock import clock_at, clock_label
    video = (row.get('video_s') or '').strip()
    if not video:
        return 'ni chrono ni temps vidéo : instant inconnu'
    period, clock, reason = clock_at(video, readings)
    reader = BOARD_READER.get()
    if reason and reader is not None and isinstance(readings, list) and 'aucune lecture du tableau' in reason:
        added = reader(video, readings) or []
        if added:  # P1-1462 : lectures relues sur la vidéo autour de l'instant, jugées par les mêmes règles
            readings[:] = sorted(set(readings) | {tuple(r) for r in added})
            period, clock, reason = clock_at(video, readings)
    window, at_edge = None, False
    if reason and ('aucune lecture du tableau à moins' in reason or 'incohérentes' in reason or 'changement de période' in reason):
        from analytics.scoreboard_clock import clock_window_at
        window = clock_window_at(video, readings, part_offsets)  # P2-2293 : chrono borné à ± 1,5 s entre deux lectures
        if window:
            length = period_length(int(window[0]), period_s or PERIOD_S, overtime_s)
            if window[2] >= length - 1.5:
                window = None  # chrono lu au plein de la période : elle a pu ne pas encore commencer à l'instant
            elif window[3] > length:
                window = (window[0], round((window[2] + length) / 2, 1), window[2], float(length))
        if window:
            from bisect import bisect_right
            from analytics.scoreboard_clock import _edge_window
            at_edge = _edge_window(float(video), readings, bisect_right([r[0] for r in readings], float(video)),
                                   part_offsets) is not None  # P2-2295
            period, clock, reason = window[0], window[1], None
    if reason and not readings and getattr(readings, 'note', ''):
        return f'période/chrono non lus au tableau — {readings.note}'  # P2-2314
    if reason:
        return f'période/chrono non lus au tableau — {_part_start_reason(video, readings, part_offsets) or reason}'
    given = (row.get('periode') or '').strip()
    if given and given != str(period):
        return f'période {given} du fichier ≠ période {period} lue au tableau à {video} s — à vérifier'
    row['periode'], row['chrono'] = str(period), clock_label(clock)
    note = (row.get('note') or '').strip()
    row['note'] = ((note + ' · ') if note else '') + 'période/chrono lus au tableau (vidéo)' + (
        f" — chrono situé entre {clock_label(window[2])} et {clock_label(window[3])} ("
        + ("au bord d'une partie vidéo, lecture du tableau la plus proche à moins de 3 s" if at_edge else
           "bandeau masqué ou lectures espacées, chrono arrêté une partie du temps")
        + " : ± 1,5 s)" if window else '')
    return None


def _part_start_reason(video, readings, part_offsets):
    """P3-1600 : instant au tout début d'une partie vidéo (2ᵉ fichier ou plus d'une vidéo assemblée, lien suivant), avant
    la première lecture du tableau de cette partie : la lecture précédente vient de la partie d'avant (autre moment du
    match), d'où « changement de période au tableau » ou « aucune lecture » — vrai, mais la cause est la jonction. Message
    plus clair ; rien n'est daté (le chrono a pu être arrêté entre le début de la partie et la première lecture)."""
    from analytics.scoreboard_clock import _fr, _mmss
    part = _part_of(video, part_offsets)
    if not part or part < 2 or not readings:
        return None
    try:
        t, start = float(video), float(part_offsets[part - 1])
    except (TypeError, ValueError, IndexError):
        return None
    if any(start <= r[0] <= t for r in readings):
        return None
    after = [r for r in readings if r[0] > t]
    first = (f" ; première lecture de cette partie à {_fr(after[0][0])} s (P{after[0][1]} {_mmss(after[0][2])})"
             if after and (part >= len(part_offsets) or after[0][0] < float(part_offsets[part])) else '')
    return (f"instant au début de la partie {part} de la vidéo (commence à {_fr(start)} s) : aucune lecture du tableau "
            f"dans cette partie avant {_fr(t)} s{first} ; la lecture précédente vient de la partie {part - 1} — instant "
            "non daté (écrire la période et le chrono de l'action dans le fichier)")


COMPLEMENTARY = ('video_s', 'x', 'y', 'joueur2', 'gardienne', 'note', 'zone')


def _blank(value):
    return value is None or value == ''


_CANCELLED = re.compile(r'(?:action |but |tir |penalty |ligne )?(?:annule|invalide|non valide|pas valide|hors match|erreur de saisie|saisie par erreur|a supprimer|a effacer|a ignorer|'
                        r'ne pas compter|cancelled|canceled|disallowed|deleted|anulado|anulada|annullato|annullata|aberkannt)(?:e|s|es)?(?: par (?:l )?arbitre| var)?')
_REFUSED_GOAL = re.compile(r'(?:but |goal )?(?:refuse|non accorde|pas accorde)(?:s)?(?: par (?:l )?arbitre)?|no goal|pas but|pas de but')


_STATUS_HEADS = {'statut', 'status', 'etat', 'decision', 'decision_arbitre', 'validation', 'estado', 'stato'}
_VALID_HEADS = {'valide', 'validee', 'valid', 'is_valid', 'isvalid', 'comptabilise', 'compte'}
_VOID_HEADS = {'annule', 'annulee', 'cancelled', 'canceled', 'disallowed', 'is_cancelled', 'void', 'invalide'}


def _cancelled_columns(header, records):
    """P1-942 : colonne « Statut » (« Annulé »), « Validé » (non) ou « Annulé » (oui) -> ({colonnes lues}, {indice de ligne: raison}). Avant : colonne listée
    « non lue », but annulé compté. Colonne entière à « non validé » : elle dit autre chose (relecture à faire), rien n'est écarté."""
    from analytics.json_events import _as_bool
    used, out = set(), {}
    for raw, key in header.items():
        kind = 'statut' if key in _STATUS_HEADS else 'valide' if key in _VALID_HEADS else 'annule' if key in _VOID_HEADS else ''
        if not kind:
            continue
        values = [(i, (rec.get(raw) or '').strip()) for i, rec in enumerate(records)]
        if kind != 'statut' and any(v and _as_bool(v) is None and v.lower() not in ('x', 'o', 'n') for _, v in values):
            continue

        def void(v):
            if kind == 'statut':
                word = ' '.join(_norm_name(v).replace('-', ' ').split())
                return bool(v) and bool(_CANCELLED.fullmatch(word) or _REFUSED_GOAL.fullmatch(word))
            flag = True if v.lower() in ('x', 'o') else False if v.lower() == 'n' else _as_bool(v) if v else None
            return flag is (kind == 'annule')
        gone = {i: v for i, v in values if void(v)}
        if kind != 'statut' or gone:
            used.add(raw)
        if len(gone) < len([v for _, v in values]):
            out.update({i: f"colonne « {raw.strip()[:20]} » : « {v[:20]} » — action annulée, non comptée" for i, v in gone.items()})
        else:
            used.discard(raw)
    return used, out


def _cancelled_note(row):
    """P1-938 : « But » avec la note « annulé » / « refusé » : avant, compté comme un but, sans un mot. La note entière doit le dire."""
    note = _norm_name(row.get('note') or '').replace("'", ' ').replace('’', ' ').replace('-', ' ')
    note = ' '.join(note.split())
    goal = _vocab(row.get('issue') or '', ISSUE_SYNONYMS) == 'but'
    if note and (_CANCELLED.fullmatch(note) or goal and _REFUSED_GOAL.fullmatch(note)):
        return f"action notée « {row['note'][:40]} » : non comptée — effacer cette note si l'action a bien eu lieu"
    return ''


def _drop_reimported_file(name, labels, kept, start, dup, conflicts, video_index):
    """P1-1533 : fichier dont TOUTES les actions gardées (au moins 2) existent déjà dans un fichier précédent de la fusion
    (codage existant compris, mode « Ajouter ») avec exactement les mêmes valeurs, seuls les instants vidéo étant décalés
    d'un MÊME écart (± 1 s) : c'est le même fichier importé une 2ᵉ fois avec une autre origine du temps vidéo (copie
    renommée « Q2 copie.xml » non rattachée à sa partie vidéo, réimport). Avant : chaque action comptait deux fois (3–2 au
    lieu de 2–1) avec seulement un « recouvrement à vérifier ». Ses lignes sont retirées (comptées comme doublons) et c'est
    dit. Une action nouvelle, une valeur différente (zone, issue…), une seule action ou des écarts différents : rien n'est
    retiré (recouvrement signalé « à vérifier » comme avant, P1-319 / P2-257). Renvoie True si le fichier a été retiré."""
    own = kept[start:]
    if len(own) < 2 or start == 0:
        return False

    def sig(r):
        return tuple(str(r.get(c) or '').strip() for c in COLS if c not in ('video_s', 'note', 'nom', 'nom_gardienne',
                                                                             'nom_joueur2'))
    earlier = {}
    for r in kept[:start]:
        earlier.setdefault(sig(r), []).append(r)
    shifts, firsts = [], set()
    for r in own:
        twins = earlier.get(sig(r), ())
        if len(twins) != 1:
            return False
        try:
            shifts.append(float(r.get('video_s')) - float(twins[0].get('video_s')))
        except (TypeError, ValueError):
            return False
        firsts.add(str(twins[0].get('_src') or '').split(', ligne')[0])
    if max(shifts) - min(shifts) > 1.0 or abs(sum(shifts) / len(shifts)) < 1.0:
        return False
    del kept[start:]
    dup[0] += len(own)
    for key in list(video_index):
        video_index[key] = [entry for entry in video_index[key] if entry[0] not in labels]
    if conflicts is not None:
        conflicts[:] = [c for c in conflicts if not (OVERLAP_MARK in c and any(c.startswith(f'{lab}, ligne ') for lab in labels))]
        shift = sum(shifts) / len(shifts)
        conflicts.append(f"{name} : mêmes actions que {', '.join(f'« {f} »' for f in sorted(firsts)[:3])} (mêmes valeurs, "
                         f"instants vidéo tous décalés de {'+' if shift > 0 else '−'}{_fmt_video(abs(shift))}) : fichier déjà "
                         f"importé, ses {len(own)} actions ignorées (sinon comptées deux fois) — à vérifier")
    return True


def _part_of(second, part_offsets):
    """Index (1 = première) de la partie vidéo de la vidéo assemblée qui contient ``second`` (None si inconnu)."""
    try:
        t = float(second)
        offsets = [float(o) for o in part_offsets or []]
    except (TypeError, ValueError):
        return None
    k = max((i for i, o in enumerate(offsets) if t >= o), default=None)
    return None if k is None else k + 1


_TWIN_IGNORED = frozenset(('t', 'video_s', 'note', 'nom', 'nom_gardienne', 'nom_joueur2', '_sit_open'))


def _refilmed_twin(label, e, entries, part_offsets):
    """P1-1541 : même action codée dans DEUX parties vidéo qui se recouvrent (enregistrement relancé avant la fin du
    précédent : le passage commun est filmé deux fois, et chaque timeline code ce qu'elle voit). Toutes les valeurs sont
    identiques (période, chrono, équipe, type, joueuse, issue, situation…) sauf l'instant vidéo, et les deux instants
    tombent dans des parties DIFFÉRENTES de la vidéo assemblée : la même action, pas deux (deux buts d'une même joueuse à
    la même seconde de jeu n'existent pas). Avant : gardée deux fois (1–1 devenait 2–1), seulement « détails différents —
    à vérifier ». Renvoie la note du contrôle (une seule ligne gardée), sinon None (une seule partie, plusieurs candidates,
    une valeur différente : inchangé, P1-319 / P1-320)."""
    if len(part_offsets or []) < 2:
        return None
    part = _part_of(e.get('video_s'), part_offsets)
    if part is None:
        return None
    keys = {k for k in e if k not in _TWIN_IGNORED and not str(k).startswith('_')}
    twins = []
    for entry in entries:
        other = entry[2]
        if entry[0] == label:
            continue
        okeys = {k for k in other if k not in _TWIN_IGNORED and not str(k).startswith('_')}
        if okeys != keys or any(other.get(k) != e.get(k) for k in keys):
            continue
        other_part = _part_of(other.get('video_s'), part_offsets)
        if other_part is None or other_part == part:
            continue
        twins.append((entry[0], other, other_part))
    if len(twins) != 1:
        return None
    first, other, other_part = twins[0]
    offsets = [float(o) for o in part_offsets]

    def rel(row, k):
        return _fmt_video(float(row.get('video_s')) - offsets[k - 1])

    who = f" #{e.get('joueur')}" if str(e.get('joueur') or '').strip() else ''
    what = 'but' if e.get('type') == 'tir' and e.get('issue') == 'but' else e.get('type')
    return (f"{label}{REFILMED_MARK}{first} (P{e['periode']} {int(e['chrono']) // 60:02d}:{int(e['chrono']) % 60:02d}, "
            f"{what} {e['equipe']}{who}), codée dans deux parties vidéo différentes (fichier {other_part} à {rel(other, other_part)}, "
            f"fichier {part} à {rel(e, part)}) : passage filmé deux fois (parties qui se recouvrent), action comptée une "
            f"seule fois — à vérifier")


REFILMED_NEAR_CLOCK_S = 2  # P1-1543 : écart de chrono toléré entre les deux codages d'un même but refilmé
REFILMED_EDGE_S = 120  # P1-1543 : le passage commun est à la fin d'une partie et au début de la suivante


def _refilmed_near_goal(label, e, video_index, part_offsets):
    """P1-1543 (variante de P1-1541, sonde du passage 579) : le but du passage filmé deux fois est codé dans les deux
    timelines avec un chrono qui diffère d'1 ou 2 s (saisie à la main, chaque codeur arrête la vidéo à un moment un peu
    différent). Avant : gardé deux fois (2–1 au lieu de 1–1), seulement « doublon probable » dans les contrôles. Compté
    une fois quand TOUT concorde sauf le chrono (même période, équipe, joueuse, situation…), à ≤ 2 s de jeu d'écart
    (deux buts d'une même équipe en 2 s n'existent pas : l'adversaire remet en jeu), instants dans deux parties
    CONSÉCUTIVES, celui de la partie précédente dans ses 120 dernières secondes et l'autre dans les 120 premières de la
    suivante (là où se trouve un recouvrement), une seule candidate. Sinon None (inchangé)."""
    kind = _near_twin_kind(e)
    if len(part_offsets or []) < 2 or kind is None:
        return None
    try:
        offsets = [float(o) for o in part_offsets]
        chrono = float(e['chrono'])
    except (TypeError, ValueError, KeyError):
        return None
    part = _part_of(e.get('video_s'), offsets)
    if part is None:
        return None
    keys = {k for k in e if k not in _TWIN_IGNORED and k != 'chrono' and not str(k).startswith('_')}

    def at_edges(early_row, early_part, late_row, late_part):
        if late_part != early_part + 1 or late_part > len(offsets):
            return False
        early_end = offsets[early_part]  # début de la partie suivante = fin de celle-ci dans la vidéo assemblée
        return (0 <= early_end - float(early_row['video_s']) <= REFILMED_EDGE_S
                and 0 <= float(late_row['video_s']) - offsets[late_part - 1] <= REFILMED_EDGE_S)

    twins = []
    for entries in (video_index or {}).values():
        for entry in entries:
            other = entry[2]
            if entry[0] == label or _near_twin_kind(other) != kind:
                continue
            okeys = {k for k in other if k not in _TWIN_IGNORED and k != 'chrono' and not str(k).startswith('_')}
            if okeys != keys or any(other.get(k) != e.get(k) for k in keys):
                continue
            try:
                gap = abs(float(other['chrono']) - chrono)
            except (TypeError, ValueError, KeyError):
                continue
            if not 0 < gap <= REFILMED_NEAR_CLOCK_S:
                continue
            other_part = _part_of(other.get('video_s'), offsets)
            if other_part is None or other_part == part:
                continue
            if not (at_edges(other, other_part, e, part) or at_edges(e, part, other, other_part)):
                continue
            twins.append((entry[0], other, other_part))
    if len(twins) != 1:
        return None
    first, other, other_part = twins[0]

    def rel(row, k):
        return _fmt_video(float(row.get('video_s')) - offsets[k - 1])

    def clock(row):
        return f"{int(row['chrono']) // 60:02d}:{int(row['chrono']) % 60:02d}"

    who = f" #{e.get('joueur')}" if str(e.get('joueur') or '').strip() else ''
    counted = {'but': 'but compté', 'exclusion': 'exclusion comptée', 'penalty concédé': 'penalty compté',
               'temps mort': 'temps mort compté'}[kind]
    return (f"{label}{REFILMED_MARK}{first} (P{other['periode']} {clock(other)}, {kind} {e['equipe']}{who}), codée dans "
            f"deux parties vidéo différentes (fichier {other_part} à {rel(other, other_part)}, fichier {part} à "
            f"{rel(e, part)}) avec un chrono un peu différent ({clock(other)} dans {first}, {clock(e)} ici) : passage "
            f"filmé deux fois (parties qui se recouvrent), {counted} une seule fois, au chrono de {first} — à vérifier")


BOARD_DATED_MARK = 'période/chrono lus au tableau (vidéo)'  # note des lignes datées au tableau (_board_clock)


def _redated_twin(label, row, e, video_index):
    """P1-2321 (sonde 672, `sonde_un_fichier_pause.py --sans-chrono --dater --reimport-after-parts --q3-codage`) : journal à
    temps vidéo importé SANS chrono, puis la même timeline réimportée AVEC ses chronos (« Ajouter »), puis « Dater les
    actions du journal au tableau » : chaque but était compté deux fois (4–2 au lieu de 2–1) — même instant vidéo, même
    joueuse, chrono lu au tableau 0:59 contre 1:00 saisi —, seulement « doublon probable » dans les contrôles. Compté une
    fois quand TOUT concorde sauf le chrono (même période, équipe, joueuse, issue, situation…), l'une des deux lignes datée
    au tableau (chrono à ± 1,5 s), chronos à ≤ 2 s, instants vidéo à ≤ 1 s, une seule candidate, pour les actions qu'une
    joueuse ne refait pas en 2 s (``_near_twin_kind``). La ligne déjà gardée (fichier précédent, codage existant) reste,
    avec son chrono. Sinon None (inchangé)."""
    kind = _near_twin_kind(e)
    if kind is None:
        return None
    try:
        chrono, video = float(e['chrono']), float(e['video_s'])
    except (TypeError, ValueError, KeyError):
        return None
    dated_here = BOARD_DATED_MARK in str(row.get('note') or '')
    keys = {k for k in e if k not in _TWIN_IGNORED and k != 'chrono' and not str(k).startswith('_')}
    twins = []
    for entries in (video_index or {}).values():
        for entry in entries:
            other = entry[2]
            if entry[0] == label or _near_twin_kind(other) != kind:
                continue
            if not (dated_here or BOARD_DATED_MARK in str(entry[1].get('note') or '')):
                continue
            okeys = {k for k in other if k not in _TWIN_IGNORED and k != 'chrono' and not str(k).startswith('_')}
            if okeys != keys or any(other.get(k) != e.get(k) for k in keys):
                continue
            try:
                gap = abs(float(other['chrono']) - chrono)
                shift = abs(float(other['video_s']) - video)
            except (TypeError, ValueError, KeyError):
                continue
            if 0 < gap <= REFILMED_NEAR_CLOCK_S and shift <= 1.0:
                twins.append((entry[0], other))
    if len(twins) != 1:
        return None
    first, other = twins[0]

    def clock(r):
        return f"{int(r['chrono']) // 60:02d}:{int(r['chrono']) % 60:02d}"

    who = f" #{e.get('joueur')}" if str(e.get('joueur') or '').strip() else ''
    counted = {'but': 'but compté', 'exclusion': 'exclusion comptée', 'penalty concédé': 'penalty compté',
               'temps mort': 'temps mort compté'}[kind]
    dated = clock(e) if dated_here else clock(other)
    return (f"{label}{REFILMED_MARK}{first} (P{other['periode']} {clock(other)}, {kind} {e['equipe']}{who}), au même instant "
            f"vidéo ({_fmt_video(video)}) avec un chrono un peu différent ({clock(other)} dans {first}, {clock(e)} ici ; "
            f"{dated} lu au tableau, à ± 1,5 s) : même action importée deux fois (journal daté au tableau et fichier avec "
            f"ses chronos), {counted} une seule fois, au chrono de {first} — à vérifier")


def _near_twin_kind(e):
    """P1-1552 : actions qu'une même équipe (et joueuse) ne peut pas refaire à ≤ 2 s de jeu d'écart : but (P1-1543, hors
    tirs au but), exclusion et penalty concédé d'une joueuse NOMMÉE (sortie 20 s / jeu arrêté pour le penalty), temps mort
    d'une équipe. Le reste (tirs, passes, fautes…) peut se répéter en 2 s : None (inchangé)."""
    typ = e.get('type')
    if typ == 'tir' and e.get('issue') == 'but' and e.get('situation') != SHOOTOUT:
        return 'but'
    if typ in ('exclusion', 'penalty_concede') and str(e.get('joueur') or '').strip():
        return 'exclusion' if typ == 'exclusion' else 'penalty concédé'
    if typ == 'temps_mort' and str(e.get('equipe') or '').strip():
        return 'temps mort'
    return None


def _drop_refilmed_twins(kept, start, dup, conflicts, video_index):
    """P1-1541 : lignes du fichier marquées par ``_refilmed_twin`` (même action déjà codée depuis l'autre partie vidéo qui
    se recouvre) : retirées (comptées comme doublons), leur « même instant que … détails différents » remplacé par la
    note du contrôle. Appelé après ``_drop_reimported_file`` (un fichier entier en double garde son message P1-1533)."""
    own = kept[start:]
    marked = [r for r in own if r.get('_refilme')]
    if not marked:
        return
    kept[start:] = [r for r in own if not r.get('_refilme')]
    dup[0] += len(marked)
    gone = {id(r) for r in marked}
    for key in list(video_index or {}):
        video_index[key] = [entry for entry in video_index[key] if id(entry[1]) not in gone]
    if conflicts is not None:
        heads = tuple(f"{r.get('_src')}{OVERLAP_MARK[2:]}" for r in marked)
        conflicts[:] = [c for c in conflicts if not c.startswith(heads)]
        conflicts.extend(r['_refilme'] for r in marked)


def _merge_rows(label, rows, errors, conflicts, part_offsets, period_s, overtime_s, seen, file_keys, slots, kept, dup,
                readings=None, orphans=None, part_count=None, video_index=None, bare_penalties=None):
    """Valide et ajoute les lignes d'un fichier / d'une feuille (doublons inter-fichiers ignorés).

    P1-336 : la même action dans deux fichiers (ou codage existant + fichier en « Ajouter »), l'une SANS instant vidéo
    et l'autre avec, est une seule action : l'instant complète la ligne gardée (avant : deux lignes, but compté deux fois)."""
    unknown_part = []  # P1-457 : lignes gardées sans instant vidéo (partie « - » / « ? » non relevée)
    uncalibrated = []  # P1-317 : (ligne, partie) gardées sans instant vidéo (début de partie non calé)
    rows = list(rows)
    # P1-320 : plusieurs lignes de CE fichier au même instant pour la même équipe et le même type (ex. tir puis
    # rebond) = fusion ambiguë avec l'autre source, quel que soit l'ordre des fichiers : aucune n'est fusionnée.
    raw_slots = [tuple(str(r.get(k, '')).strip().lower() for k in ('periode', 'chrono', 'equipe', 'type'))
                 for _, r in rows]
    from collections import Counter
    crowded = {slot for slot, k in Counter(raw_slots).items() if k > 1}
    # P1-322 : source qui ne code AUCUNE situation (colonne absente ou toujours vide) : sa situation vide veut dire
    # « non codée », pas « jeu placé » -> complémentaire d'une situation codée dans l'autre source (tirs seulement).
    # Une source qui code des situations ailleurs : vide = jeu placé, donc contradiction avec « supériorité ».
    # P1-376 : un penalty (situation tirée du type d'action) ne dit pas que la source code les situations de jeu.
    sit_open = not any(str(r.get('situation') or '').strip().lower() not in ('', 'penalty', SHOOTOUT)
                       for _, r in rows if not r.get('_erreur'))
    sink = REJECTED_ROWS.get()
    if sink is not None:
        for n, r in rows:
            sink.setdefault(f'{label}, ligne {n} :', {k: str(r.get(k) or '').strip()[:40] for k in REJECTED_ROW_FIELDS})
    twin = [None]  # P2-1412 : (nb de rejets, nb de penalties en attente) avant la ligne précédente

    def _drop_twin_rejection():
        # Une ligne du fichier dédoublée à la lecture (brutalité = exclusion + penalty concédé, « Exclusion + penalty »)
        # et refusée (équipe, chrono…) : même motif, même n° de ligne écrit deux fois -> un seul (ligne refusée une fois).
        if twin[0] is None:
            return
        before, pending = twin[0]
        if (len(errors) == before + 1 and before and errors[-1] == errors[-2]
                and len(bare_penalties or ()) == pending):
            errors.pop()

    for index, (n, row) in enumerate(rows):
        _drop_twin_rejection()
        twin[0] = (len(errors), len(bare_penalties or ()))
        board = row.pop('_tableau', False)
        if row.pop('_penalty_nu', False) and bare_penalties is not None and row.get('_erreur'):
            reason = row.pop('_erreur')
            errors.append(f"{label}, ligne {n} : {reason}")  # retiré si le tir de penalty tranche (ordre des rejets gardé)
            _defer_bare_penalty(label, n, row, len(errors) - 1, period_s, overtime_s, bare_penalties)
            continue
        if row.get('_erreur'):
            errors.append(f"{label}, ligne {n} : {row.pop('_erreur')}")
            continue
        cancelled = _cancelled_note(row)
        if cancelled:
            errors.append(f'{label}, ligne {n} : {cancelled}')
            continue
        if '_ecoule' in row:
            elapsed_error = _elapsed_to_clock(row, period_s, overtime_s)
            if elapsed_error:
                errors.append(f'{label}, ligne {n} : {elapsed_error}')
                continue
        if row.pop('_chrono_ambigu', False):
            errors.append(f"{label}, ligne {n} : chrono « {row['chrono']} » ambigu (minutes.secondes ou minutes "
                          f"décimales ?) — écrire m:ss, ex. 7:30")
            continue
        part_error = _apply_part_offset(row, part_offsets, part_count)
        if part_error:
            errors.append(f'{label}, ligne {n} : {part_error}')
            continue
        if board and row.get('situation') != SHOOTOUT:
            board_error = _board_clock(row, readings, part_offsets, period_s, overtime_s)
            if board_error:
                errors.append(f'{label}, ligne {n} : {board_error}')
                continue
        if row.pop('_passe_orpheline', False):
            orphan_error = _orphan_assist(label, n, row, period_s, overtime_s, orphans)
            if orphan_error:
                errors.append(f'{label}, ligne {n} : {orphan_error}')
            continue
        parsed_row, row_errors = load_events(rows_to_csv([row]), period_s=period_s or PERIOD_S, overtime_s=overtime_s)
        if row_errors:
            hint = ((venue_hint(row.get('equipe', '')) or unknown_team_hint(row.get('equipe', ''))
                     or (_NO_TEAM_HINT if not str(row.get('equipe') or '').strip() else ''))
                    if 'equipe' in row_errors[0] else '')
            errors.append(f'{label}, ligne {n} : ' + (hint or row_errors[0].split(' : ', 1)[-1]))
            continue
        # Clé normalisée : « 05:00 » et « 5:00 », « a » et « A » désignent le même événement.
        key = tuple((k, v) for k, v in sorted(parsed_row[0].items()) if k not in ('note', 't', 'nom', 'nom_gardienne', 'nom_joueur2'))
        if key in seen:
            dup[0] += 1
            continue
        e = parsed_row[0]
        if video_index is not None:
            # P1-320 (généralise P1-336) : même action dans deux sources dont les colonnes se COMPLÈTENT (instant
            # vidéo, position x/y, passeuse, gardienne présents d'un seul côté, aucune valeur contradictoire) = une
            # seule action, complétée. Plusieurs candidates ou une valeur différente = rien n'est fusionné.
            # P1-321 : tireuse absente d'un côté (feuille par équipe) = même tir (deux tirs d'une équipe dans la même
            # seconde n'existent pas en pratique) ; pour les autres actions la joueuse reste dans l'identité.
            shot = e.get('type') == 'tir'
            fields = COMPLEMENTARY + (('joueur',) if shot else ())
            bare = tuple(kv for kv in key if kv[0] not in fields and not (shot and kv[0] == 'situation'))

            def _sit_ok(entry):
                if not shot or entry[2].get('situation') == e.get('situation'):
                    return True
                if SHOOTOUT in (entry[2].get('situation'), e.get('situation')):
                    return False  # séance de tirs au but : jamais complétée (hors score du match)
                return (entry[2].get('situation') == e.get('situation') or entry[2].get('_sit_open')
                        or (sit_open and e.get('situation') == 'jeu_place'))

            candidates = [entry for entry in video_index.get(bare, ()) if entry[0] != label and _sit_ok(entry)
                          and all(_blank(entry[2].get(f)) or _blank(e.get(f)) or entry[2].get(f) == e.get(f)
                                  for f in fields if f != 'note')]
            if len(candidates) == 1 and raw_slots[index] not in crowded:
                _, kept_row, kept_parsed = candidates[0]
                for f in fields:
                    if _blank(kept_parsed.get(f)) and not _blank(e.get(f)):
                        kept_row[f] = row.get(f)
                        kept_parsed[f] = e.get(f)
                if shot and kept_parsed.get('_sit_open') and not sit_open:
                    kept_row['situation'] = row.get('situation')  # situation codée d'un seul côté : elle complète
                    kept_row['_sit_open'] = False
                    kept_parsed['situation'], kept_parsed['_sit_open'] = e.get('situation'), False
                dup[0] += 1  # compté comme doublon entre fichiers (une seule action gardée)
                continue
            refilmed = (_refilmed_twin(label, e, video_index.get(bare, ()), part_offsets)
                        or _refilmed_near_goal(label, e, video_index, part_offsets)
                        or _redated_twin(label, row, e, video_index))  # P1-2321
            if refilmed is not None and raw_slots[index] not in crowded:
                row['_refilme'] = refilmed  # retirée après le fichier (P1-1533 passe d'abord : fichier entier en double)
            video_index.setdefault(bare, []).append((label, row, dict(e, _sit_open=shot and sit_open)))
        file_keys.add(key)
        slot = (e['periode'], e['chrono'], e['equipe'], e['type'])
        first = slots.setdefault(slot, label)
        if first != label and conflicts is not None:
            conflicts.append(f"{label}, ligne {n}{OVERLAP_MARK}{first} (P{e['periode']} "
                             f"{int(e['chrono']) // 60:02d}:{int(e['chrono']) % 60:02d}, {e['type']} {e['equipe']}) "
                             f"mais détails différents — à vérifier")
        row['_t'], row['_equipe'], row['_src'] = e['t'], e['equipe'], f'{label}, ligne {n} :'
        row['_but'] = e['type'] == 'tir' and e['issue'] == 'but' and e['situation'] != SHOOTOUT
        row['_tab'] = e['situation'] == SHOOTOUT
        row['_tir'] = e['type'] == 'tir'
        # P1-345 (tirs) / P1-346 (possessions) : source sans aucune situation codée.
        row['_sit_open'] = e['type'] in ('tir', 'possession') and sit_open and e['situation'] != SHOOTOUT
        row['_jeu'] = e['type'] not in OPPONENT_LOGGED_TYPES  # P1-301 : action de jeu (pas une faute / un temps mort)
        relative = row.pop('_video_rel', '')
        if row.get('_video_non_calee'):
            part = row.pop('_video_non_calee')
            uncalibrated.append((n, part))
            pending = PENDING_PART_INSTANTS.get()
            if pending is not None and relative:
                pending.append({'partie': part, 'video_rel': relative,
                                **{k: str(row.get(k) or '').strip() for k in PENDING_KEY_FIELDS}})
        if row.pop('_video_partie_inconnue', None):
            unknown_part.append(n)
        kept.append(row)
        if len(kept) > MAX_EVENTS:
            raise ValueError(f"Trop d'événements (max {MAX_EVENTS}).")
    _drop_twin_rejection()
    if unknown_part and conflicts is not None:
        k = len(unknown_part)
        lines = ', '.join(str(n) for n in unknown_part[:4]) + ('…' if k > 4 else '')
        conflicts.append(f"instant vidéo : {label}, {k} {'ligne' if k < 2 else 'lignes'} ({lines}) sans numéro de partie "
                         "vidéo (« - » / « ? ») dans un match en plusieurs parties — événements gardés, lien vidéo retiré ; "
                         "écrire le numéro de partie puis réimporter en « Remplacer »")
    if uncalibrated and conflicts is not None:
        parts = sorted({p for _, p in uncalibrated})
        lines = ', '.join(str(n) for n, _ in uncalibrated[:4]) + ('…' if len(uncalibrated) > 4 else '')
        k = len(uncalibrated)
        conflicts.append(f"instant vidéo : {label}, {k} {'ligne' if k < 2 else 'lignes'} ({lines}) en "
                         f"{'partie' if len(parts) < 2 else 'parties'} {', '.join(map(str, parts))} non calée"
                         f"{'' if len(parts) < 2 else 's'} — événements gardés, lien vidéo retiré ; ouvrir chaque partie "
                         "dans « Coder le match » (sa durée est relevée) : les instants du fichier seront alors posés "
                         "sans réimporter")


def group_rejections(errors, min_group=3, shown=4):
    """P3-53 : rejets identiques d'un même fichier regroupés pour l'AFFICHAGE (le compte des lignes rejetées reste
    ``len(errors)``) : « m.csv, 12 lignes (2, 3, 4, 5…) : motif » au lieu de 12 fois le même motif (ex. Home/Away sans
    « Notre équipe »). Ordre de première apparition conservé ; moins de ``min_group`` occurrences = inchangé."""
    import re
    pat = re.compile(r'^(.*), ligne (\d+)(?: \([^)]*\))? : (.*)$', re.S)
    groups, order = {}, []
    for e in errors:
        m = pat.match(e)
        key = (m.group(1), m.group(3)) if m else (None, e)
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append((m.group(2) if m else None, e))
    out = []
    for key in order:
        items = groups[key]
        if key[0] is None or len(items) < min_group:
            out.extend(e for _, e in items)
            continue
        nums = [n for n, _ in items]
        listed = ', '.join(nums[:shown]) + ('…' if len(nums) > shown else '')
        out.append(f"{key[0]}, {len(nums)} lignes ({listed}) : {key[1]}")
    return out


def _orphan_assist(label, n, row, period_s, overtime_s, orphans):
    """Passe décisive sans but au même instant dans son fichier : instant calculé puis mise de côté (P2-105)."""
    from analytics.events import elapsed, parse_clock
    try:
        period, clock = int(row.get('periode') or 0), parse_clock(row.get('chrono') or '')
    except ValueError:
        return 'passe décisive : période ou chrono illisible'
    if period < 1 or clock is None:
        return 'passe décisive : période ou chrono manquant'
    t = elapsed(period, clock, period_s or PERIOD_S, overtime_s)
    if orphans is None:
        return "passe décisive sans but de la même équipe au même instant dans ce fichier"
    orphans.append((label, n, row, t))
    return None


def _defer_bare_penalty(label, n, row, error_index, period_s, overtime_s, pending):
    """P2-290 : ligne « penalty » sans issue mise de côté avec son instant (période réglementaire ou prolongation,
    jamais la séance de tirs au but). Faux = instant ou équipe illisible : la ligne reste rejetée avec son motif."""
    from analytics.events import elapsed, parse_clock
    if str(row.get('equipe', '')).upper() not in ('A', 'B') or row.get('situation') == SHOOTOUT:
        return False
    try:
        period, clock = int(row.get('periode') or 0), parse_clock(row.get('chrono') or '')
    except ValueError:
        return False
    if period < 1 or period >= int(SHOOTOUT_PERIOD_NUMBER) or clock is None:
        return False
    pending.append((label, n, row, elapsed(period, clock, period_s or PERIOD_S, overtime_s), error_index))
    return True


def _resolve_bare_penalties(pending, kept, errors, conflicts, period_s=None, overtime_s=None):
    """P2-290 : « penalty » sans issue (concédé ? obtenu ? tir ?) — avant, toujours rejeté (P2-130), même quand le tir
    de penalty est codé au même instant (feuilles de club : une ligne « Penalty » pour la faute, une ligne pour le tir).
    Exactement UN tir de penalty (hors tirs au but) au même instant dans les fichiers importés tranche : tiré par
    l'AUTRE équipe -> penalty concédé par l'équipe de la ligne (joueuse = fautive) ; tiré par la MÊME équipe -> penalty
    obtenu (faute de l'adversaire, joueuse de la ligne = provocatrice). La faute déjà codée au même instant n'est pas
    doublée (fautive / provocatrice complétées si vides). Aucun ou plusieurs tirs : rejet avec le motif d'origine.
    La lecture est toujours signalée « à vérifier »."""
    solved = set()
    for label, n, row, t, index in pending or []:
        team = row['equipe'].upper()
        shots = [r for r in kept if r.get('_tir') and not r.get('_tab') and r.get('situation') == 'penalty'
                 and r.get('_t') is not None and abs(r['_t'] - t) < 0.05]
        if len(shots) != 1:
            why = ('aucun tir de penalty au même instant dans les fichiers importés' if not shots else
                   'plusieurs tirs de penalty au même instant')
            errors[index] += f" ({why})"
            continue
        drawn = shots[0]['_equipe'] == team
        fault_team = ('B' if team == 'A' else 'A') if drawn else team
        new = dict(row, type='penalty_concede', issue='', situation='', equipe=fault_team)
        if drawn:
            new['joueur'], new['joueur2'], new['_nom_role'] = '', row.get('joueur', ''), 'joueur2_adverse'
        parsed, row_errors = load_events(rows_to_csv([new]), period_s=period_s or PERIOD_S, overtime_s=overtime_s)
        if row_errors:
            continue
        solved.add(index)
        who = ('provoqué par ' if drawn else 'fautive ') + (cap_ref(row['joueur']) if row.get('joueur') else 'inconnue')
        what = ('penalty obtenu (tir de penalty de la même équipe au même instant)' if drawn else
                'penalty concédé (tir de penalty adverse au même instant)')
        same = [r for r in kept if r.get('type') == 'penalty_concede' and r.get('_equipe') == fault_team
                and r.get('_t') is not None and abs(r['_t'] - t) < 0.05]
        if same:
            target = same[0]
            for f in ('joueur', 'joueur2'):
                if new.get(f) and not target.get(f):
                    target[f] = new[f]
            if conflicts is not None:
                conflicts.append(f"{label}, ligne {n} : « penalty » sans issue = la faute de penalty déjà codée au même "
                                 f"instant ({what}, {who}) — comptée une seule fois, à vérifier")
            continue
        e = parsed[0]
        new['_t'], new['_equipe'], new['_src'] = e['t'], e['equipe'], f'{label}, ligne {n} :'
        new['_but'] = new['_tab'] = new['_tir'] = False
        new['_jeu'] = False
        kept.append(new)
        if conflicts is not None:
            conflicts.append(f"{label}, ligne {n} : « penalty » sans issue lu comme {what}, {who} — à vérifier")
    if solved:
        errors[:] = [e for i, e in enumerate(errors) if i not in solved]


MIRROR_MIN = 3  # P1-384 : actions « miroir » minimales pour signaler deux fichiers aux équipes A / B inversées


def _flag_swapped_teams(kept, conflicts):
    """P1-384 : deux fichiers du MÊME match codés chacun avec « A = notre équipe » (staff de chaque club) : les mêmes
    actions (même instant, bonnet, action, issue) y portent des équipes opposées. Avant, rien ne le signalait : aucune
    ligne n'était un doublon (l'équipe diffère), tout était compté deux fois — score, tirs, exclusions doublés pour les
    deux équipes. Signalé en tête des points à vérifier ; rien n'est inversé ni retiré d'office (le sens n'est jamais
    deviné). Seuil : au moins ``MIRROR_MIN`` actions miroir ET la moitié des actions du plus petit des deux fichiers
    (une double exclusion de deux n° 5 dans des fichiers par équipe reste une coïncidence isolée)."""
    if conflicts is None:
        return
    by_file = {}
    for row in kept:
        if row.get('_t') is None or row.get('_equipe') not in ('A', 'B'):
            continue
        label = str(row.get('_src', '')).split(', ligne')[0]
        key = (round(float(row['_t']), 1), row.get('type'), row.get('issue') or '', str(row.get('joueur') or ''))
        by_file.setdefault(label, set()).add(key + (row['_equipe'],))
    labels = list(by_file)
    flags = []
    for i, first in enumerate(labels):
        for second in labels[i + 1:]:
            a, b = by_file[first], by_file[second]
            mirrored = sum(1 for k in b if k[:-1] + ({'A': 'B', 'B': 'A'}[k[-1]],) in a and k not in a)
            if mirrored >= MIRROR_MIN and 2 * mirrored >= min(len(a), len(b)):
                flags.append(f"équipes A / B probablement inversées entre « {first} » et « {second} » : {mirrored} "
                             f"actions identiques (même instant, bonnet, action, issue) y sont attribuées à l'équipe "
                             f"opposée et sont donc comptées deux fois (score et statistiques doublés) — corriger la "
                             f"colonne équipe d'un des fichiers (ou écrire le nom des équipes) puis réimporter, réimporter "
                             f"en cochant « A / B inversées » pour l'un des deux fichiers, ou n'importer qu'un des deux "
                             f"fichiers")
    conflicts[:0] = flags


NEAR_SECONDS = 5


def _flag_near_duplicates(kept, conflicts):
    """P1-921 : deux codeurs du même match, chronos relevés à quelques secondes près (7:30 / 7:28) : même équipe, même action, même
    joueuse, deux FICHIERS : comptée deux fois (score faux) sans un mot, seul le même instant exact était comparé. Rien n'est retiré."""
    if conflicts is None:
        return
    groups, found = {}, []
    for r in kept:
        if r.get('_t') is not None and not r.get('_tab') and r.get('_src'):
            groups.setdefault((str(r.get('periode')), r['_equipe'], r.get('type'), r.get('issue') or ''), []).append(r)
    for (period, team, kind, issue), rows in groups.items():
        rows.sort(key=lambda r: r['_t'])
        for a, b in zip(rows, rows[1:]):
            files = {r['_src'].rsplit(', ligne ', 1)[0] for r in (a, b)}
            who = {r.get('joueur') for r in (a, b) if r.get('joueur')}
            if len(files) == 2 and 0.05 < b['_t'] - a['_t'] <= NEAR_SECONDS and len(who) <= 1:
                found.append((period, team, issue if kind == 'tir' and issue else kind, a, b))
    if not found:
        return
    # P2-1472 : un journal par fichier vidéo (P2-1394) quand les fichiers vidéo se RECOUVRENT (le 2e reprend avant la fin du
    # 1er, P2-1470) : la même action est codée à la fin de l'un et au début de l'autre. Même instant de jeu (≤ 5 s) mais
    # instants vidéo éloignés bien au-delà de l'écart de chrono : ce n'est pas deux personnes sur la même vidéo.
    refilmed = [f for f in found if _refilmed_gap(f[3], f[4]) is not None]
    others = [f for f in found if _refilmed_gap(f[3], f[4]) is None]
    for group, cause in ((others, "sans doute la même action relevée par deux personnes, comptée deux fois"),
                         (refilmed, "même instant de jeu codé à des instants vidéo éloignés de "
                          + ", ".join(sorted({f"{_refilmed_gap(a, b):.0f} s" for *_, a, b in refilmed}))
                          + " : sans doute le même passage filmé deux fois (fichiers vidéo qui se recouvrent, le suivant "
                          "reprenant avant la fin du précédent), action comptée deux fois")):
        if not group:
            continue
        goals = sum(1 for f in group if f[3].get('_but'))
        shown = ' ; '.join(f"P{p} {a['chrono']} et {b['chrono']}, {what} {team} {a.get('joueur') or b.get('joueur') or ''}".strip()
                           for p, team, what, a, b in group[:4])
        conflicts.append(f"{len(group)} action{'s' if len(group) > 1 else ''} codée{'s' if len(group) > 1 else ''} dans deux fichiers à "
                         f"{NEAR_SECONDS} s d'écart au plus ({shown}{' …' if len(group) > 4 else ''}) : {cause}"
                         + (f" — le score compte peut-être {goals} but{'s' if goals > 1 else ''} de trop" if goals else '')
                         + " ; à vérifier, rien n'est retiré (supprimer la ligne en trop dans un des fichiers puis réimporter)")


REFILMED_EXTRA_S = 10


def _refilmed_gap(a, b):
    """Écart des instants vidéo de deux lignes au même instant de jeu quand il dépasse l'écart de chrono de plus de
    ``REFILMED_EXTRA_S`` s (même passage filmé deux fois) ; sinon None (instants vidéo absents ou cohérents)."""
    try:
        va = float(str(a.get('video_s') or '').replace(',', '.'))
        vb = float(str(b.get('video_s') or '').replace(',', '.'))
    except ValueError:
        return None
    if not (math.isfinite(va) and math.isfinite(vb)):
        return None
    gap = abs(vb - va)
    return gap if gap - abs(b['_t'] - a['_t']) > REFILMED_EXTRA_S else None


def _merge_cross_file_saves(kept, conflicts):
    """P1-140 : arrêt codé sur la ligne de la gardienne dans un fichier (ex. `gardiennes.csv`) et tir arrêté de la
    tireuse dans un AUTRE (`tirs.csv`) : avant, deux tirs étaient comptés (tirs, cadrés et arrêts doublés). Le tir arrêté
    sans gardienne, même équipe tireuse, même instant, reçoit la gardienne ; même gardienne déjà portée = doublon
    ignoré ; plusieurs tirs possibles ou autre gardienne = rien n'est fusionné (recouvrement « à vérifier » gardé)."""
    saves = [r for r in kept if r.pop('_de_gardienne', False)]
    drop = set()
    for save in saves:
        shots = [r for r in kept if r is not save and id(r) not in drop and r.get('type') == 'tir'
                 and r.get('issue') == save.get('issue') and r.get('_equipe') == save.get('_equipe') and not r.get('_tab')
                 and r.get('_t') is not None and save.get('_t') is not None and abs(r['_t'] - save['_t']) < 0.05]
        if any(r.get('gardienne') == save['gardienne'] for r in shots):
            target = None
        else:
            free = [r for r in shots if not r.get('gardienne')]
            if len(free) != 1:
                continue
            target = free[0]
            target['gardienne'] = save['gardienne']
        drop.add(id(save))
        if conflicts is not None:  # recouvrement résolu : plus « à vérifier »
            stale = [c for c in conflicts if c.startswith(save['_src']) or (target is not None and c.startswith(target['_src'])
                                                                              and 'tir ' + save['_equipe'] in c)]
            for c in stale:
                conflicts.remove(c)
    if drop:
        kept[:] = [r for r in kept if id(r) not in drop]


def _merge_drawn_fouls(kept, conflicts):
    """P1-141 : faute codée « obtenue » par la provocatrice (« Exclusion drawn ») ET la même faute codée commise par la
    fautive au même instant (même fichier ou autre fichier) : avant, DEUX exclusions / penalties / fautes étaient comptés.
    Une seule faute commise du même type, même équipe fautive, même instant, sans provocatrice (ou la même) = une seule
    faute (fautive + provocatrice). Plusieurs candidates (double exclusion ?) ou autre provocatrice = rien n'est fusionné."""
    drawn = [r for r in kept if r.pop('_obtenue', False)]
    drop = set()
    for d in drawn:
        if d.get('_t') is None:
            continue
        same = [r for r in kept if r is not d and id(r) not in drop and r.get('type') == d.get('type')
                and r.get('_equipe') == d.get('_equipe') and r.get('_t') is not None and abs(r['_t'] - d['_t']) < 0.05
                and r.get('joueur') and r.get('joueur2') in ('', d['joueur2'])]
        if len(same) != 1:
            continue
        target = same[0]
        target['joueur2'] = d['joueur2']
        drop.add(id(d))
        if conflicts is not None:  # recouvrement résolu
            tag = f"{d['type']} {d['_equipe']})"
            for c in [c for c in conflicts if (c.startswith(d['_src']) or c.startswith(target['_src'])) and tag in c]:
                conflicts.remove(c)
    if drop:
        kept[:] = [r for r in kept if id(r) not in drop]


def _merge_lost_sprints(kept, conflicts):
    """P1-143 : sprint codé « perdu » par une équipe ET gagné par l'autre au même instant (même fichier ou une feuille par
    équipe) : avant, DEUX sprints gagnés étaient comptés. Un seul sprint gagné de la même équipe au même instant = un
    seul sprint (la mention « sprint perdu par … » rejoint sa note) ; sinon rien n'est fusionné."""
    lost = [r for r in kept if r.pop('_sprint_perdu', False)]
    drop = set()
    for d in lost:
        same = [r for r in kept if r is not d and id(r) not in drop and r.get('type') == 'sprint'
                and r.get('_equipe') == d.get('_equipe') and r.get('_t') is not None and d.get('_t') is not None
                and abs(r['_t'] - d['_t']) < 0.05]
        if len(same) != 1:
            continue
        target = same[0]
        mention = d['note'].split(' — ', 1)[0]
        if mention not in (target.get('note') or ''):
            target['note'] = (mention + (' — ' + target['note'] if target.get('note') else ''))[:200]
        drop.add(id(d))
        if conflicts is not None:
            tag = f"sprint {d['_equipe']})"
            for c in [c for c in conflicts if (c.startswith(d['_src']) or c.startswith(target['_src'])) and tag in c]:
                conflicts.remove(c)
    if drop:
        kept[:] = [r for r in kept if id(r) not in drop]


ASSIST_LEAD_S = 3.0


def _attach_orphan_assists(orphans, kept, errors, conflicts=None):
    """P2-105 : passe décisive d'un fichier rattachée au but d'un AUTRE fichier importé (même équipe, même instant).

    Mêmes règles que dans un seul fichier (P2-101) : passeuse déjà portée = ignorée, un seul but libre (hors penalty,
    autre joueuse) = rattachée, sinon rejet expliqué. Jamais devinée.
    P1-330 : ligne « passe décisive » codée à l'instant de la PASSE, 1 à 3 s de chrono avant le but (avant : rejetée).
    Aucun but au même instant -> le seul but de l'équipe dans les ASSIST_LEAD_S secondes qui SUIVENT, s'il n'y en a
    qu'un (et sans autre but de l'équipe dans cette fenêtre), reçoit la passeuse ; le rattachement est signalé."""
    for label, n, row, t in orphans or []:
        team, who = row['equipe'].upper(), row['joueur']
        goals = [r for r in kept if r.get('_but') and r.get('_equipe') == team and r.get('_t') is not None
                 and abs(r['_t'] - t) < 0.05]
        lead = None
        if not goals:
            later = [r for r in kept if r.get('_but') and r.get('_equipe') == team and r.get('_t') is not None
                     and 0.05 <= r['_t'] - t <= ASSIST_LEAD_S + 0.05]
            if len(later) == 1:
                goals, lead = later, later[0]['_t'] - t
        if any(r.get('joueur2') == who for r in goals):
            continue
        free = [r for r in goals if not r.get('joueur2') and r.get('situation') != 'penalty' and r.get('joueur') != who]
        if len(free) == 1:
            free[0]['joueur2'] = who
            if lead is not None and conflicts is not None:
                conflicts.append(f"{label}, ligne {n} : passe décisive de {who or 'joueuse inconnue'} codée {lead:.0f} s "
                                 f"avant le seul but de l'équipe qui suit (P{free[0].get('periode')} "
                                 f"{free[0].get('chrono')}) — rattachée à ce but, à vérifier")
            continue
        if lead is not None:
            goals = []  # but suivant déjà attribué / penalty : même message que sans but
        errors.append(f"{label}, ligne {n} : " + (
            "passe décisive sans but de la même équipe au même instant (ni dans les 3 s qui suivent) dans les "
            "fichiers importés" if not goals else
            "passe décisive : plusieurs buts possibles au même instant — la mettre en joueur2 du but" if len(free) > 1
            else "passe décisive pour un but déjà attribué à une autre passeuse, sur penalty ou de la même joueuse"))


def _board_checks(rows, readings, names, period_set_s=None):
    """P1-64 : chrono codé contre le tableau lu par la vidéo (lectures OCR brutes de l'analyse, ou rien)."""
    if not readings:
        return []
    from analytics.scoreboard_clock import (board_goals_messages, coded_goals_off_capture, coded_goals_vs_board,
                                            coding_vs_board, usable_readings)
    # P2-1385 : buts codés à un instant où le score lu au tableau ne change pas ; P2-1386 : buts lus sans but codé proche.
    return (coding_vs_board(rows, usable_readings(readings), names, observations=readings) + coded_goals_vs_board(rows, readings, names, placed_goals=True,
                                                                                                                  period_s=period_set_s)  # P3-2131
            + board_goals_messages(rows, readings, names, placed_goals=True, period_s=period_set_s)  # P2-1506, P2-1528
            + coded_goals_off_capture(rows, readings, names, period_s=period_set_s))  # P2-1712


import threading as _threading
from collections import OrderedDict as _OrderedDict

_SUMMARY_CACHE = _OrderedDict()
_SUMMARY_CACHE_SIZE = 32
_SUMMARY_LOCK = _threading.Lock()


def coding_summary(csv_text, names=None, period_s=None, overtime_s=None, readings=None, pool=None, rules=None,
                   set_period_s=None):
    """Résumé du codage (voir ``_coding_summary``), mis en cache par contenu.

    P2-293 : « Vos matchs », le tableau de bord et chaque page d'un match recalculaient le résumé complet (lecture,
    contrôles de cohérence, couverture) de CHAQUE match codé à chaque affichage : ~0,4 s par match de 3 000 lignes,
    plusieurs secondes pour la liste d'un club. Le résultat ne dépend que des arguments : clé = empreinte du texte codé
    + réglages ; une modification du codage change l'empreinte, jamais de résumé périmé. Copie profonde rendue (les
    appelants complètent le dictionnaire).
    """
    import copy
    import hashlib
    import json
    try:
        key = (hashlib.sha256((csv_text or '').encode('utf-8', 'surrogatepass')).hexdigest(),
               json.dumps(names or {}, sort_keys=True, default=str), repr(period_s), repr(overtime_s),
               json.dumps(readings or [], sort_keys=True, default=str), repr(pool), repr(rules), repr(set_period_s))
    except Exception:
        return _coding_summary(csv_text, names, period_s, overtime_s, readings, pool, rules, set_period_s)
    with _SUMMARY_LOCK:
        hit = _SUMMARY_CACHE.get(key)
        if hit is not None:
            _SUMMARY_CACHE.move_to_end(key)
            return copy.deepcopy(hit[0])
    summary = _coding_summary(csv_text, names, period_s, overtime_s, readings, pool, rules, set_period_s)
    with _SUMMARY_LOCK:
        _SUMMARY_CACHE[key] = (copy.deepcopy(summary),)
        while len(_SUMMARY_CACHE) > _SUMMARY_CACHE_SIZE:
            _SUMMARY_CACHE.popitem(last=False)
    return summary


def _coding_summary(csv_text, names=None, period_s=None, overtime_s=None, readings=None, pool=None, rules=None,
                    set_period_s=None):
    """Résumé du codage pour la page résultat : score, tirs, périodes et couverture des 12 familles.

    Renvoie None sans codage valide (la page ne transforme jamais l'absence de codage en zéros).
    Le score provient uniquement des tirs codés avec l'issue « but ».
    ``period_s`` / ``overtime_s`` : durées réglées pour le match (sinon 8 min) — un chrono au-delà de 8 min
    d'une période plus longue n'est pas écarté en silence du résumé.
    """
    from analytics import advanced
    from analytics.consistency import checks as consistency_checks
    rows, _ = load_events(csv_text or '', period_s=period_s or PERIOD_S, overtime_s=overtime_s)
    if not rows:
        return None
    timeline_rows = rows
    rows, shootout = split_shootout(rows)
    # P1-333 : mêmes règles que le rapport complet (cli.generate_report) — un tir saisi hors du bassin n'est pas
    # localisé. Avant : « Tirs, cadrage, conversion ● Mesuré » ici et « ◐ Partiel » dans le rapport du même match,
    # et l'alerte de cohérence « tirs hors du bassin » absente de la page résultat.
    from analytics.pool import Pool
    pool = pool or Pool()
    coherence_rows = rows
    rows = drop_outside_positions(rows, pool)
    shots = [e for e in rows if e['type'] == 'tir']
    coverage = advanced.coverage(rows)
    # P1-246 : mêmes règles que le rapport complet (P1-244, P1-245) pour le résumé de la page résultat et le contrôle
    # du tableau : aucun tir codé -> buts inconnus (jamais « 0 – 0 ») ; équipe sans aucune action alors que l'autre en
    # a au moins ONE_TEAM_MIN_EVENTS -> ses buts / tirs inconnus (jamais « 5 – 0 »). Inconnu = None (pas de contrôle
    # avec le tableau, affiché « ? »).
    from analytics.events import ONE_TEAM_MIN_EVENTS, OPPONENT_LOGGED_TYPES as _LOGGED
    uncoded = [T for T in ('A', 'B') if not any(e['equipe'] == T and e['type'] not in _LOGGED for e in rows)  # P1-301
               and sum(e['equipe'] == ('B' if T == 'A' else 'A') for e in rows) >= ONE_TEAM_MIN_EVENTS]
    goals_known = bool(shots)
    misses_known = any(e['issue'] != 'but' for e in shots)  # P1-243 : feuille de buteuses -> nombre de tirs inconnu

    from analytics.events import _goals_only_team
    goals_only = {T: _goals_only_team(shots, T) for T in ('A', 'B')}  # P1-251 : feuille de buteuses d'une équipe

    def _count(T, goals):
        if T in uncoded or (goals and not goals_known) or (not goals and (not misses_known or goals_only[T])):
            return None
        return sum(1 for e in shots if e['equipe'] == T and (not goals or e['issue'] == 'but'))

    return dict(
        events=len(rows),
        shootout_events=len(shootout),  # P2-291 : tirs au but, hors « événements » du match mais listés dans la chronologie
        score={T: _count(T, True) for T in ('A', 'B')},
        shots={T: _count(T, False) for T in ('A', 'B')},
        score_known=goals_known and not uncoded,
        goals_known=goals_known,
        shots_known=misses_known,
        uncoded_teams=uncoded,
        # P1-318 : équipe sans AUCUNE action propre codée, quel que soit le nombre d'actions de l'autre (extrait court
        # d'une seule équipe : son « 0 » n'est pas un score mesuré -> hors bilans d'équipe).
        silent_teams=[T for T in ('A', 'B') if not any(e['equipe'] == T and e['type'] not in _LOGGED for e in rows)],
        periods=sorted({e['periode'] for e in rows}),
        # P2-1180 : libellés affichés (« P1 »… « Prol. 1 ») ; « périodes 1, 2, 3, 4, 5, 6 » ne disait pas les prolongations.
        period_labels=[period_label(p) for p in sorted({e['periode'] for e in rows})],
        missing_periods=missing_regular_periods(rows),
        shootout=shootout_summary(shootout),
        coherence=consistency_checks(coherence_rows, pool=pool, names=names, shootout=shootout, rules=rules) + _board_checks(rows, readings, names, set_period_s),
        coverage=coverage,
        timeline=[dict(periode='TAB' if e['situation'] == SHOOTOUT else e['periode'], chrono=f"{int(e['chrono']) // 60:02d}:{int(e['chrono']) % 60:02d}",
                       # P3-2470 : un temps mort est demandé par l'entraîneur·e (action d'équipe) : un bonnet codé dessus n'est
                       # pas affiché comme « qui » (« Rouen 9 ») ; il reste dit dans l'issue, tel que codé.
                       equipe=e['equipe'], joueur='' if e['type'] == 'temps_mort' else e['joueur'],
                       nom='' if e['type'] == 'temps_mort' else e.get('nom', ''), type=e['type'], issue=e['issue'],
                       joueur2=e.get('joueur2', ''), nom_joueur2=e.get('nom_joueur2', ''), passeuse_deduite=bool(e.get('passeuse_deduite')),  # P2-244
                       gardienne=e.get('gardienne', ''), nom_gardienne=e.get('nom_gardienne', ''),
                       situation=e['situation'] if e['situation'] != 'jeu_place' else '', video_s=e['video_s'],
                       type_label=coded_label(e['type'], TYPE_LABEL),
                       issue_label=(f"action d'équipe (n° {e['joueur']} codé, non attribué)" if e['type'] == 'temps_mort' and e['joueur']
                                    else coded_label(e['issue'], ISSUE_LABEL)),
                       situation_label=coded_label(e['situation'] or 'jeu_place', SITUATION_LABEL))
                  for e in timeline_rows[:MAX_TIMELINE]],
        timeline_truncated=len(timeline_rows) > MAX_TIMELINE,
        measured=sum(1 for r in coverage if r['statut'] == 'Mesuré'),
        partial=sum(1 for r in coverage if r['statut'] == 'Partiel'),
        situations=_coded_situations(rows, shots, uncoded, misses_known, goals_only),
        situations_coded=any(e['type'] in ('tir', 'possession')  # P1-376 : penalty = type d'action, pas situation codée
                             and e['situation'] not in ('jeu_place', 'non_codee', 'penalty')
                             for e in rows),
    )


def _coded_situations(rows, shots, uncoded, misses_known, goals_only):
    """P2-208 : tirs / buts CODÉS par situation de jeu et par équipe, pour la lecture tactique d'un match analysé par
    fichier de stats ou codage (sans événement vidéo vérifié, elle affichait « Données insuffisantes »). Mêmes règles
    d'inconnu que le score : équipe non codée -> None ; tirs manqués non codés (feuille de buteuses) -> tirs None.
    Possessions codées dans la situation comptées à part (supériorités jouées). Jamais fusionné avec la vidéo."""
    out = []
    for s in SITUATIONS + [NOT_CODED]:  # P1-346 : tirs / possessions « non codée » listés (somme = tirs codés)
        teams = {}
        for T in ('A', 'B'):
            if T in uncoded:
                teams[T] = None
                continue
            ts = [e for e in shots if e['equipe'] == T and e['situation'] == s]
            poss = sum(1 for e in rows if e['type'] == 'possession' and e['equipe'] == T and e['situation'] == s)
            goals = sum(1 for e in ts if e['issue'] == 'but')
            tirs = None if (not misses_known or goals_only[T]) else len(ts)
            teams[T] = dict(tirs=tirs, buts=goals, possessions=poss,
                            pct=round(100 * goals / tirs, 1) if tirs else None)
        if any(v and (v['buts'] or v['tirs'] or v['possessions']) for v in teams.values()):
            out.append(dict(situation=s, label=SITUATION_LABEL.get(s, s), teams=teams))
    return out


def _goals_seen_in_video(l, r, a, b, start_score, a_side, at):
    """P2-1461 : codage (a–b) égal aux buts marqués PENDANT la vidéo (l–r relu − score de départ) ; dict ou None."""
    try:
        sl, sr = int(start_score['left']), int(start_score['right'])
        since = float(start_score.get('second') or 0)
    except (KeyError, TypeError, ValueError, AttributeError):
        return None
    dl, dr = l - sl, r - sr
    if sl + sr == 0 or dl < 0 or dr < 0:
        return None
    if a_side in ("left", "right"):
        da, db = (dl, dr) if a_side == "left" else (dr, dl)
        if (da, db) != (a, b):
            return None
        order = "équipes placées d'après leurs noms lus sur le bandeau"
    else:
        if sorted((dl, dr)) != sorted((a, b)):
            return None
        order = "ordre des équipes à confirmer"
    before = sl + sr
    return dict(status='concordant', message=(
        f"Le score codé ({a}–{b}) correspond aux buts marqués pendant la vidéo : le tableau affichait déjà {sl}–{sr} "
        f"à sa première lecture ({_fr_num(since)} s : vidéo commencée en cours de match), puis {l}–{r}{at}, soit +{dl} / +{dr} "
        f"({order}) ; {'le but marqué' if before == 1 else f'les {before} buts marqués'} avant le début de la vidéo "
        f"{'n’est' if before == 1 else 'ne sont'} pas dans le codage : score du match au dernier relevé du tableau, {l}–{r}."))


def unfilmed_goal_pieces(diag):
    """P1-1526 : morceaux absents de la vidéo (diagnostic : ``unfilmed_gaps`` prouvés, ``assumed_period_starts``
    supposés, P2-1524) où le score lu au tableau change : [{'label', 'before', 'after'}] (scores gauche / droite du
    bandeau). Morceau suivi de la séance de tirs au but, sans scores ou au score qui baisse : ignoré."""
    def mmss(v):
        return f"{int(v) // 60}:{int(v) % 60:02d}"
    out = []
    pieces = [(g, False) for g in (diag or {}).get("unfilmed_gaps") or []]
    pieces += [(g, True) for g in (diag or {}).get("assumed_period_starts") or []]
    for g, assumed in pieces:
        # P3-2031 : début de période forcément absent (première lecture sous la plus courte période, 3:00) : le morceau
        # est sûr, seule sa durée est supposée : plus de « si les périodes durent 8:00 » sur sa présence.
        assumed = assumed and not g.get("sure")
        try:
            before, after = [int(x) for x in g["score_before"]], [int(x) for x in g["score_after"]]
            p = int(g["period"])
        except (KeyError, TypeError, ValueError):
            continue
        if g.get("after_shootout") or len(before) != 2 or len(after) != 2 or before == after:
            continue
        if after[0] < before[0] or after[1] < before[1]:
            continue
        kind, cb, ca = g.get("kind"), g.get("clock_before"), g.get("clock_after")
        if kind == "period_start":
            label = (f"début de Q{p + 1}" + (f" (si les périodes durent {mmss(g['assumed_length'])})"
                                              if assumed and g.get("assumed_length") else "")
                     + (f" → Q{p + 1} {mmss(ca)}" if ca is not None else ""))
        elif kind == "period_end" and cb is not None:
            label = f"Q{p} {mmss(cb)} → fin de Q{p}"
            try:  # P2-2561 : Qp+1 lue dès un chrono plus court qu'une période : son début manque peut-être aussi
                floor = float(g["clock_next_read"]) + float(g.get("video_elapsed_s") or 0)
            except (KeyError, TypeError, ValueError):
                floor = None
            if floor is not None and p + 1 <= 4 and floor + 20 < 480:
                label += (f" (et début de Q{p + 1} : une période dure au moins 3:00)" if floor + 20 <= 180
                          else f" (et début de Q{p + 1} si les périodes durent plus de {mmss(round(floor))})")
        elif kind == "period_junction" and cb is not None and ca is not None:
            # P2-1531 : Qp lue jusqu'à 0:00 : le morceau manquant commence au début de Qp+1
            label = (f"début de Q{p + 1}" if float(cb) <= 1 else f"Q{p} {mmss(cb)}") + f" → Q{p + 1} {mmss(ca)}"
        elif not kind and cb is not None and ca is not None:
            label = f"Q{p} {mmss(cb)} → {mmss(ca)}"
        else:
            continue
        sw = g.get("file_switch")
        if isinstance(sw, dict) and sw.get("from") and sw.get("to"):  # P2-2554 : au passage d'un fichier importé au suivant
            label += (f", au passage du fichier {sw['from']} au fichier {sw['to']}"
                      + (f" « {sw['name']} »" if sw.get("name") else ""))
        if kind == "period_start":  # P3-1840 : période(s) où se trouve le morceau
            periods = [p + 1]
        elif kind == "period_junction":
            periods = [p + 1] if float(cb) <= 1 else [p, p + 1]
        else:
            periods = [p]
        out.append({"label": label, "before": before, "after": after,
                    "assumed": _mmss_or_none(g.get("assumed_length")) if assumed else None, "periods": periods,
                    # P3-2111 : bornes du morceau (période, chronos lus avant / après) pour y chercher les buts codés
                    "span": {"kind": kind, "period": p, "clock_before": cb, "clock_after": ca}})

    def chrono(piece):  # P3-2652 : morceaux dans l'ordre du match (avant : prouvés d'abord, supposés ensuite)
        span = piece["span"]
        try:
            cb = float(span.get("clock_before"))
        except (TypeError, ValueError):
            cb = None
        at_start = span["kind"] == "period_start" or (span["kind"] == "period_junction" and cb is not None and cb <= 1)
        return (piece["periods"][0], float("-inf") if at_start or cb is None else -cb)
    out.sort(key=chrono)
    return out


def _mmss_or_none(v):
    try:
        return f"{int(v) // 60}:{int(v) % 60:02d}"
    except (TypeError, ValueError):
        return "8:00"


def _unfilmed_goals_check(coded_score, ocr_score, pieces, a_side):
    """P1-1526 : voir ``score_check`` ; None si les buts des morceaux non filmés n'expliquent pas exactement l'écart."""
    try:
        l, r, a, b = int(ocr_score["left"]), int(ocr_score["right"]), int(coded_score["A"]), int(coded_score["B"])
    except (KeyError, TypeError, ValueError):
        return None
    dl = sum(p["after"][0] - p["before"][0] for p in pieces)
    dr = sum(p["after"][1] - p["before"][1] for p in pieces)
    seen = (l - dl, r - dr)
    if min(seen) < 0:
        return None
    if a_side in ("left", "right"):
        if (seen if a_side == "left" else seen[::-1]) != (a, b):
            return None
        order = "équipes placées d'après leurs noms lus sur le bandeau"
    else:
        if sorted(seen) != sorted((a, b)):
            return None
        order = "ordre des équipes à confirmer"
    second = ocr_score.get("second")
    at = _ocr_place_at(ocr_score)
    n = dl + dr
    assumed = next((p["assumed"] for p in pieces if p.get("assumed")), None)
    where = " ; ".join(f"{p['label']}, score lu {p['before'][0]}–{p['before'][1]} avant, {p['after'][0]}–{p['after'][1]} après"
                      for p in pieces)
    return dict(status="partiel", unfilmed_goals=n, message=(
        f"Le score codé ({a}–{b}) correspond aux buts marqués pendant la vidéo"
        + (f" si les périodes durent {assumed} (durée non réglée)" if assumed else "")
        + f" : le tableau affiche {l}–{r}{at}, dont "
        + ("le but marqué" if n == 1 else f"les {n} buts marqués")
        + f" pendant {'un morceau absent' if len(pieces) == 1 else 'des morceaux absents'} de la vidéo ({where}), "
        + ("qui ne se voit pas et ne peut pas être codé" if n == 1 else "qui ne se voient pas et ne peuvent pas être codés")
        + f" depuis elle ({order}) ; score du match au dernier relevé du tableau : {l}–{r}."))


def _fr_num(value):
    return f"{float(value):.1f}".replace(".", ",")


def score_check(coded_score, ocr_score, shootout=None, missing_periods=None, source="codage", a_side=None, start_score=None,
                later_uncertain=None, end_score=None, start_coded=None, reading_coded=None, video_end_bounded=None,
                unfilmed_pieces=None, video_end=None, sheet_period_goals=None, capture_short=None, team_names=None):
    """Compare le score codé ({'A','B'}) au dernier score relu au tableau ({'left','right','second'}).

    L'ordre gauche/droite du bandeau n'est pas relié aux équipes : seule la paire non ordonnée est
    comparée. Le dernier score relu n'est pas forcément le score final : un écart est un signal
    « à vérifier », jamais une correction automatique. Renvoie None si une des deux sources manque.
    ``source="feuille"`` : mêmes règles pour les buts d'une feuille de totaux importée (P1-61).
    P2-577 : ``a_side`` (« left » / « right ») = côté du bandeau de l'équipe A, PROUVÉ par les noms lus sur le bandeau ;
    la paire est alors comparée dans l'ordre (un score inversé devient un écart à vérifier).
    P2-1461 : ``start_score`` ({'left','right','second'}) = score déjà au tableau dès la première image (vidéo commencée
    en cours de match) : un codage égal aux buts VUS pendant la vidéo (dernier score relu − score de départ) est dit
    concordant pour les moments filmés, avec les buts d'avant la vidéo non codés (jamais pour une feuille de totaux).
    P2-1478 : ``later_uncertain`` (liste des diagnostics ``later_uncertain_scores`` : {'left','right','count','second'}) =
    scores relus au moins deux fois APRÈS le dernier score retenu, sous 65 % de confiance. Quand le score retenu est en
    dessous et que l'une de ces lectures correspond au score comparé (dans l'ordre si les côtés sont prouvés), c'est dit :
    le statut reste « partiel » (lecture moins sûre, jamais retenue comme score).
    P2-1486 : avec ``start_score`` et des périodes non codées, un écart (tableau au-dessus du codage) ne s'arrête plus à
    « le codage incomplet peut l'expliquer » : les buts marqués PENDANT la vidéo (dernier score relu − score de départ)
    sont donnés et comparés au codage, pour le cas où celui-ci ne couvre que les moments filmés. Statut « écart » inchangé.
    P2-1488 : si en plus la vidéo s'arrête avant la fin (``end_score``) et que les buts codés jusque-là égalent les buts
    vus, le statut devient « partiel » (codage juste pour les moments filmés, buts codés ensuite non vérifiés).
    P2-1487 : ``start_coded`` (``coded_score_at_video_start``) = score codé au moment de la première lecture d'une vidéo
    commencée en cours de match, codage qui contient des buts d'avant la vidéo : un écart dit s'il porte sur les buts
    marqués pendant la vidéo (codage égal au tableau à ce moment) ou en partie sur ceux d'avant. Statut inchangé. Il
    remplace alors la phrase P2-1486 (réservée au codage sans but avant la vidéo). P2-1489 : aussi pour un statut
    « partiel » (tableau sous le codage) quand la vidéo n'est pas arrêtée avant la fin (sinon phrase P2-1484).
    P2-1484 : ``end_score`` (``coded_score_at_video_end``) = score codé au moment de la fin de la vidéo (vidéo arrêtée
    avant la fin du match, codage du match entier) : quand le dernier score relu est en dessous du score codé, la phrase
    dit si le codage donnait déjà ce score à ce moment (buts codés ensuite non filmés) ou un autre (à vérifier). Le statut
    reste « partiel » : le score final n'est pas vérifié par le tableau.
    P2-1490 : ``reading_coded`` (``coded_score_at_reading``) = score codé, d'après les INSTANTS VIDÉO des buts codés, au
    moment du dernier score relu. Quand le tableau est sous le score codé (« partiel ») sans vidéo commencée ni arrêtée en
    cours de match connue : codage égal au tableau à ce moment → les buts codés ensuite ne sont pas relus (statut
    « partiel ») ; codage déjà au-dessus du tableau à ce moment → « écart » (un but codé avant la dernière lecture n'est
    pas au tableau : la lecture arrêtée avant la fin ne l'explique pas) ; autre cas : phrase « à vérifier », statut inchangé.
    P2-1491 : même contrôle pour une vidéo commencée en cours de match (``start_score``, codage des seuls moments filmés) :
    buts codés avant la dernière lecture égaux aux buts VUS (dernier score relu − score de départ) et buts codés après →
    statut « partiel » au lieu d'un écart « des buts manquent » ; sinon phrase précisant le codage à ce moment.
    P2-1492 : contrôle P2-1490 aussi pour une vidéo commencée en cours de match quand le codage contient les buts d'avant
    la vidéo (``start_coded``, codage du match entier) : le score codé à la dernière lecture se compare au tableau.
    P2-1507 : ``video_end_bounded`` (``coding_bounded_by_video_end``) = fin d'une vidéo arrêtée avant la fin du match
    quand TOUT le codage s'arrête avec elle : un écart (tableau au-dessus) avec seulement des périodes non codées APRÈS
    la fin de la vidéo ne dit plus « le codage incomplet peut l'expliquer » (ces périodes ne sont pas au tableau lu).
    P1-1526 : ``unfilmed_pieces`` (``unfilmed_goal_pieces`` du diagnostic) = morceaux absents de la vidéo où le score lu
    au tableau a changé. Quand le tableau est au-dessus du codage d'EXACTEMENT les buts de ces morceaux (par équipe si
    les côtés sont prouvés), l'écart n'est plus « des buts des moments filmés manquent au codage » : statut « partiel »,
    codage juste pour les moments filmés (sonde du passage 570 : but marqué pendant le début de Q2 non filmé).
    P3-2191 : ``capture_short`` (``video_end_unfilmed.capture_short`` du diagnostic, P3-1733) = dernière capture du lien
    plus courte qu'une capture précédente : la cause des buts codés non relus est dite (« dernière capture du lien
    arrêtée avant … recapturer le lien en entier ») au lieu de « vidéo ou lecture du tableau arrêtée avant ».
    """
    check = _score_check(coded_score, ocr_score, shootout, missing_periods, source, a_side, start_score)
    if check and source == "feuille" and video_end and not shootout:
        # P2-1615 : feuille de totaux, vidéo (ou captures du lien) arrêtée avant la fin du match : dit pourquoi le tableau
        # peut rester sous le total de la feuille, et qu'un total égal ne vérifie pas la fin du match.
        check = _sheet_video_end_check(check, video_end, ocr_score, a_side, sheet_period_goals, coded_score,
                                       team_names)  # P2-2860
    if (check and check.get("status") == "partiel" and reading_coded and not end_score and (not start_score or start_coded)
            and not shootout and source != "feuille"):
        # P2-1492 : vidéo commencée en cours de match mais codage du match entier (``start_coded``) : le score codé à la
        # dernière lecture se compare directement au tableau (la phrase P2-1487 / P2-1489 est ajoutée ensuite).
        check = _reading_coded_check(check, coded_score, ocr_score, reading_coded, a_side, capture_short)
    seen_reading = None
    if (check and check.get("status") == "ecart" and start_score and reading_coded and not end_score and not start_coded
            and not shootout and source != "feuille"):
        seen_reading = _seen_until_reading(check, coded_score, ocr_score, start_score, reading_coded, a_side)
    if seen_reading:
        check = seen_reading
    elif check and start_coded and source != "feuille" and not check.get("reading_coded_match") and (
            check.get("status") == "ecart" or (check.get("status") == "partiel" and not end_score)):  # P2-1489 : partiel
        note = _video_start_coded_note(start_coded, a_side)
        if note:
            check = dict(check, message=f"{check['message']} {note[0]}", start_score_match=note[1])
    elif check and check.get("status") == "ecart" and start_score and missing_periods and source != "feuille":
        filmed = _filmed_only_until_end(coded_score, ocr_score, start_score, end_score, a_side)
        note = None if filmed else _video_start_seen_note(coded_score, ocr_score, start_score, a_side)
        if filmed:
            check = filmed
        elif note:
            base = str(check["message"]).replace("le codage incomplet peut l'expliquer.",
                                                 "le codage incomplet peut en expliquer une partie.")
            check = dict(check, message=f"{base} {note}", start_seen_mismatch=True)
    if (check and end_score and source != "feuille" and not check.get("filmed_until_end")
            and (check.get("status") == "partiel"
                 or (check.get("status") == "ecart" and not start_score and not shootout))):
        # P2-1538 : aussi un écart (codage poursuivi après l'arrêt de la vidéo, but filmé oublié) : score codé à la fin
        # de la vidéo comparé au tableau
        note = _video_end_note(end_score, ocr_score, a_side)
        if note:
            check = dict(check, message=f"{check['message']} {note[0]}", end_score_match=note[1])
    if (check and check.get("status") == "ecart" and missing_periods and video_end_bounded and not start_score
            and not shootout and source != "feuille"
            and str(check.get("message", "")).endswith(" : le codage incomplet peut l'expliquer.")):
        note = _missing_after_video_end_note(missing_periods, video_end_bounded)
        if note:
            check = dict(check, message=str(check["message"])[:-len(" : le codage incomplet peut l'expliquer.")] + note,
                         missing_after_video_end=True)
    if (check and check.get("status") == "ecart" and unfilmed_pieces and not start_score and not shootout
            and source != "feuille"):
        check = _unfilmed_goals_check(coded_score, ocr_score, unfilmed_pieces, a_side) or check
    if check and check.get("status") == "partiel" and later_uncertain:
        note = _uncertain_match_note(coded_score, later_uncertain, a_side, source)
        if note:
            check = dict(check, message=f"{check['message']} {note}", uncertain_match=True)
    return _first_link_wording(check, ocr_score)


def _first_link_wording(check, ocr_score):
    """P3-2612 (suite de P3-2586) : match YouTube en plusieurs liens (``place`` du diagnostic à la chronologie du match,
    P2-2532) : « les buts marqués avant le début de la vidéo », « (0 s : vidéo commencée en cours de match) » — il y a
    plusieurs vidéos : « avant le début de la vidéo 1 (premier lien du match) », « (0 s de la chronologie du match : vidéo 1
    commencée en cours de match) ». Vidéo importée / lien unique : inchangé."""
    place = str((ocr_score or {}).get("place") or "")
    if not check or not check.get("message") or "chronologie du match" not in place:
        return check
    msg = str(check["message"])
    new = (msg.replace("avant le début de la vidéo ", "avant le début de la vidéo 1 (premier lien du match) ")
              .replace(" s : vidéo commencée en cours de match)", " s de la chronologie du match : vidéo 1 commencée en cours de "
                                                                    "match)")
              .replace("correspond aux buts marqués pendant la vidéo :", "correspond aux buts marqués pendant les vidéos du match :"))
    return check if new == msg else dict(check, message=new)


def rejected_goals_note(check, coded_score, ocr_score, a_side, rejected, names, board_longer=""):
    """P2-2290 (sonde 669, ``sonde_deux_fichiers.py --sans-chrono --dater --sup-trou --lille-goal-unfilmed``) : écart du
    contrôle avec le tableau de score (tableau AU-DESSUS du score codé) alors que des buts de ces équipes ont été rejetés au
    dernier import (instant non daté, chrono invalide…) et ne sont pas comptés : le contrôle disait seulement « des buts
    des moments filmés manquent au codage ou y sont attribués à la mauvaise équipe », sans la cause connue (dite dans
    l'en-tête et le rappel du dernier import). La phrase ajoutée nomme ces buts rejetés ; le statut reste « écart » (le
    score codé reste faux tant qu'ils ne sont pas recodés). Côtés non prouvés par les noms lus, ou aucun but rejeté d'une
    équipe en dessous du tableau : check inchangé."""
    if not check or check.get("status") != "ecart" or not rejected or a_side not in ("left", "right"):
        return check
    try:
        l, r = int(ocr_score["left"]), int(ocr_score["right"])
        coded = {"A": int(coded_score["A"]), "B": int(coded_score["B"])}
        rej = {T: int(rejected.get(T) or 0) for T in ("A", "B")}
    except (KeyError, TypeError, ValueError, AttributeError):
        return check
    read = dict(zip(("A", "B"), (l, r) if a_side == "left" else (r, l)))
    lack = {T: read[T] - coded[T] for T in ("A", "B")}
    hit = [T for T in ("A", "B") if lack[T] > 0 and rej[T] > 0]
    if not hit:
        return check
    total = sum(rej[T] for T in hit)
    who = " et ".join(f"{rej[T]} {'but' if rej[T] == 1 else 'buts'} de {names.get(T, T)}" for T in hit)
    exact = all(lack[T] == rej[T] for T in hit) and all(lack[T] == 0 for T in ("A", "B") if T not in hit)
    reach = ("exactement l'écart avec le tableau" if exact else "tout ou partie de l'écart avec le tableau")
    note = (f"{who} {'rejeté' if total == 1 else 'rejetés'} au dernier import, {'non compté' if total == 1 else 'non comptés'} "
            f"dans le score codé : {'il' if total == 1 else 'ils'} peuvent expliquer {reach} — "
            + (f"le tableau lu affiche {board_longer}, plus que la durée de période réglée : corriger d'abord la durée de "
               f"période du match, puis réimporter le fichier — {'son' if total == 1 else 'leur'} chrono codé est sans doute juste."
               if board_longer else
               f"{'le' if total == 1 else 'les'} recoder (période, chrono) avant de conclure à un but oublié."))
    if total == 1:
        note = note.replace("il peuvent", "il peut")
    message = check['message']
    if exact:
        # P2-2605 (sonde 700) : « des buts des moments filmés manquent au codage ou y sont attribués à la mauvaise équipe »
        # affirmé juste avant « 1 but de Lille rejeté … peut expliquer exactement l'écart » : la cause connue suffit, la
        # phrase dit seulement d'où vient l'écart.
        for what in ("filmés", "capturés"):
            message = message.replace(f"des buts des moments {what} manquent au codage ou y sont attribués à la mauvaise "
                                      "équipe.", f"l'écart vient des moments {what}.")
    return dict(check, message=f"{message} {note}", rejected_goals=True)


def coded_score_at_reading(rows, second, margin_s=20, same_seconds=None):
    """P2-1490 : score codé au moment du dernier score relu au tableau (``second`` : instant vidéo de cette lecture),
    d'après l'instant vidéo (``video_s``) de chaque but codé (séance de tirs au but exclue).

    None si un but codé n'a pas d'instant vidéo, si un but est codé à ± ``margin_s`` de la lecture (le tableau peut
    changer quelques secondes après le but, l'instant codé est approximatif : indécidable). ``after`` = buts codés après la
    lecture (0 : tous les buts codés sont avant, le tableau aurait dû les montrer). Rien n'est écrit dans le codage.

    P2-1493 : ``same_seconds`` = instants des lectures sûres du MÊME score relu sans interruption jusqu'à la dernière
    (``latest_same_seconds`` des diagnostics) : quand un but est codé à ± ``margin_s`` de la dernière lecture, la plus
    récente de ces lectures à plus de ``margin_s`` de tout but codé est prise (``last`` = instant de la dernière lecture)."""
    try:
        at = float(second)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(at) or at < 0:
        return None
    last = at
    candidates = [at]
    for value in same_seconds or []:
        try:
            value = float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(value) and 0 <= value < at:
            candidates.append(value)
    candidates = sorted(set(candidates), reverse=True)
    goals = [e for e in split_shootout(rows or [])[0] if e.get("type") == "tir" and e.get("issue") == "but"]
    times = []
    for e in goals:
        try:
            video = float(e.get("video_s"))
        except (TypeError, ValueError):
            return None
        if not math.isfinite(video):
            return None
        times.append((video, e.get("equipe")))
    if not times:
        return None
    at = next((c for c in candidates if not any(abs(video - c) <= margin_s for video, _team in times)), None)
    if at is None:
        return None
    before = [team for video, team in times if video < at]
    after = len(times) - len(before)
    out = {"A": before.count("A"), "B": before.count("B"), "after": after, "second": at}
    if at != last:
        out["last"] = last
    return out


def _reading_at(reading_coded):
    """P2-1493 : instant de la lecture comparée, avec la dernière lecture du même score quand elle est plus tardive."""
    at = f"{float(reading_coded['second']):.0f} s"
    try:
        last = float(reading_coded.get("last"))
    except (TypeError, ValueError):
        return at
    return f"{at}, même score relu sans interruption jusqu'à {last:.0f} s" if math.isfinite(last) else at


def _reading_coded_check(check, coded_score, ocr_score, reading_coded, a_side, capture_short=None):
    """P2-1490 : contrôle « partiel » précisé (ou changé en écart) par le score codé au moment de la dernière lecture."""
    try:
        a, b = int(reading_coded["A"]), int(reading_coded["B"])
        after = int(reading_coded["after"])
        l, r = int(ocr_score["left"]), int(ocr_score["right"])
        ca, cb = int(coded_score["A"]), int(coded_score["B"])
    except (KeyError, TypeError, ValueError):
        return check
    if after < 0 or a + b + after != ca + cb:
        return check
    at = _reading_at(reading_coded)
    if a_side in ("left", "right"):
        read_a, read_b = (l, r) if a_side == "left" else (r, l)
        same = (read_a, read_b) == (a, b)
        above = (a > read_a or b > read_b) and not same
        order = "équipes placées d'après leurs noms lus sur le bandeau"
    else:
        same = sorted((l, r)) == sorted((a, b))
        above = not same and not ((a <= l and b <= r) or (a <= r and b <= l))
        order = "ordre des équipes à confirmer"
    goals = ("le but codé après ce moment n'est pas relu au tableau" if after == 1 else
             f"les {after} buts codés après ce moment ne sont pas relus au tableau")
    cause = "vidéo ou lecture du tableau arrêtée avant"
    if isinstance(capture_short, dict) and capture_short.get("txt"):  # P3-2191
        cause = (f"dernière capture du lien arrêtée avant ({capture_short['txt']}) : la suite n'est pas encore "
                 "mesurée plutôt que non filmée, recapturer le lien en entier")
    if same:
        return dict(check, reading_coded_match=True,
                    message=f"{check['message']} D'après les instants vidéo des buts codés, le codage donnait {a}–{b} à "
                            f"cette dernière lecture ({at}), comme le tableau ({order}) : {goals} ({cause}), le score "
                            f"final codé n'est donc pas vérifié par le tableau.")
    if above:
        return dict(check, status="ecart", reading_coded_match=False,
                    message=f"Écart à vérifier : dernier score relu au tableau à {at} : {l}–{r} ; d'après les instants "
                            f"vidéo des buts codés, le codage donnait déjà {a}–{b} à ce moment ({order}"
                            f"{'' if after else ' ; aucun but codé après'}), au-dessus du "
                            f"tableau : la lecture arrêtée avant la fin ne l'explique pas — but en trop, instant vidéo ou "
                            f"équipe d'un but codé, ou lecture du tableau à vérifier.")
    return dict(check, reading_coded_match=False,
                message=f"{check['message']} D'après les instants vidéo des buts codés, le codage donnait {a}–{b} à "
                        f"cette dernière lecture ({at}), différent du tableau ({l}–{r}, {order}) : instant vidéo ou "
                        f"équipe d'un but codé, ou lecture du tableau à vérifier.")


def _seen_until_reading(check, coded_score, ocr_score, start_score, reading_coded, a_side):
    """P2-1491 : vidéo commencée en cours de match, codage des moments filmés, écart : d'après les instants vidéo des buts
    codés, le codage à la dernière lecture du tableau (``reading_coded``) est comparé aux buts vus pendant la vidéo.
    Égal, avec des buts codés après → statut « partiel » ; différent → phrase ajoutée (statut « écart » inchangé) ;
    incalculable → None (contrôle inchangé)."""
    try:
        a, b, after = int(reading_coded["A"]), int(reading_coded["B"]), int(reading_coded["after"])
        at = _reading_at(reading_coded)
        ca, cb = int(coded_score["A"]), int(coded_score["B"])
        l, r = int(ocr_score["left"]), int(ocr_score["right"])
        sl, sr = int(start_score["left"]), int(start_score["right"])
        since = float(start_score.get("second") or 0)
    except (KeyError, TypeError, ValueError, AttributeError):
        return None
    dl, dr = l - sl, r - sr
    if sl + sr == 0 or dl < 0 or dr < 0 or after < 0 or a + b + after != ca + cb:
        return None
    if a_side in ("left", "right"):
        seen_a, seen_b = (dl, dr) if a_side == "left" else (dr, dl)
        same = (seen_a, seen_b) == (a, b)
        seen = f"+{seen_a} / +{seen_b} dans l'ordre du score codé (équipes placées d'après leurs noms lus sur le bandeau)"
    else:
        same = sorted((dl, dr)) == sorted((a, b))
        seen = f"+{dl} / +{dr} (ordre des équipes à confirmer)"
    before = sl + sr
    unfilmed = (f"{'le but marqué' if before == 1 else f'les {before} buts marqués'} avant le début de la vidéo "
                f"{'n’est' if before == 1 else 'ne sont'} pas dans le codage")
    if same and after >= 1:
        goals = ("le but codé après ce moment n'est pas relu au tableau" if after == 1 else
                 f"les {after} buts codés après ce moment ne sont pas relus au tableau")
        return dict(status="partiel", reading_coded_match=True, message=(
            f"Le codage correspond aux buts marqués pendant la vidéo jusqu'à la dernière lecture du tableau : le tableau "
            f"affichait déjà {sl}–{sr} à sa première lecture ({_fr_num(since)} s : vidéo commencée en cours de match), puis "
            f"{l}–{r} à {at}, soit {seen}, et d'après les instants vidéo des buts codés, le codage donnait {a}–{b} à ce "
            f"moment ; {goals} (vidéo ou lecture du tableau arrêtée avant) : le score codé ({ca}–{cb}) n'est donc pas "
            f"vérifié par le tableau ; {unfilmed}."))
    if same:
        return None
    base = str(check["message"]).replace("le codage incomplet peut l'expliquer.",
                                         "le codage incomplet peut en expliquer une partie.")
    return dict(check, reading_coded_match=False, message=(
        f"{base} D'après les instants vidéo des buts codés, le codage donnait {a}–{b} à la dernière lecture "
        f"du tableau ({at}{'' if after else ', aucun but codé après'}), alors que {seen} ont été marqués pendant la vidéo "
        f"jusque-là (tableau à {sl}–{sr} dès sa première lecture) : but en trop ou manquant, instant vidéo ou équipe d'un "
        f"but codé, ou lecture du tableau à vérifier."))


def _filmed_only_until_end(coded_score, ocr_score, start_score, end_score, a_side):
    """P2-1488 : vidéo commencée ET arrêtée en cours de match, codage des moments filmés prolongé après la fin de la vidéo :
    les buts codés jusqu'à la fin de la vidéo (``end_score``) égalent les buts vus (dernier score relu − score de départ)
    → statut « partiel » (les buts codés ensuite ne sont pas vérifiés), au lieu d'un écart. None sinon."""
    try:
        a, b = int(coded_score["A"]), int(coded_score["B"])
        l, r = int(ocr_score["left"]), int(ocr_score["right"])
        sl, sr = int(start_score["left"]), int(start_score["right"])
        since = float(start_score.get("second") or 0)
        ea, eb, after = int(end_score["A"]), int(end_score["B"]), int(end_score["after"])
        period, clock = int(end_score["period"]), float(end_score["clock"])
    except (KeyError, TypeError, ValueError, AttributeError):
        return None
    dl, dr = l - sl, r - sr
    if sl + sr == 0 or dl < 0 or dr < 0 or after < 1 or ea + eb + after != a + b:
        return None
    if a_side in ("left", "right"):
        if ((dl, dr) if a_side == "left" else (dr, dl)) != (ea, eb):
            return None
        order = "équipes placées d'après leurs noms lus sur le bandeau"
    else:
        if sorted((dl, dr)) != sorted((ea, eb)):
            return None
        order = "ordre des équipes à confirmer"
    before = sl + sr
    clock_txt = f"{int(clock // 60)}:{int(clock % 60):02d}"
    second = ocr_score.get("second")
    at = _ocr_place_at(ocr_score)
    waiting = _uncaptured_txt(end_score)  # P3-1614
    unseen = ("pas encore été vu" if waiting else "pas été filmé") if after == 1 else ("pas encore été vus" if waiting else "pas été filmés")
    goals = (f"le but codé après ce moment n'a {unseen}" if after == 1 else
             f"les {after} buts codés après ce moment n'ont {unseen}")
    return dict(status="partiel", filmed_until_end=True, message=(
        ("Le codage correspond aux buts marqués pendant les captures du lien, jusqu'à leur arrêt : le tableau affichait "
           f"déjà {sl}–{sr} à la première lecture" if waiting else  # lacune 600 : pas « la vidéo jusqu'à sa fin »
           f"Le codage correspond aux buts marqués pendant la vidéo jusqu'à sa fin : le tableau affichait déjà {sl}–{sr} à sa "
           "première lecture")
        + f" ({_fr_num(since)} s : vidéo commencée en cours de match), puis {l}–{r}{at}, soit +{dl} / +{dr} "
        f"({order}), et le codage donnait {ea}–{eb} au dernier chrono lu (P{period} {clock_txt}) ; {goals} "
        + (f"({waiting})" if waiting else "(vidéo arrêtée avant la fin du match)") + f" : le score codé ({a}–{b}) n'est donc pas vérifié par le tableau ; "
        f"{'le but marqué' if before == 1 else f'les {before} buts marqués'} avant le début de la vidéo "
        f"{'n’est' if before == 1 else 'ne sont'} pas dans le codage."))


def _video_start_seen_note(coded_score, ocr_score, start_score, a_side):
    """P2-1486 : phrase « buts marqués pendant la vidéo, différents du codage » (None si incalculable ou égal)."""
    try:
        a, b = int(coded_score["A"]), int(coded_score["B"])
        l, r = int(ocr_score["left"]), int(ocr_score["right"])
        sl, sr = int(start_score["left"]), int(start_score["right"])
        since = float(start_score.get("second") or 0)
    except (KeyError, TypeError, ValueError, AttributeError):
        return None
    dl, dr = l - sl, r - sr
    if sl + sr == 0 or dl < 0 or dr < 0:
        return None
    if a_side in ("left", "right"):
        da, db = (dl, dr) if a_side == "left" else (dr, dl)
        if (da, db) == (a, b):
            return None
        seen = f"+{da} / +{db} marqués pendant la vidéo dans l'ordre du score codé (équipes placées d'après leurs noms lus sur le bandeau)"
    else:
        if sorted((dl, dr)) == sorted((a, b)):
            return None
        seen = f"+{dl} / +{dr} marqués pendant la vidéo (ordre des équipes à confirmer)"
    return (f"Le tableau affichait déjà {sl}–{sr} à sa première lecture ({_fr_num(since)} s : vidéo commencée en cours de "
            f"match), soit {seen}, différent du codage ({a}–{b}) : si le codage ne couvre que les moments filmés, des buts "
            f"y manquent, y sont en trop ou sont attribués à la mauvaise équipe.")


def coded_score_at_video_start(rows, debut_video, period_s=PERIOD_S, overtime_s=None, margin_s=2):
    """P2-1487 : score codé à la première lecture d'une vidéo commencée en cours de match (``video_start_clock`` :
    période, chrono, score lu ``left`` / ``right``). None si un but codé n'a pas de chrono, si un but est codé à
    ± ``margin_s`` de ce moment, ou si aucun but n'est codé avant (codage des seuls moments filmés : P2-1461 / P2-1486)."""
    try:
        period, clock = int(debut_video["period"]), float(debut_video["clock"])
        left, right = int(debut_video["left"]), int(debut_video["right"])
    except (TypeError, ValueError, KeyError):
        return None
    if not 1 <= period <= 4 or clock < 0:
        return None
    from analytics.events import elapsed
    start = elapsed(period, clock, period_s, overtime_s)
    goals = [e for e in split_shootout(rows or [])[0] if e.get("type") == "tir" and e.get("issue") == "but"]
    if not goals or any(e.get("t") is None for e in goals):
        return None
    if any(abs(float(e["t"]) - start) <= margin_s for e in goals):
        return None
    before = [e for e in goals if float(e["t"]) < start]
    if not before:
        return None
    return {"A": sum(e.get("equipe") == "A" for e in before), "B": sum(e.get("equipe") == "B" for e in before),
            "period": period, "clock": clock, "second": debut_video.get("second"), "left": left, "right": right}


def _video_start_coded_note(start_coded, a_side):
    """P2-1487 : (phrase, score codé au début de la vidéo égal au tableau ?) ou None."""
    try:
        a, b = int(start_coded["A"]), int(start_coded["B"])
        l, r = int(start_coded["left"]), int(start_coded["right"])
        period, clock = int(start_coded["period"]), float(start_coded["clock"])
    except (KeyError, TypeError, ValueError):
        return None
    clock_txt = f"{int(clock // 60)}:{int(clock % 60):02d}"
    at = f", à {_fr_num(start_coded['second'])} s" if start_coded.get("second") is not None else ""
    moment = (f"À la première lecture du tableau (P{period} {clock_txt}{at} : vidéo commencée en cours de match, "
              f"tableau à {l}–{r})")
    if a_side in ("left", "right"):
        same = ((l, r) if a_side == "left" else (r, l)) == (a, b)
    else:
        same = sorted((l, r)) == sorted((a, b))
    if same:
        return (f"{moment}, le codage donnait {a}–{b}, comme le tableau : l'écart porte sur les buts marqués pendant "
                f"la vidéo.", True)
    return (f"{moment}, le codage donnait {a}–{b} : une partie de l'écart porte sur les buts d'avant la vidéo (chrono "
            f"ou équipe d'un but codé, ou lecture du tableau).", False)


def coded_score_at_video_end(rows, fin_video, period_s=PERIOD_S, overtime_s=None, margin_s=2):
    """P2-1484 : score codé au dernier chrono lu au tableau d'une vidéo arrêtée avant la fin du match
    (``services.analysis_diagnostics.video_end_unfilmed`` : période, chrono restant, instant vidéo).

    ``rows`` : événements de ``load_events`` (séance de tirs au but exclue). None si un but codé n'a pas de chrono, si un
    but est codé à ± ``margin_s`` de ce moment (avant ou après : indécidable à la seconde de lecture près), ou si aucun
    but n'est codé après ce moment (codage borné par la vidéo : contrôle habituel). Rien n'est écrit dans le codage."""
    try:
        period, clock = int(fin_video["period"]), float(fin_video["clock"])
    except (TypeError, ValueError, KeyError):
        return None
    if not 1 <= period <= 4 or clock < 0:
        return None
    from analytics.events import elapsed
    end = elapsed(period, clock, period_s, overtime_s)
    goals = [e for e in split_shootout(rows or [])[0] if e.get("type") == "tir" and e.get("issue") == "but"]
    if not goals or any(e.get("t") is None for e in goals):
        return None
    if any(abs(float(e["t"]) - end) <= margin_s for e in goals):
        return None
    before = [e for e in goals if float(e["t"]) < end]
    after = len(goals) - len(before)
    if not after:
        return None
    return {"A": sum(e.get("equipe") == "A" for e in before), "B": sum(e.get("equipe") == "B" for e in before),
            "after": after, "period": period, "clock": clock, "second": fin_video.get("second"),
            **({"uncaptured_parts": list(fin_video["uncaptured_parts"])} if fin_video.get("uncaptured_parts") else {}),  # P3-1614
            **({"capture_short": dict(fin_video["capture_short"])} if fin_video.get("capture_short") else {}),  # P3-1733
            **({"place": fin_video["place"]} if fin_video.get("place") else {})}  # P2-2532


def coding_bounded_by_video_end(rows, fin_video, period_s=PERIOD_S, overtime_s=None, margin_s=2):
    """P2-1507 : ``fin_video`` (``video_end_unfilmed`` : période, chrono, instant) si CHAQUE événement codé (séance de
    tirs au but exclue) a un chrono et tombe au plus tard ``margin_s`` après la fin de la vidéo (codage des seuls moments
    filmés) ; sinon None (événement sans chrono, codage prolongé après la vidéo : rien n'est affirmé)."""
    try:
        period, clock = int(fin_video["period"]), float(fin_video["clock"])
    except (TypeError, ValueError, KeyError):
        return None
    if not 1 <= period <= 4 or clock < 0:
        return None
    from analytics.events import elapsed
    end = elapsed(period, clock, period_s, overtime_s)
    events = split_shootout(rows or [])[0]
    if not events or any(e.get("t") is None or float(e["t"]) > end + margin_s for e in events):
        return None
    return {"period": period, "clock": clock, "second": fin_video.get("second"),
            **({"uncaptured_parts": list(fin_video["uncaptured_parts"])} if fin_video.get("uncaptured_parts") else {}),  # P3-1614
            **({"capture_short": dict(fin_video["capture_short"])} if fin_video.get("capture_short") else {}),  # P3-1733
            **({"place": fin_video["place"]} if fin_video.get("place") else {})}  # P2-2532


def _start_behind_previous(sheets, period, start, a_side, halves, team, prev_end=None):
    """P3-1760 / P3-1870 : première lecture confirmée de la période ``period`` (``start``) qui compte déjà MOINS de buts pour une
    équipe que le cumul des fichiers des périodes précédentes (côtés inconnus : quel que soit l'ordre). Renvoie (« lu en P2 8:00
    (1–0, première lecture de P2) », 1, 0, « la feuille de P1 ») ou None. P3-2010 : fin de la période précédente lue (``prev_end``,
    chrono à 0:00) elle aussi en retard → « lu à la fin de P1 (P1 0:00, 1–0) » (plus tôt, et aucun but ne peut la suivre dans P1)."""
    if prev_end:
        try:
            if int(prev_end.get("period")) == period - 1 and float(prev_end.get("clock")) <= 0:
                hit = _start_behind_previous(sheets, period, prev_end, a_side, halves, team)
                if hit:
                    _d, sl, sr, prev_lab = hit
                    return f"lu à la fin de P{period - 1} (P{period - 1} 0:00, {sl}–{sr})", sl, sr, prev_lab
        except (TypeError, ValueError, AttributeError):
            pass
    before = [g for e, _k, g in sheets if e < period]
    if not before:
        return None
    try:
        sl, sr = int(start["left"]), int(start["right"])
    except (KeyError, TypeError, ValueError):
        return None
    pa, pb = sum(g["A"] for g in before), sum(g["B"] for g in before)
    orders = [(sl, sr) if a_side == "left" else (sr, sl)] if a_side in ("left", "right") else [(sl, sr), (sr, sl)]
    if not all(oa < pa or ob < pb for oa, ob in orders):
        return None
    n = len(before)
    obj = "le tableau d'équipes" if team else ("la feuille" if n == 1 else "les feuilles")
    prev_lab = f"{obj} de " + (("MT1" if n == 1 else "MT1 + MT2") if halves else ("P1" if n == 1 else f"P1 à P{n}"))
    if sl + sr >= pa + pb:
        # P3-2001 (sonde 640) : 1–1 lu contre 2–0 au tableau d'équipes de P1 : même total, une seule équipe en retard —
        # « compte déjà moins de buts » se lisait comme un total plus faible.
        prev_lab += f" ({pa}–{pb}) pour une équipe"
    sc = start.get("clock")
    at = f"P{period} {int(sc // 60)}:{int(sc % 60):02d}" if isinstance(sc, (int, float)) else f"P{period}"
    return f"lu en {at} ({sl}–{sr}, première lecture de P{period})", sl, sr, prev_lab


def _sheet_periods_at_video_end(period, ocr_score, a_side, sheet_period_goals, waiting=True, clock=None, start=None,
                                prev_end=None):
    """P3-2782 (sonde 718) : ``sheet_period_goals['coded']`` = buts codés par quart (périodes où une action est codée) : quand le
    tableau lu en retard sur les fichiers des périodes précédentes (« le tableau lu en P2 1:30 (1–0, première lecture de P2)
    compte déjà moins de buts que la feuille de P1 ») compte, pour chaque équipe en retard, autant de buts que le codage de
    ces périodes (toutes codées ; côtés du bandeau prouvés ; score entier égal), c'est dit : « Le codage compte aussi 1–0 jusqu'à
    la fin de P1, comme ce tableau : la feuille est plutôt à vérifier. » (comme la page Statistiques, P3-2780 / P3-2781)."""
    goals = dict(sheet_period_goals or {})
    coded = goals.pop("coded", None)
    msg = _sheet_periods_other(period, ocr_score, a_side, goals, waiting, clock, start, prev_end)
    if (msg and coded and a_side in ("left", "right") and "compte déjà moins de buts que" not in msg
            and f"à la fin de P{period} (chrono à 0:00)" in msg):
        return _sheet_period_end_coded(msg, period, ocr_score, a_side, goals, coded)
    if not msg or not coded or a_side not in ("left", "right") or "compte déjà moins de buts que" not in msg:
        return msg
    try:
        base = {k: v for k, v in goals.items() if k != "other"}
        halves = bool(base.pop("halves", False))
        team = base.pop("doc", "feuille") == "tableau"
        sheets = sorted(((2 * int(k) if halves else int(k)), int(k), {T: int(v[T]) for T in ("A", "B")})
                        for k, v in base.items())
        behind = _start_behind_previous(sheets, period, start, a_side, halves, team, prev_end)
        if not behind:
            return msg
        _at, sl, sr, _lab = behind
        ba, bb = (sl, sr) if a_side == "left" else (sr, sl)
        before = [(e, g) for e, _k, g in sheets if e < period]
        end_q = max(e for e, _g in before)
        pa, pb = sum(g["A"] for _e, g in before), sum(g["B"] for _e, g in before)
        ca = cb = 0
        for q in range(1, end_q + 1):
            v = coded.get(q) if isinstance(coded, dict) else None
            if v is None:
                v = coded.get(str(q)) if isinstance(coded, dict) else None
            if not isinstance(v, dict):
                return msg
            ca, cb = ca + int(v["A"]), cb + int(v["B"])
    except (TypeError, ValueError, KeyError, AttributeError):
        return msg
    if (ca, cb) != (ba, bb):
        return msg
    checked = "le tableau d'équipes" if team else ("la feuille" if len(before) == 1 else "les feuilles")
    verb = "sont" if checked == "les feuilles" else "est"
    also = _other_same_upto(goals, end_q)  # P3-2831
    if also:
        checked, verb = checked + also, "sont"
    return (msg.rstrip() + f" Le codage compte aussi {sl}–{sr} jusqu'à la fin de P{end_q}, comme ce tableau : {checked} {verb} "
            "plutôt à vérifier.")


def _other_same_upto(goals, end_q):
    """P3-2831 (sonde 723 : feuilles par joueuse de période et tableau d'équipes tous deux Granville 2 – 0 Lille en P1, tableau de
    score lu et codage 1–0 à la fin de P1) : « … comme ce tableau : la feuille est plutôt à vérifier » taisait que L'AUTRE fichier
    importé (``goals['other']``, même découpage) compte exactement les mêmes buts par période jusqu'à P{end_q}, donc le même
    écart. Renvoie « et le tableau d'équipes (même score jusqu'à P1) » / « et les feuilles par joueuse (…) » ou ''."""
    try:
        other = (goals or {}).get("other")
        if not isinstance(other, dict):
            return ""
        halves = bool(goals.get("halves"))
        if bool(other.get("halves")) != halves:
            return ""
        keys = [int(k) for k in goals if k not in ("halves", "doc", "other", "coded")
                and (2 * int(k) if halves else int(k)) <= int(end_q)]
        if not keys:
            return ""
        for k in keys:
            a = goals.get(k, goals.get(str(k)))
            b = other.get(k, other.get(str(k)))
            if not isinstance(a, dict) or not isinstance(b, dict) or any(int(a[T]) != int(b[T]) for T in ("A", "B")):
                return ""
        # chaque période de P1 à P{end_q} doit être comptée (pas de trou)
        if sorted(keys) != list(range(1, max(keys) + 1)):
            return ""
    except (TypeError, ValueError, KeyError, AttributeError):
        return ""
    who = "les feuilles par joueuse" if goals.get("doc") == "tableau" else "le tableau d'équipes"
    return f" et {who} (même score jusqu'à {'MT' if halves else 'P'}{max(keys)})"


def _sheet_period_end_coded(msg, period, ocr_score, a_side, goals, coded):
    """P3-2802 (sonde 720 `sonde_youtube_capture.py --vitesse 1 --lien-doublon --feuilles mt-juste --tableaux ecart --xml
    --duree 8`) : « Buts du tableau d'équipes de P1 : 2–1, alors que le tableau de score affichait 1–1 à la fin de P1 (chrono à
    0:00) : à vérifier (tableau d'équipes ou lecture du tableau de score). » taisait que le codage de P1 compte aussi 1–1,
    comme le tableau lu (la page Statistiques le dit, P3-2780). Toutes les périodes 1…p codées, côtés du bandeau prouvés,
    score entier égal → « Le codage compte aussi 1–1 jusqu'à la fin de P1, comme le tableau lu : le tableau d'équipes est
    plutôt à vérifier. » Sinon : message inchangé. Rien n'est corrigé."""
    try:
        l, r = int(ocr_score["left"]), int(ocr_score["right"])
        ba, bb = (l, r) if a_side == "left" else (r, l)
        ca = cb = 0
        for q in range(1, int(period) + 1):
            v = coded.get(q) if isinstance(coded, dict) else None
            if v is None:
                v = coded.get(str(q)) if isinstance(coded, dict) else None
            if not isinstance(v, dict):
                return msg
            ca, cb = ca + int(v["A"]), cb + int(v["B"])
    except (TypeError, ValueError, KeyError, AttributeError):
        return msg
    if (ca, cb) != (ba, bb):
        return msg
    team = goals.get("doc") == "tableau"
    many = not team and msg.lstrip().startswith("Buts des feuilles")
    checked = "le tableau d'équipes" if team else ("les feuilles" if many else "la feuille")
    verb = "sont" if many else "est"
    also = _other_same_upto(goals, period)  # P3-2831
    if also:
        checked, verb = checked + also, "sont"
    return (msg.rstrip() + f" Le codage compte aussi {l}–{r} jusqu'à la fin de P{period}, comme le tableau lu : {checked} "
            f"{verb} plutôt à vérifier.")


def _sheet_periods_other(period, ocr_score, a_side, sheet_period_goals, waiting=True, clock=None, start=None,
                         prev_end=None):
    """P2-2674 : enveloppe de ``_sheet_periods_core`` — ``sheet_period_goals['other']`` (buts par période de L'AUTRE fichier
    importé, ``{'halves': bool, période: {'A','B'}}``) : quand la feuille contrôlée s'écarte du dernier score lu et que l'autre
    fichier, cumulé jusqu'à la même fin de période, compte exactement ce score, c'est dit (« le tableau d'équipes de P1 à P2
    compte 2–1, comme le tableau : la feuille est plutôt à vérifier »). Rien n'est corrigé."""
    goals = dict(sheet_period_goals or {})
    other = goals.pop("other", None)
    msg = _sheet_periods_core(period, ocr_score, a_side, goals, waiting, clock, start, prev_end)
    if not msg or not other or not msg.lstrip().startswith("Buts "):
        return msg
    try:
        o_halves = bool(other.get("halves"))
        o = sorted(((2 * int(k) if o_halves else int(k)), {T: int(v[T]) for T in ("A", "B")})
                   for k, v in other.items() if k != "halves")
        halves = bool(goals.get("halves"))
        mine_end = max((2 * int(k) if halves else int(k)) for k in goals if k not in ("halves", "doc")
                       and (2 * int(k) if halves else int(k)) <= period)
        upto = [g for e, g in o if e <= period]
        if not upto or max(e for e, _g in o if e <= period) != mine_end:
            return msg
        oa, ob = sum(g["A"] for g in upto), sum(g["B"] for g in upto)
        l, r = int(ocr_score["left"]), int(ocr_score["right"])
    except (TypeError, ValueError, KeyError, AttributeError):
        return msg
    if a_side in ("left", "right"):
        agree = ((l, r) if a_side == "left" else (r, l)) == (oa, ob)
    else:
        agree = oa == ob == l == r
    if not agree:
        return msg
    try:  # P3-2773 : la feuille contrôlée compte déjà comme le tableau lu (« comme le tableau à ce moment ») : rien à ajouter
        mine = [v for k, v in goals.items() if k not in ("halves", "doc")
                and (2 * int(k) if halves else int(k)) <= mine_end]
        ma, mb = sum(int(v["A"]) for v in mine), sum(int(v["B"]) for v in mine)
        if (ma, mb) == (oa, ob):
            return msg
    except (TypeError, ValueError, KeyError, AttributeError):
        pass
    team = goals.get("doc") == "tableau"
    o_lab = ("la feuille par joueuse" if team else "le tableau d'équipes") + (
        f" jusqu'à la fin de MT{mine_end // 2}" if o_halves else (" de P1" if mine_end == 1 else f" de P1 à P{mine_end}"))
    verb = "compte"
    if team and not o_halves and mine_end > 1:  # P3-2861 : feuilles par joueuse de période en attente (P2-2852), au pluriel
        o_lab, verb = f"les feuilles par joueuse de P1 à P{mine_end} reçues (pas encore additionnées)", "comptent"
    return (msg + f" {o_lab[0].upper() + o_lab[1:]} {verb} {oa}–{ob}, comme le tableau de score lu : "
            f"{'le tableau d’équipes' if team else 'la feuille'} est plutôt à vérifier.")


def _sheet_periods_core(period, ocr_score, a_side, sheet_period_goals, waiting=True, clock=None, start=None,
                        prev_end=None):
    """P3-1617 : feuilles par joueuse de période (``{période: {'A','B'}}``, clés 1–4, ou ``{'halves': True, 1: …, 2: …}`` pour
    MT1 / MT2) cumulées jusqu'à la période où la vidéo / les captures s'arrêtent, comparées au dernier score lu ; buts des
    feuilles suivantes « pas encore vus ». None si aucune feuille ne finit avec cette période ou si un cumul manque."""
    goals = dict(sheet_period_goals or {})
    halves = bool(goals.pop("halves", False))
    # P3-1720 : buts par période d'un tableau de totaux par équipe importé seul (``{'doc': 'tableau', …}``) : nommé comme tel.
    team = goals.pop("doc", "feuille") == "tableau"
    one_doc, many_docs = ("du tableau d'équipes", "du tableau d'équipes") if team else ("de la feuille", "des feuilles")
    doc_short = "tableau d'équipes" if team else "feuille"
    board = "le tableau de score" if team else "le tableau"
    try:
        l, r = int(ocr_score["left"]), int(ocr_score["right"])
        sheets = sorted(((2 * int(k) if halves else int(k)), int(k), {T: int(v[T]) for T in ("A", "B")})
                        for k, v in goals.items())
    except (KeyError, TypeError, ValueError, AttributeError):
        return None
    keys = [k for _e, k, _g in sheets]
    if keys != list(range(1, len(keys) + 1)) or period not in [e for e, _k, _g in sheets]:
        return None
    upto = [g for e, _k, g in sheets if e <= period]
    rest = [(k, g) for e, k, g in sheets if e > period]
    a, b = sum(g["A"] for g in upto), sum(g["B"] for g in upto)
    last = len(upto)
    lab = (f"{one_doc} de MT1" if last == 1 else f"{many_docs} de MT1 + MT2") if halves else (
        f"{one_doc} de P1" if last == 1 else f"{many_docs} de P1 à P{last}")
    if a_side in ("left", "right"):
        same = ((l, r) if a_side == "left" else (r, l)) == (a, b)
    else:
        same = sorted((l, r)) == sorted((a, b))
    if not same:
        # P3-1693 : tableau qui compte déjà PLUS de buts pour une équipe que les feuilles jusqu'à la fin de cette période : un but
        # marqué après la dernière lecture ne l'explique pas (un score ne redescend pas) — seule la feuille ou la lecture.
        if a_side in ("left", "right"):
            ba, bb = (l, r) if a_side == "left" else (r, l)
            ahead = ba > a or bb > b
        else:
            ahead = not ((l <= a and r <= b) or (r <= a and l <= b))
        if ahead:
            return (f" Buts {lab} : {a}–{b}, alors que {board} affichait déjà {l}–{r} à ce moment : à vérifier ({doc_short} "
                    f"ou lecture du {board[3:]} ; {board} compte déjà plus de buts que {'le' if team else 'la'} {doc_short} "
                    f"jusqu'à la fin de P{period}, un but marqué après la dernière lecture ne l'explique pas).")
        behind = _start_behind_previous(sheets, period, start, a_side, halves, team, prev_end)  # P3-1760 / P3-2010
        if clock is not None and clock <= 0:  # P3-1722 : fin de la période lue (chrono à 0:00) : aucun but ne peut la suivre
            # P3-1870 (lacune 626) : tableau déjà en retard sur les fichiers des périodes précédentes à la première lecture de
            # la période : l'écart apparaît avant (dit plus bas / dans l'en-tête) — renvoyer à ce moment.
            since = ""
            if behind:
                at, sl, sr, prev_lab = behind
                since = (f" L'écart apparaît avant P{period} : {board} {at} "
                         f"compte déjà moins de buts que {prev_lab}.")
            return (f" Buts {lab} : {a}–{b}, alors que {board} affichait {l}–{r} à la fin de P{period} (chrono à 0:00) : à "
                    f"vérifier ({doc_short} ou lecture du {board[3:]}).{since}")
        # P3-1751 : buts qui manquent au tableau absents de la feuille de la période de l'arrêt (ils sont sur une feuille
        # antérieure) : un but marqué à la fin de cette période ne les explique pas — seule la feuille ou la lecture.
        stop_k, stop_g = next(((k, g) for e, k, g in sheets if e == period), (None, None))
        if stop_g is not None:
            orders = [(l, r) if a_side == "left" else (r, l)] if a_side in ("left", "right") else [(l, r), (r, l)]
            fits = [a - ba <= stop_g["A"] and b - bb <= stop_g["B"] for ba, bb in orders if ba <= a and bb <= b]
            if fits and not any(fits):
                stop_lab = f"MT{stop_k}" if halves else f"P{period}"
                art = "le" if team else "la"
                # P3-2070 (sonde 647) : 2 buts manquent (Granville en P1, Lille en P2) : celui de Lille EST sur le fichier de P2 et
                # peut suivre la dernière lecture — ne dire « ne l'explique pas » que du nombre qui dépasse (même compte pour
                # chaque ordre possible des côtés, sinon phrase générale).
                split = {((a - ba) + (b - bb), max(0, a - ba - stop_g["A"]) + max(0, b - bb - stop_g["B"]))
                         for ba, bb in orders if ba <= a and bb <= b}
                if len(split) == 1:
                    miss, odd = next(iter(split))
                    if 0 < odd < miss:
                        rest_n = miss - odd
                        no = (f"1 n'est pas sur {art} {doc_short} de {stop_lab} (un but marqué à la fin de P{period} après la "
                              "dernière lecture ne l'explique pas)") if odd == 1 else (
                              f"{odd} ne sont pas sur {art} {doc_short} de {stop_lab} (un but marqué à la fin de P{period} après "
                              "la dernière lecture ne les explique pas)")
                        yes = (f"l'autre, sur {art} {doc_short} de {stop_lab}, peut avoir été marqué après la dernière lecture"
                               if rest_n == 1 else f"les {rest_n} autres, sur {art} {doc_short} de {stop_lab}, peuvent avoir "
                               "été marqués après la dernière lecture")
                        return (f" Buts {lab} : {a}–{b}, alors que {board} affichait {l}–{r} à ce moment : à vérifier "
                                f"({doc_short} ou lecture du {board[3:]} ; sur les {miss} buts qui manquent au {board[3:]}, "
                                f"{no} ; {yes}).")
                return (f" Buts {lab} : {a}–{b}, alors que {board} affichait {l}–{r} à ce moment : à vérifier ({doc_short} "
                        f"ou lecture du {board[3:]} ; les buts qui manquent au {board[3:]} ne sont pas sur {art} {doc_short} de "
                        f"{stop_lab}, un but marqué à la fin de P{period} après la dernière lecture ne les explique pas).")
        # P3-1760 (lacune 615) : tableau lu au début de la période de l'arrêt (première lecture confirmée) qui compte déjà MOINS de
        # buts pour une équipe que les feuilles des périodes précédentes : un but marqué à la fin de cette période ne l'explique
        # pas (le manque est d'avant) — seule la feuille ou la lecture (côtés inconnus : quel que soit l'ordre).
        if behind:
            at, sl, sr, prev_lab = behind
            return (f" Buts {lab} : {a}–{b}, alors que {board} affichait {l}–{r} à ce moment : à vérifier ({doc_short} "
                    f"ou lecture du {board[3:]} ; {board} {at} compte "
                    f"déjà moins de buts que {prev_lab}, un but "
                    f"marqué à la fin de P{period} après la dernière lecture ne l'explique pas).")
        # P3-1750 (sonde du passage 615) : captures du lien arrêtées (partie pas encore capturée, ou recapturée trop courte) :
        # la première cause est l'attendue — le dire, sans rien affirmer (la feuille ou la lecture peuvent aussi se tromper).
        pending = ""
        if waiting:
            why = f" ({waiting})" if isinstance(waiting, str) and waiting else ""
            pending = (f" Les captures du lien s'arrêtent avant la fin de P{period}{why} : un but marqué après la dernière "
                       "lecture peut simplement ne pas encore avoir été vu.")
        return (f" Buts {lab} : {a}–{b}, alors que {board} affichait {l}–{r} à ce moment : à vérifier (but marqué "
                f"à la fin de P{period} après la dernière lecture, {doc_short} ou lecture du {board[3:]}).{pending}")
    later = sum(g["A"] + g["B"] for _k, g in rest)
    tail = ""

    def of(items):
        names = ", ".join((f"MT{k}" if halves else f"P{k}") for k, _g in items)
        return (one_doc if len(items) == 1 else many_docs) + f" de {names}"
    if rest and not later:
        tail = f" ; aucun but {of(rest)}"
    elif rest:
        # P3-1640 (sonde du passage 604) : vidéo vraiment arrêtée : buts suivants « pas filmés » (« pas encore vus » : captures
        # du lien en attente) ; seules les feuilles qui ont des buts sont nommées, les autres dites sans but.
        scored = [(k, g) for k, g in rest if g["A"] + g["B"]]
        empty = [(k, g) for k, g in rest if not g["A"] + g["B"]]
        seen = ("pas encore été vu" if waiting else "pas été filmé") + ("" if later == 1 else "s")
        tail = (f" ; {'le but' if later == 1 else f'les {later} buts'} {of(scored)} n'{'a' if later == 1 else 'ont'} {seen}"
                + (f" (aucun but {of(empty)})" if empty else ""))
    return f" Buts {lab} : {a}–{b}, comme {board} à ce moment{tail}."


def _sheet_periods_none_after(period, ocr_score, a_side, sheet_period_goals):
    """P3-1780 (lacune 617) : fichiers de période qui couvrent le match et ne comptent AUCUN but après la période où la vidéo
    (ou les captures) s'arrête, alors que leur cumul jusqu'à cette période diffère du dernier score lu : « les buts marqués
    ensuite n'ont pas été filmés » serait contredit par ces fichiers. Renvoie (« les feuilles de P3, P4 », « P3, P4 ») ou None."""
    goals = {k: v for k, v in (sheet_period_goals or {}).items() if k not in ("other", "coded")}  # P2-2783
    halves = bool(goals.pop("halves", False))
    team = goals.pop("doc", "feuille") == "tableau"
    try:
        l, r = int(ocr_score["left"]), int(ocr_score["right"])
        sheets = sorted(((2 * int(k) if halves else int(k)), int(k), {T: int(v[T]) for T in ("A", "B")})
                        for k, v in goals.items())
    except (KeyError, TypeError, ValueError, AttributeError):
        return None
    keys = [k for _e, k, _g in sheets]
    if keys != list(range(1, len(keys) + 1)) or period not in [e for e, _k, _g in sheets] or len(keys) != (2 if halves else 4):
        return None
    rest = [(k, g) for e, k, g in sheets if e > period]
    if not rest or any(g["A"] + g["B"] for _k, g in rest):
        return None
    a = sum(g["A"] for e, _k, g in sheets if e <= period)
    b = sum(g["B"] for e, _k, g in sheets if e <= period)
    same = (((l, r) if a_side == "left" else (r, l)) == (a, b)) if a_side in ("left", "right") else sorted((l, r)) == sorted((a, b))
    if same:
        return None
    names = ", ".join((f"MT{k}" if halves else f"P{k}") for k, _g in rest)
    doc = "le tableau d'équipes" if team else ("la feuille" if len(rest) == 1 else "les feuilles")
    return f"{doc} de {names}", names


def _half_quarter_sheets_note(clock, ocr_score, a_side, sheet_period_goals):
    """P2-2852 (sonde 725 `sonde_youtube_capture.py --debut 30 --vitesse 1 --lille-saut --feuilles q12 --tableaux mt-ecart --xlsx
    classeur-equipes --avant-capture --duree 7`) : tableau d'équipes de mi-temps contrôlé, vidéo arrêtée à la fin de P1 : « seuls
    des buts marqués en P2 (non filmée) peuvent expliquer l'écart, sinon le tableau d'équipes ou la lecture du tableau de score »
    taisait que les feuilles par joueuse de P1 et P2 reçues (en attente de P3, P4 : ``sheet_period_goals['other']`` par quart)
    comptent en P1 le score lu à la fin de P1 et aucun but en P2. Côtés du bandeau prouvés seulement. Renvoie la phrase ou ''."""
    goals = sheet_period_goals or {}
    other = goals.get("other")
    if not (goals.get("halves") and goals.get("doc") == "tableau" and isinstance(other, dict)) or other.get("halves"):
        return ""
    if a_side not in ("left", "right") or clock is None or float(clock) > 0:
        return ""
    try:
        l, r = int(ocr_score["left"]), int(ocr_score["right"])
        p1 = {T: int(other[1][T]) for T in ("A", "B")}
        p2 = {T: int(other[2][T]) for T in ("A", "B")}
    except (KeyError, TypeError, ValueError, AttributeError):
        return ""
    ba, bb = (l, r) if a_side == "left" else (r, l)
    if (p1["A"], p1["B"]) != (ba, bb) or p2["A"] + p2["B"]:
        return ""
    return (f" Les feuilles par joueuse de P1 et P2 reçues (pas encore additionnées) comptent {ba}–{bb} en P1, comme le tableau "
            "lu à la fin de P1, et aucun but en P2 : le tableau d'équipes de MT1 est plutôt à vérifier (rien n'est corrigé).")


def _goals_txt(n):
    return f"{n} but" + ("s" if n > 1 else "")


def _mid_p1_quarter_sheets_note(clock, ocr_score, a_side, sheet_period_goals, team_names, at_txt, later):
    """P2-2860 (sonde 726 `sonde_youtube_capture.py --sans-but-lille --feuilles q12 --tableaux mt-ecart --duree 8`, lacune 725 (2)) :
    tableau d'équipes de mi-temps contrôlé, vidéo arrêtée EN COURS de P1 (chrono lu > 0) : « seuls des buts marqués à la fin de P1
    ou en P2 peuvent expliquer l'écart » valait pour les deux équipes, alors que les feuilles par joueuse de P1 et P2 reçues (en
    attente) départagent équipe par équipe : but de la feuille de P1 absent du tableau lu et compté aussi par le tableau d'équipes
    → marqué dans la fin de P1 non filmée (cohérent) ; feuilles égales au tableau lu mais tableau d'équipes au-dessus → l'un des
    deux fichiers est à vérifier. Seulement si au moins une équipe est ainsi expliquée (côtés prouvés, noms connus). '' sinon."""
    goals = sheet_period_goals or {}
    other = goals.get("other")
    if not (goals.get("halves") and goals.get("doc") == "tableau" and isinstance(other, dict)) or other.get("halves"):
        return ""
    if a_side not in ("left", "right") or clock is None or float(clock) <= 0 or not team_names:
        return ""
    try:
        l, r = int(ocr_score["left"]), int(ocr_score["right"])
        p1 = {T: int(other[1][T]) for T in ("A", "B")}
        p2 = {T: int(other[2][T]) for T in ("A", "B")}
        mt1 = goals.get(1, goals.get("1"))
        team = {T: int(mt1[T]) for T in ("A", "B")}
        names = {T: str(team_names[T]) for T in ("A", "B")}
    except (KeyError, TypeError, ValueError, AttributeError):
        return ""
    board = dict(zip(("A", "B"), (l, r) if a_side == "left" else (r, l)))
    if any(p1[T] < board[T] for T in ("A", "B")):
        return ""
    parts, explained = [], False
    for T in ("A", "B"):
        sheets = p1[T] + p2[T]
        extra = p1[T] - board[T]
        if sheets == team[T] and extra > 0:
            explained = True
            parts.append(f"pour {names[T]}, {'le but' if extra == 1 else f'les {extra} buts'} de la feuille de P1 absent"
                         f"{'s' if extra > 1 else ''} du tableau lu {at_txt} peu{'ven' if extra > 1 else ''}t avoir été "
                         f"marqué{'s' if extra > 1 else ''} dans la fin de P1 ({later}), comme le compte aussi le tableau "
                         "d'équipes de MT1")
        elif sheets != team[T]:
            how = ("autant que le tableau lu en P1, et aucun autre d'après la feuille dans la fin de P1"
                   if extra == 0 else f"dont {_goals_txt(extra)} en P1 non vu{'s' if extra > 1 else ''} au tableau lu")
            parts.append(f"pour {names[T]}, les feuilles comptent {_goals_txt(sheets)} en MT1 ({how}), le tableau d'équipes "
                         f"de MT1 en compte {team[T]} : l'un des deux fichiers est à vérifier")
    if not explained:
        return ""
    return (f" Les feuilles par joueuse de P1 et P2 reçues (pas encore additionnées) comptent {p1['A']}–{p1['B']} en P1 et "
            f"{p2['A']}–{p2['B']} en P2 : " + " ; ".join(parts) + " (rien n'est corrigé).")


def _sheet_half_none_after(period, ocr_score, a_side, sheet_period_goals):
    """P3-1810 (lacune 620) : vidéo (ou captures) arrêtée en P1, fichiers de MI-TEMPS complets (MT1, MT2) dont celui de MT2 ne
    compte aucun but, cumul de MT1 différent du dernier score lu mais qui peut le compléter (aucune équipe déjà au-dessus au
    tableau) : les buts qui manquent ne peuvent venir que de la fin de P1 et de P2 (MT1), pas de P3 / P4. Renvoie (« le tableau
    d'équipes de MT2 », « le tableau d'équipes ») ou None (P3-1780 couvre les arrêts en fin de mi-temps)."""
    goals = {k: v for k, v in (sheet_period_goals or {}).items() if k not in ("other", "coded")}  # P2-2783
    if not goals.pop("halves", False) or period != 1:
        return None
    team = goals.pop("doc", "feuille") == "tableau"
    try:
        l, r = int(ocr_score["left"]), int(ocr_score["right"])
        mt = {int(k): {T: int(v[T]) for T in ("A", "B")} for k, v in goals.items()}
    except (KeyError, TypeError, ValueError, AttributeError):
        return None
    if sorted(mt) != [1, 2] or mt[2]["A"] + mt[2]["B"]:
        return None
    a, b = mt[1]["A"], mt[1]["B"]
    orders = [(l, r) if a_side == "left" else (r, l)] if a_side in ("left", "right") else [(l, r), (r, l)]
    if any((x, y) == (a, b) for x, y in orders) or not any(x <= a and y <= b for x, y in orders):
        return None
    return ("le tableau d'équipes de MT2" if team else "la feuille de MT2"), ("le tableau d'équipes" if team else "la feuille")


def _sheet_video_end_check(check, video_end, ocr_score=None, a_side=None, sheet_period_goals=None, sheet_goals=None,
                           team_names=None):
    """P2-1615 : contrôle feuille de totaux / tableau quand ``video_end`` (``video_end_unfilmed`` du diagnostic : période,
    chrono, instant, parties du lien pas encore capturées) dit que la vidéo, ou les captures du lien YouTube, s'arrêtent
    avant la fin du match. « partiel » : la phrase vague « la lecture du tableau peut s'arrêter avant la fin du match »
    devient la cause connue ; « concordant » : le total égal au dernier score lu ne vérifie pas la fin du match. Statut
    inchangé ; écart : inchangé."""
    try:
        period, clock = int(video_end["period"]), float(video_end["clock"])
    except (KeyError, TypeError, ValueError):
        return check
    clock_txt = f"{int(clock // 60)}:{int(clock % 60):02d}"
    at = (f", à {video_end['place']}" if video_end.get("place") else  # P2-2532 : match en plusieurs liens
          f", à {_fr_num(video_end['second'])} s" if video_end.get("second") is not None else "")
    waiting = _uncaptured_txt(video_end)
    where = f"dernier chrono lu au tableau : P{period} {clock_txt}{at}" + (f" ; {waiting}" if waiting else "")
    msg = str(check.get("message", ""))
    vague = "la lecture du tableau peut s'arrêter avant la fin du match."
    if check.get("status") == "partiel" and msg.endswith(vague):
        stop = "les captures du lien s'arrêtent" if waiting else "la vidéo s'arrête"
        unseen = "n'ont pas encore été vus" if waiting else "n'ont pas été filmés"
        none_after = _sheet_periods_none_after(period, ocr_score, a_side, sheet_period_goals)  # P3-1780
        if none_after:
            later = ("non filmée" if not waiting or _later_beyond_links(video_end)  # P3-2274
                     else "pas encore capturée")
            later += "s" if "," in none_after[1] else ""
            if waiting and _later_beyond_links(video_end):
                later += " : dans aucun lien du match"
            msg = (msg[:-len(vague)] + f"{stop} avant la fin du match ({where}) ; d'après {none_after[0]}, aucun but n'est "
                   f"marqué après P{period} : l'écart ne vient pas de {none_after[1]} ({later}), le total de la feuille "
                   "n'est pas vérifié par le tableau.")
        elif _sheet_half_none_after(period, ocr_score, a_side, sheet_period_goals):  # P3-1810
            half_doc, half_short = _sheet_half_none_after(period, ocr_score, a_side, sheet_period_goals)
            later = "pas encore capturée" if waiting else "non filmée"
            when = f"en P2 ({later})" if clock <= 0 else f"à la fin de P1 ou en P2 ({later}s)"
            msg = (msg[:-len(vague)] + f"{stop} avant la fin du match ({where}) ; d'après {half_doc}, aucun but n'est marqué "
                   f"après P2 : seuls des buts marqués {when} peuvent expliquer l'écart, sinon {half_short} ou la lecture "
                   f"du tableau{' de score' if 'équipes' in half_short else ''} ; le total de la feuille n'est donc pas vérifié par le tableau.")
            msg += _half_quarter_sheets_note(clock, ocr_score, a_side, sheet_period_goals)  # P2-2852
            msg += _mid_p1_quarter_sheets_note(clock, ocr_score, a_side, sheet_period_goals, team_names,  # P2-2860
                                               at[2:] if at else "", later)
        else:
            msg = (msg[:-len(vague)] + f"{stop} avant la fin du match ({where}) : les buts marqués ensuite {unseen}, le total "
                   "de la feuille n'est donc pas vérifié par le tableau.")
        msg += _sheet_periods_at_video_end(period, ocr_score, a_side, sheet_period_goals, waiting or False, clock, video_end.get("period_start"), video_end.get("prev_period_end")) or ""  # P3-1617
        return dict(check, message=msg, video_end=True)
    if check.get("status") == "concordant":
        stop = "captures du lien arrêtées avant la fin du match" if waiting else "vidéo arrêtée avant la fin du match"
        msg = (f"{msg} Tableau relu seulement jusqu'à P{period} {clock_txt}{at} ({stop}"
               + (f" ; {waiting}" if waiting else "") + ") : d'après la feuille, aucun "
               "but n'est marqué ensuite ; la fin du match n'est pas vérifiée par le tableau.")
        msg += _sheet_periods_at_video_end(period, ocr_score, a_side, sheet_period_goals, waiting or False, clock, video_end.get("period_start"), video_end.get("prev_period_end")) or ""  # P3-1617
        return dict(check, message=msg, video_end=True)
    if check.get("status") == "ecart":
        note = _sheet_ecart_video_end_note(sheet_goals, ocr_score, a_side, where, waiting)  # P3-1701
        if note:
            msg = f"{msg} {note}"
            msg += _sheet_periods_at_video_end(period, ocr_score, a_side, sheet_period_goals, waiting or False, clock, video_end.get("period_start"), video_end.get("prev_period_end")) or ""
            return dict(check, message=msg, video_end=True)
    return check


def _sheet_ecart_video_end_note(sheet_goals, ocr_score, a_side, where, waiting):
    """P3-1701 : écart feuille de totaux / tableau quand la vidéo (ou les captures du lien) s'arrête avant la fin du match et
    qu'une équipe a plus de buts sur la feuille qu'au dernier tableau lu : les buts marqués ensuite peuvent l'expliquer, jamais
    l'équipe qui en a déjà plus au tableau (un score ne redescend pas). Avant, l'arrêt n'était pas dit pour un écart (P2-1615 :
    partiel / concordant seulement). Tableau seulement au-dessus de la feuille : rien ajouté (l'arrêt n'y change rien, P2-1615).
    Rien n'est corrigé ; statut inchangé."""
    try:
        l, r = int(ocr_score["left"]), int(ocr_score["right"])
        a, b = int(sheet_goals["A"]), int(sheet_goals["B"])
    except (KeyError, TypeError, ValueError):
        return None
    stop = "les captures du lien s'arrêtent" if waiting else "la vidéo s'arrête"
    unseen = "pas encore vus" if waiting else "non filmés"
    head = f"{stop[0].upper()}{stop[1:]} avant la fin du match ({where}) : "
    if a_side not in ("left", "right"):
        if not ((l < a or r < b) and (r < a or l < b)):  # dans chaque ordre, une équipe au-dessus du tableau sur la feuille
            return None
        return (head + f"des buts marqués ensuite, {unseen}, peuvent expliquer qu'une équipe ait plus de buts sur la feuille "
                "qu'au tableau, pas que l'autre en ait déjà plus au tableau que sur la feuille (quel que soit l'ordre des "
                "équipes ; un score ne redescend pas).")
    ra, rb = (l, r) if a_side == "left" else (r, l)
    pair = lambda x, y: f"l'équipe à {x} au tableau et {y} sur la feuille"  # noqa: E731
    ahead = [pair(x, y) for x, y in ((ra, a), (rb, b)) if x > y]
    behind = [pair(x, y) for x, y in ((ra, a), (rb, b)) if x < y]
    if not (ahead and behind):
        return None
    return (head + f"des buts marqués ensuite, {unseen}, peuvent expliquer l'écart de {behind[0]}, pas celui de "
            f"{ahead[0]} (un score ne redescend pas).")


def _later_beyond_links(end):
    """P3-2274 : ``capture_short.later_beyond_links`` (dernière vidéo du match capturée courte sans assez de lien restant
    pour finir la période en cours) : les périodes suivantes ne sont dans aucun lien du match (non filmées)."""
    try:
        return bool(((end or {}).get("capture_short") or {}).get("later_beyond_links"))
    except AttributeError:
        return False


def _uncaptured_txt(end):
    """P3-1614 : « partie 3 du lien pas encore capturée » (captures YouTube arrêtées avant les dernières parties, P2-1612),
    sinon « » (la vidéo s'arrête vraiment là)."""
    try:
        waiting = [int(n) for n in (end or {}).get("uncaptured_parts") or []]
        short = str(((end or {}).get("capture_short") or {}).get("txt") or "")
    except (TypeError, ValueError, AttributeError):
        return ""
    if not waiting:
        return short  # P3-1733 : capture courte de la dernière partie / du lien : pas encore mesuré, pas « non filmé »
    many = len(waiting) > 1
    return (f"{'parties' if many else 'partie'} {', '.join(str(n) for n in waiting)} du lien pas encore "
            f"capturée{'s' if many else ''}")


def _missing_after_video_end_note(missing_periods, video_end):
    """P2-1507 : fin de phrase remplaçant « : le codage incomplet peut l'expliquer. » (None si une période non codée est
    avant ou pendant la période de la fin de la vidéo)."""
    try:
        period, clock = int(video_end["period"]), float(video_end["clock"])
        missing = [int(p) for p in missing_periods]
    except (KeyError, TypeError, ValueError):
        return None
    if not missing or min(missing) <= period:
        return None
    clock_txt = f"{int(clock // 60)}:{int(clock % 60):02d}"
    at = (f", à {video_end['place']}" if video_end.get("place") else  # P2-2532 : match en plusieurs liens
          f", à {_fr_num(video_end['second'])} s" if video_end.get("second") is not None else "")
    waiting = _uncaptured_txt(video_end)
    if waiting and _later_beyond_links(video_end):  # P3-2274 : périodes suivantes dans aucun lien du match
        return (f", non {'filmée' if len(missing) < 2 else 'filmées'} (dans aucun lien du match : captures arrêtées à "
                f"P{period} {clock_txt}{at}, dernier chrono lu au tableau ; {waiting}) : "
                f"{'elle n’explique' if len(missing) < 2 else 'elles n’expliquent'} pas cet écart. Le codage s'arrête avec "
                "les captures : des buts des moments capturés manquent au codage ou y sont attribués à la mauvaise équipe.")
    if waiting:  # P3-1614 : captures du lien arrêtées avant les dernières parties : pas « non filmée »
        return (f", pas encore {'mesurée' if len(missing) < 2 else 'mesurées'} (captures arrêtées à P{period} {clock_txt}{at}, "
                f"dernier chrono lu au tableau ; {waiting}) : {'elle n’explique' if len(missing) < 2 else 'elles n’expliquent'} "
                "pas cet écart. Le codage s'arrête avec les captures : des buts des moments capturés manquent au codage ou y "
                "sont attribués à la mauvaise équipe.")
    return (f", non {'filmée' if len(missing) < 2 else 'filmées'} (vidéo arrêtée à P{period} {clock_txt}{at}, dernier "
            f"chrono lu au tableau) : {'elle n’explique' if len(missing) < 2 else 'elles n’expliquent'} pas cet écart. "
            "Le codage s'arrête avec la vidéo : des buts des moments filmés manquent au codage ou y sont attribués à la "
            "mauvaise équipe.")


def _video_end_note(end_score, ocr_score, a_side):
    """P2-1484 : (phrase, score codé à la fin de la vidéo égal au tableau ?) ou None."""
    try:
        a, b, after = int(end_score["A"]), int(end_score["B"]), int(end_score["after"])
        period, clock = int(end_score["period"]), float(end_score["clock"])
        l, r = int(ocr_score["left"]), int(ocr_score["right"])
    except (KeyError, TypeError, ValueError):
        return None
    clock_txt = f"{int(clock // 60)}:{int(clock % 60):02d}"
    at = (f", à {end_score['place']}" if end_score.get("place") else  # P2-2532
          f", à {_fr_num(end_score['second'])} s" if end_score.get("second") is not None else "")
    waiting = _uncaptured_txt(end_score)  # P3-1614
    moment = (f"À la fin des captures du lien (dernier chrono lu au tableau : P{period} {clock_txt}{at} ; {waiting})"
              if waiting else f"À la fin de la vidéo (dernier chrono lu au tableau : P{period} {clock_txt}{at})")
    if a_side in ("left", "right"):
        same = ((l, r) if a_side == "left" else (r, l)) == (a, b)
    else:
        same = sorted((l, r)) == sorted((a, b))
    unseen = ("pas encore été vu" if waiting else "pas été filmé") if after == 1 else ("pas encore été vus" if waiting else "pas été filmés")
    goals = (f"le but codé après ce moment n'a {unseen}" if after == 1 else
             f"les {after} buts codés après ce moment n'ont {unseen}")
    if same:
        return (f"{moment}, le codage donnait {a}–{b}, comme le tableau : {goals}"
                + ("" if waiting else " (vidéo arrêtée avant la fin du match)")
                + ", le score final codé n'est donc pas vérifié par le tableau.", True)
    late = ""
    if after:  # P2-1538 : buts codés après l'arrêt de la vidéo : ils n'expliquent pas l'écart à ce moment
        late = (f" ; le but codé après ce moment n'a {unseen} et n'explique pas cet écart" if after == 1 else
                f" ; les {after} buts codés après ce moment n'ont {unseen} et n'expliquent pas cet écart")
    return (f"{moment}, le codage donnait {a}–{b}, alors que le tableau affichait {l}–{r} : à vérifier (chrono ou "
            f"équipe d'un but codé, ou lecture du tableau){late}.", False)


def _uncertain_match_note(coded_score, later_uncertain, a_side, source):
    """P2-1478 : phrase « lectures plus récentes, moins sûres, égales au score codé » (None si aucune ne correspond)."""
    try:
        a, b = int(coded_score['A']), int(coded_score['B'])
    except (KeyError, TypeError, ValueError):
        return None
    for item in sorted(later_uncertain or [], key=lambda v: -float((v or {}).get("second") or 0)):
        try:
            l, r, count = int(item["left"]), int(item["right"]), int(item.get("count") or 0)
        except (KeyError, TypeError, ValueError):
            continue
        if count < 2:
            continue
        if a_side in ("left", "right"):
            ok = ((l, r) if a_side == "left" else (r, l)) == (a, b)
        else:
            ok = sorted((l, r)) == sorted((a, b))
        if ok:
            lab = "au total de la feuille importée" if source == "feuille" else "au score codé"
            until = f", jusqu'à {_fr_num(item['second'])} s" if item.get("second") is not None else ""
            return (f"Des lectures plus récentes, moins sûres (confiance < 65 %), affichent {l}–{r} ({count} fois{until}) : "
                    f"cela correspond {lab}, à vérifier sur la vidéo (non retenu comme score).")
    return None


def _ocr_place_at(ocr_score):
    """« à 180 s » (instant de la dernière lecture du tableau) ; P2-2532 : match YouTube en plusieurs liens (``place`` du
    diagnostic) : « à 179,9 s de la chronologie du match (89,9 s de la vidéo 2) » — il n'y a pas une vidéo de 180 s."""
    place = (ocr_score or {}).get("place")
    if place:
        return f" à {place}"
    second = (ocr_score or {}).get("second")
    return f" à {float(second):.0f} s" if second is not None else ""


def _score_check(coded_score, ocr_score, shootout=None, missing_periods=None, source="codage", a_side=None, start_score=None):
    lab = "total de la feuille importée" if source == "feuille" else "score codé"
    where = "dans la feuille de totaux" if source == "feuille" else "dans le codage"
    if not coded_score or not ocr_score:
        return None
    try:
        coded = sorted((int(coded_score['A']), int(coded_score['B'])))
        read = sorted((int(ocr_score['left']), int(ocr_score['right'])))
    except (KeyError, TypeError, ValueError):
        return None
    second = ocr_score.get('second')
    at = _ocr_place_at(ocr_score)
    if shootout and coded != read:
        try:
            with_so = sorted((int(coded_score['A']) + int(shootout['A']['buts']),
                              int(coded_score['B']) + int(shootout['B']['buts'])))
        except (KeyError, TypeError, ValueError):
            with_so = None
        if with_so == read and a_side in ("left", "right"):
            # P2-578 : côtés prouvés par les noms lus → la paire tirs au but inclus est comparée dans l'ordre.
            l, r = int(ocr_score['left']), int(ocr_score['right'])
            read_a, read_b = (l, r) if a_side == "left" else (r, l)
            so_a = int(coded_score['A']) + int(shootout['A']['buts'])
            so_b = int(coded_score['B']) + int(shootout['B']['buts'])
            if (read_a, read_b) == (so_a, so_b):
                return dict(status='concordant', message=f"Le tableau ({l}–{r}{at}) correspond au score codé tirs au but "
                                                         f"inclus ; score du match codé : {coded_score['A']}–{coded_score['B']} "
                                                         f"(équipes placées d'après leurs noms lus sur le bandeau).")
            return dict(status='ecart', message=f"Écart à vérifier : le tableau affiche {l}–{r}{at} ; d'après les noms lus "
                                                f"sur le bandeau, cela fait {read_a}–{read_b} dans l'ordre du {lab} tirs au but "
                                                f"inclus ({so_a}–{so_b}) : les buts semblent attribués à l'équipe inverse {where}.")
        if with_so == read:
            return dict(status='concordant', message=f"Le tableau ({read[0]}–{read[1]}{at}) correspond au score codé "
                                                     f"tirs au but inclus ; score du match codé : {coded_score['A']}–{coded_score['B']} "
                                                     f"(ordre des équipes à confirmer).")
    if coded == read and a_side in ("left", "right"):
        l, r, a, b = int(ocr_score['left']), int(ocr_score['right']), int(coded_score['A']), int(coded_score['B'])
        read_a, read_b = (l, r) if a_side == "left" else (r, l)
        if (read_a, read_b) == (a, b):
            return dict(status='concordant', message=f"Le {lab} correspond au dernier score relu au tableau{at} "
                                                     f"({l}–{r}, équipes placées d'après leurs noms lus sur le bandeau).")
        return dict(status='ecart', message=f"Écart à vérifier : le tableau affiche {l}–{r}{at} ; d'après les noms lus "
                                            f"sur le bandeau, cela fait {read_a}–{read_b} dans l'ordre du {lab} "
                                            f"({a}–{b}) : les buts semblent attribués à l'équipe inverse {where}.")
    if coded == read:
        return dict(status='concordant', message=f"Le {lab} correspond au dernier score relu au tableau{at} "
                                                 f"({read[0]}–{read[1]}, ordre des équipes à confirmer).")
    l, r, a, b = int(ocr_score['left']), int(ocr_score['right']), int(coded_score['A']), int(coded_score['B'])
    seen = _goals_seen_in_video(l, r, a, b, start_score, a_side, at) if source != "feuille" else None
    if seen:
        return seen
    if a_side in ("left", "right"):
        # P2-578 : côtés prouvés par les noms lus → « partiel » / « au-dessus » jugés dans l'ordre des équipes : un score
        # lu sous le score codé mais pour l'équipe inverse n'est pas une lecture arrêtée tôt, c'est un écart.
        read_a, read_b = (l, r) if a_side == "left" else (r, l)
        placed = (f"d'après les noms lus sur le bandeau, cela fait {read_a}–{read_b} dans l'ordre du {lab} ({a}–{b})")
        if read_a <= a and read_b <= b:
            # P2-1478 : « en dessous pour chaque équipe » était dit aussi quand une équipe est égale (1–0 lu, 1–1 codé).
            below = ("en dessous pour chaque équipe" if read_a < a and read_b < b else
                     "égal pour une équipe, en dessous pour l'autre")
            return dict(status='partiel', message=f"Dernier score relu au tableau{at} : {l}–{r} ; {placed}, {below} : "
                                                  f"la lecture du tableau peut s'arrêter avant la fin du match.")
        if missing_periods and read_a >= a and read_b >= b:
            periods = ', '.join(map(str, missing_periods))
            # P2-1507 : « au-dessus pour chaque équipe » était dit aussi quand une équipe est égale (1–1 lu, 1–0 codé).
            above = ("au-dessus pour chaque équipe" if read_a > a and read_b > b else
                     "égal pour une équipe, au-dessus pour l'autre")
            return dict(status='ecart', message=f"Écart à vérifier : le tableau affiche {l}–{r}{at} ; {placed}, {above} "
                                                f"; {'période' if len(missing_periods) < 2 else 'périodes'} "
                                                f"{periods} sans événement codé : le codage incomplet peut l'expliquer.")
        return dict(status='ecart', message=f"Écart à vérifier : le tableau affiche {l}–{r}{at} ; {placed} : des buts "
                                            f"manquent ou sont attribués à la mauvaise équipe {where}.")
    if (l <= a and r <= b) or (l <= b and r <= a):
        return dict(status='partiel', message=f"Dernier score relu au tableau{at} : {l}–{r}, en dessous du {lab} "
                                              f"({a}–{b}) : la lecture du tableau peut s'arrêter avant la fin du match.")
    if missing_periods and ((l >= a and r >= b) or (l >= b and r >= a)):
        # P1-60 : tableau au-dessus du score codé alors que des périodes ne sont pas codées — l'écart reste à vérifier,
        # mais la cause probable est le codage incomplet, pas une erreur d'attribution.
        periods = ', '.join(map(str, missing_periods))
        return dict(status='ecart', message=f"Écart à vérifier : le tableau affiche {l}–{r}{at}, au-dessus du score codé "
                                            f"({a}–{b}) ; {'période' if len(missing_periods) < 2 else 'périodes'} {periods} sans événement codé : le codage incomplet "
                                            f"peut l'expliquer.")
    return dict(status='ecart', message=f"Écart à vérifier : le tableau affiche {l}–{r}{at}, incompatible avec le "
                                        f"{lab} ({a}–{b}) : des buts manquent ou sont attribués à la mauvaise équipe {where}.")


def _season_2025_words():
    """P1-893 : depuis juillet 2025, la possession dure 28 s (30 s avant) et l'exclusion 18 s (20 s avant) : chaque mot connu
    avec l'ancienne durée (« 30s violation », « Exclusion 20 s ») est lu de même avec la nouvelle. Avant, « 28 s » ou
    « Exclusion 18 s » étaient « type inconnu » : pertes et exclusions des matchs récents rejetées. L'ancienne écriture reste
    lue. La remise à 18 s du temps de possession (« reset 18 ») n'est pas une statistique, comme « reset 20 »."""
    pairs = ((re.compile(r'(?<!\d)30(?!\d)'), '28'), (re.compile(r'(?<!\d)20(?!\d)'), '18'))
    for words in (TYPE_SYNONYMS, UNCOUNTED_TYPES, ISSUE_SYNONYMS, POSSESSION_ISSUE_VARIANTS, FOUL_ISSUE_EXCLUSION):
        for word in list(words):
            for old, new in pairs:
                other = old.sub(new, word)
                if other == word or word == 'fin_30s':
                    continue
                if isinstance(words, dict):
                    words.setdefault(other, words[word])
                else:
                    words.add(other)


def _romance_words_p1_897():
    """P1-897 : journaux d'actions ESPAGNOLS et ITALIENS (et mots français restants) : « Lanzamiento » (le mot du règlement
    espagnol pour « tir »), « Uomo in più » / « Hombre de más » (supériorité), « Falta en ataque », « Fallo semplice »… étaient
    « type inconnu » ou « situation inconnue » : ligne entière rejetée, but compris, alors que l'anglais et le français étaient
    lus. Mots à double sens refusés AVEC la raison. Jamais à la place d'une entrée existante (setdefault)."""
    global EXCLUSION_DEFINITIVE_TYPES, _FAILED_SHOT_WORDS
    up = ('uomo_in_piu', 'uomini_in_piu', 'hombre_de_mas', 'jugador_de_mas', 'jugadora_de_mas', 'superioridad',
          'superioridad_numerica', 'superiorita', 'superiorita_numerica', 'h+', 'double_sup', 'double_superiorite')
    down = ('uomo_in_meno', 'hombre_de_menos', 'jugador_de_menos', 'jugadora_de_menos', 'inferioridad',
            'inferioridad_numerica', 'inferiorita', 'inferiorita_numerica', 'h-', 'homme_-')
    counter = ('contraataque', 'contra_ataque', 'contropiede', 'controfuga', 'ripartenza')
    placed = ('ataque_estatico', 'ataque_posicional', 'attacco_schierato', 'attacco_posizionale')
    direct = ('falta_directa', 'tiro_directo', 'tiro_diretto', 'tiro_libre', 'punizione')
    for words, sit in ((up, 'superiorite'), (down, 'inferiorite'), (counter, 'contre_attaque'), (placed, 'jeu_place'),
                       (direct, 'coup_franc')):
        for w in words:
            SITUATION_SYNONYMS.setdefault(w, sit)
            SITUATION_ONLY_TYPES.setdefault(w, sit)
            SITUATION_SHOT_TYPES.setdefault(w, sit)
    for words, sit in ((up, 'superiorite'), (down, 'inferiorite')):
        for w in words[:-2]:
            for link in ('_', '_en_', '_in_', '_con_'):
                COMPOSITE_TYPES.setdefault(f'gol{link}{w}', ('tir', 'but', sit))
                for shot in ('tiro', 'lanzamiento'):
                    SITUATION_SHOT_TYPES.setdefault(f'{shot}{link}{w}', sit)
    for w in ('tir_direct', 'tir_sur_faute_directe'):
        SITUATION_SHOT_TYPES.setdefault(w, 'coup_franc')
    for words, sit in ((('sur_penalty',), 'penalty'),
                       (('igualdad', 'igualdad_numerica', 'parita', 'parita_numerica', 'posicional'), 'jeu_place')):
        for w in words:
            SITUATION_SYNONYMS.setdefault(w, sit)
    COMPOSITE_TYPES.setdefault('gol_de_contra', ('tir', 'but', 'contre_attaque'))
    for w in ('but_sur_corner', 'gol_de_corner', 'gol_da_corner', 'goal_from_corner'):
        COMPOSITE_TYPES.setdefault(w, ('tir', 'but', ''))
    for w in ('barre_transversale', 'poste'):
        COMPOSITE_TYPES.setdefault(w, ('tir', 'poteau', ''))

    types = {
        'tir': ('lanzamiento', 'lanzamientos'),
        'faute': ('falta', 'faltas', 'falta_ordinaria', 'faltas_ordinarias', 'falta_simple', 'fallo_semplice', 'falli_semplici',
                  'fallo_ordinario', 'falli_ordinari'),
        'exclusion': ('falta_de_expulsion', 'fallo_da_espulsione', 'expulsion_en_contra', 'expulsion_temporal',
                      'espulsione_temporanea', 'expulsion_20', 'expulsion_20s', 'expulsion_20_s', 'expulsion_20_segundos',
                      'espulsione_20', 'espulsione_20s', 'espulsione_20_s', 'espulsione_20_secondi', 'expulsion_definitiva',
                      'espulsione_definitiva', 'exclusion_commise', 'exclusions_commises', 'espulsione_causata'),
        'penalty_concede': ('falta_de_penalti', 'fallo_da_rigore', 'rigore_causato', 'penalti_en_contra', 'penalty_commis'),
        'perte': ('fuorigioco', 'fuera_de_juego', 'palla_affondata', 'palla_sotto', 'balon_hundido', 'pelota_hundida',
                  'ballon_enfonce', 'balle_enfoncee', 'mal_pase', 'pase_malo', 'pase_fallado', 'passaggio_sbagliato',
                  'pase_interceptado', 'passaggio_intercettato',
                  '30_segundos', '30_secondi', 'treinta_segundos', 'trenta_secondi', 'infrazione_30_secondi',
                  'violazione_30_secondi', 'violacion_30_segundos', 'violacion_de_30_segundos', 'posesion_agotada'),
        'interception': ('robo_de_balon', 'robos_de_balon', 'robo_de_pelota', 'vol_de_balle', 'vol_de_ballon'),
        'contre': ('tapon', 'tapones'),
        'sprint': ('palla_al_centro_vinta', 'sprint_iniziale_vinto', 'sprint_inicial_ganado'),
    }
    for dst, words in types.items():
        for w in words:
            TYPE_SYNONYMS.setdefault(w, dst)
    for w in ('expulsion_a_favor', 'expulsion_forzada', 'espulsione_a_favore'):
        EARNED_TYPES.setdefault(w, 'exclusion')
    for w in ('penalti_a_favor', 'penalti_forzado', 'rigore_a_favore'):
        EARNED_TYPES.setdefault(w, 'penalty_concede')
    OFFENSIVE_FOUL_TYPES.update({'falta_en_ataque', 'falta_de_ataque', 'falta_ofensiva', 'fallo_in_attacco',
                                 'fallo_di_attacco', 'fallo_offensivo', 'fallo_di_sfondamento', 'sfondamento',
                                 'passage_en_force', 'sturmerfoul'})
    BRUTALITY_TYPES.update({'brutalidad', 'brutalita', 'brutalitat'})
    EXCLUSION_DEFINITIVE_TYPES = EXCLUSION_DEFINITIVE_TYPES | {'expulsion_definitiva', 'espulsione_definitiva'}
    SPRINT_LOST_TYPES.update({'sprint_perso', 'sprint_persi', 'sprint_perdido', 'sprints_perdidos', 'palla_al_centro_persa'})
    SAVE_TYPES.update({'parada_portera', 'parada_de_portera', 'parada_de_la_portera', 'parata_portiere'})
    ASSIST_TYPES.update({'passe_de', 'vorlage'})
    PENALTY_SHOT_TYPES.update({'lanzamiento_de_penalti', 'lanzamiento_penalti'})
    for w in ('chandelle', 'tir_en_chandelle', 'palombella', 'tiro_a_palombella', 'tiro_di_palombella', 'tir_sur_lob',
              'lanzamiento_de_vaselina'):
        SHOT_TECHNIQUE_TYPES.setdefault(w, 'lob')
    for w in ('tiro_de_boya', 'tiro_boya', 'boya_shot', 'lanzamiento_de_boya', 'tiro_dal_centroboa', 'tiro_centroboa',
              'centroboa_shot'):
        SHOT_ZONE_TYPES.setdefault(w, 'pointe')
    for w, dst in (('muro', 'contre'), ('murato', 'contre'), ('realizzato', 'but'), ('realizzata', 'but'), ('segnato', 'but'),
                   ('marcado', 'but'), ('anotado', 'but'), ('convertido', 'but')):
        ISSUE_SYNONYMS.setdefault(w, dst)
    failed = {'fallada', 'fallido', 'fallida', 'fallito', 'fallita', 'sbagliata', 'errado', 'errada', 'errato', 'fallo'}
    for w in failed:
        AMBIGUOUS_SHOT_ISSUES.setdefault(w, 'arrêté ou hors cadre ?')
    _FAILED_SHOT_WORDS = _FAILED_SHOT_WORDS | failed

    refused = {
        'carton': ('tarjeta', 'tarjeta_amarilla', 'tarjeta_roja', 'cartellino', 'cartellino_giallo', 'cartellino_rosso'),
        'rebond': ('rebote', 'rebotes', 'rebote_ofensivo', 'rebote_defensivo', 'rimbalzo', 'rimbalzi'),
        'corner': ('saque_de_esquina', "calcio_d'angolo", 'calcio_d_angolo', 'angolo', 'saque_de_puerta', 'saque_neutral'),
        'own_goal': ('autogol', 'autorete', 'gol_en_propia', 'gol_en_propia_puerta'),
        'substitution': ('cambio', 'cambios', 'cambi', 'sustitucion', 'sustituciones', 'sostituzione', 'sostituzioni'),
        'faute_personnelle': ('falta_grave', 'faltas_graves', 'falta_personal', 'faltas_personales', 'fallo_grave',
                              'falli_gravi', 'fallo_personale', 'falli_personali', 'faute_majeure', 'fautes_majeures'),
        'but_refuse': ('gol_anulado', 'gol_annullato'),
    }
    for like, words in refused.items():
        for w in words:
            UNCOUNTED_TYPES.setdefault(w, UNCOUNTED_TYPES[like])
    for w in ('expulsion_recibida', 'expulsiones_recibidas', 'espulsione_subita', 'espulsioni_subite'):
        UNCOUNTED_TYPES.setdefault(w, "exclusion « recibida » / « subita » : reçue par la joueuse fautive ou obtenue sur "
                                      "l'adversaire, selon les feuilles ? — jamais deviné, écrire « exclusion commise » ou "
                                      "« exclusion obtenue »")
    for w in ('fallo', 'falli'):
        UNCOUNTED_TYPES.setdefault(w, "« fallo » : faute (italien) ou tir raté (espagnol) ? — jamais deviné, écrire « faute » "
                                      "ou « tir » avec son issue")
    for w in ('fin_de_possession', 'fin_de_posesion', 'fine_possesso'):
        UNCOUNTED_TYPES.setdefault(w, "fin de possession sans sa cause : tir, perte de balle ou fin du temps de possession ? — "
                                      "écrire la cause (« perte », « tir », « 28 secondes »…)")


def _club_words_p1_899():
    """P1-899 : écritures de club FRANÇAISES encore refusées « type inconnu » (ligne perdue, buts compris) : « Buts », « But à
    égalité », « Penalty transformé », « Arrêt GB », « PDB », « Hors-jeu », « Temps mort demandé »… Les mots à double sens
    (« PB », « Exclusion adverse », « 3e faute », « Attaque ») sont refusés AVEC la raison."""
    for w in ('buts', 'but_normal', 'but_jeu', 'but_dans_le_jeu', 'tir_converti', 'tir_marque'):
        COMPOSITE_TYPES.setdefault(w, ('tir', 'but', ''))
    for w in ('a_egalite', 'a_egalite_numerique', 'en_egalite', 'en_egalite_numerique'):
        COMPOSITE_TYPES.setdefault(f'but_{w}', ('tir', 'but', 'jeu_place'))
        SITUATION_SHOT_TYPES.setdefault(f'tir_{w}', 'jeu_place')
        SITUATION_SYNONYMS.setdefault(w, 'jeu_place')
    for w in ('but_cf', 'but_cfd'):
        COMPOSITE_TYPES.setdefault(w, ('tir', 'but', 'coup_franc'))
    for w in ('penalty_transforme', 'penalty_reussi', 'penalty_converti', 'penalty_inscrit', '5m_transforme', '5m_reussi',
              'penalite_marquee', 'penalite_transformee'):
        COMPOSITE_TYPES.setdefault(w, ('tir', 'but', 'penalty'))
    TYPE_SYNONYMS.setdefault('penalite', 'penalty')
    SAVE_TYPES.update({'arret_gb', 'arrets_gb', 'arret_gk', 'arret_gardien_de_but', 'parade_gardienne', 'parade_gardien'})
    ASSIST_TYPES.update({'passe_d', 'passes_d'})
    OFFENSIVE_FOUL_TYPES.update({'faute_attaque', 'fautes_attaque', 'faute_en_attaque_placee'})
    for dst, words in {
            'perte': ('pdb', 'hors_jeu', 'offside', 'fin_30s', 'fin_28s', 'fin_des_30_s', 'fin_des_28_s', 'fin_des_30s',
                      'fin_des_28s', 'fin_des_30_secondes', 'fin_des_28_secondes', 'fin_de_possession_30s'),
            'interception': ('interception_defensive', 'interceptions_defensives', 'interception_defense'),
            'contre': ('contre_defensif', 'contres_defensifs', 'bloc_defensif', 'blocs_defensifs', 'contre_de_tir',
                       'contre_defense'),
            'temps_mort': ('temps_mort_demande', 'temps_mort_pris', 'tps_mort', 'temps_morts_demandes'),
            'faute': ('faute_commise', 'fautes_commises', 'faute_sifflee', 'faute_defensive'),
            'exclusion': ('exclusion_temp', 'exclu_temporaire', 'exclu_definitif', 'exclue_definitive',
                          'exclue_definitivement')}.items():
        for w in words:
            TYPE_SYNONYMS.setdefault(w, dst)
    global EXCLUSION_DEFINITIVE_TYPES
    EXCLUSION_DEFINITIVE_TYPES = EXCLUSION_DEFINITIVE_TYPES | {'exclu_definitif', 'exclue_definitive', 'exclue_definitivement'}
    for w in ('faute_grave_provoquee', 'faute_grave_obtenue'):
        EARNED_TYPES.setdefault(w, 'exclusion')
    for w in ('detourne', 'intercepte'):
        AMBIGUOUS_SHOT_ISSUES.setdefault(w, 'arrêté par la gardienne, contré ou hors cadre ?')
    for why, words in (
            ("abréviation « PB » : perte de balle ou passe ? — jamais devinée, écrire « perte »", ('pb',)),
            ("abréviation « PD » : passe décisive ou penalty obtenu ? — jamais devinée, écrire le mot entier", ('pd',)),
            ("abréviation « INT » : interception ? — écrire « interception »", ('int',)),
            ("« interceptée » seul : tir ou passe interceptés par l'adversaire, ou interception de la joueuse ? — jamais deviné, "
             "écrire « perte » ou « interception »", ('interceptee', 'intercepte')),
            ("« exclusion adverse » : bonnet de l'adversaire exclue ou de la joueuse qui l'a provoquée ? — écrire « exclusion » sur "
             "la ligne de l'adversaire, ou « exclusion obtenue » sur celle de la joueuse qui l'a provoquée",
             ('exclusion_adverse', 'exclusion_adversaire')),
            ("« attaque » : une possession, dont l'issue est inconnue — écrire « possession » avec son issue (but, tir, perte…)",
             ('attaque', 'attaques'))):
        for w in words:
            UNCOUNTED_TYPES.setdefault(w, why)
    for w in ('3e_faute', '3eme_faute', 'troisieme_faute', '3_fautes', '3e_exclusion', '3eme_exclusion', 'troisieme_exclusion'):
        UNCOUNTED_TYPES.setdefault(w, "troisième faute personnelle : exclusion ou penalty concédé ? — jamais deviné, écrire « "
                                      "exclusion définitive » ou « penalty concédé »")
    for w in ('entre_deux_gagne', 'entre_deux_perdu', 'jet_neutre_gagne'):
        UNCOUNTED_TYPES.setdefault(w, UNCOUNTED_TYPES['entre_deux'])
    for w in ('carton_jaune_coach', 'carton_rouge_coach', 'carton_jaune_entraineur', 'carton_rouge_entraineur', 'carton_banc'):
        UNCOUNTED_TYPES.setdefault(w, UNCOUNTED_TYPES['carton'])


def _club_words_p0_956():
    """P0-956 : autres écritures courtes, avant « type inconnu »."""
    for w in ('a_cote', 'au_dessus', 'par_dessus'):
        COMPOSITE_TYPES.setdefault(w, ('tir', 'hors_cadre', ''))
    FAILED_SHOT_TYPES.update({'manque', 'manquee', 'rate', 'ratee', 'loupe', 'tir_loupe'})
    for w in ('excl._20s', 'excl_20s', 'excl', 'excl.', 'ex_20s', 'ex._20s'):
        TYPE_SYNONYMS.setdefault(w, 'exclusion')
    global EXCLUSION_DEFINITIVE_TYPES
    EXCLUSION_DEFINITIVE_TYPES = EXCLUSION_DEFINITIVE_TYPES | {'ex_def', 'ex._def', 'excl_def', 'excl._def'}
    for w in ('ex_def', 'ex._def', 'excl_def', 'excl._def'):
        TYPE_SYNONYMS.setdefault(w, 'exclusion')
    for w in ('jaune', 'rouge'):
        UNCOUNTED_TYPES.setdefault(w, UNCOUNTED_TYPES['carton'])
    for w in ('recup', 'recups', 'recup_balle'):
        UNCOUNTED_TYPES.setdefault(w, UNCOUNTED_TYPES['recuperation'])
    for w in ('fin', 'debut', 'fin_du_match', 'coup_d_envoi', "coup_d'envoi"):
        UNCOUNTED_TYPES.setdefault(w, UNCOUNTED_TYPES['mi_temps'])
    UNCOUNTED_TYPES.setdefault('coin', UNCOUNTED_TYPES['corner'])
    UNCOUNTED_TYPES.setdefault('bp', "abréviation « BP » : ballon perdu ou ballon pris ? — jamais devinée, écrire « perte » ou « interception »")


_club_words_p0_956()
_romance_words_p1_897()
_club_words_p1_899()
_season_2025_words()
