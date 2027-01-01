"""Journal d'événements codés -> statistiques de match water-polo.

Format CSV (une ligne par événement, séparateur ',' ou ';') :
  periode, chrono, equipe, joueur, type, issue, situation, x, y, joueur2, video_s, note

  periode  : 1-4 (5+ = prolongations) ; séance de tirs au but : situation = tirs_au_but
             (ou periode = TAB à l'import). Les tirs au but ne comptent PAS dans le score ni
             dans les statistiques du match (règle World Aquatics) : ils sont rapportés à part.
  chrono   : temps RESTANT dans la période 'mm:ss' (comme le tableau d'affichage)
  equipe   : A ou B (noms définis dans le rapport)
  type     : possession | tir | passe | duel | relance | faute | exclusion | penalty_concede |
             perte | interception | contre | sprint | temps_mort | entree | sortie
  passe    : joueur = passeuse, joueur2 = receveuse, issue reussie | ratee
  duel     : joueur = joueuse de l'équipe codée, issue gagne | perdu
  relance  : gardienne, issue reussie | ratee
  issue    : tir -> but | arret | hors_cadre | contre | poteau
             possession -> but | tir_rate | perte | exclusion_obtenue | penalty_obtenu | fin_30s | fin_periode
  situation: jeu_place | superiorite | inferiorite | contre_attaque | penalty | centre | coup_franc
  x, y     : position du TIR en mètres, repère du but attaqué (x = distance à la ligne de but,
             y = 0..20 en largeur, but en y = 10)
  joueur2  : passeuse décisive (tir) / joueuse ayant provoqué (exclusion, penalty)
  gardienne: (facultatif, tir) bonnet de la gardienne adverse face au tir -> arrêts / buts encaissés par gardienne

Catégories alignées sur les feuilles de stats World Aquatics / LEN (buts, tirs, exclusions,
penalties, pertes, interceptions, contres, sprints, arrêts) + indicateurs d'analyse
(possessions, efficacité par situation et par zone, temps de jeu, +/-).
"""
import csv
import io
import re
from collections import Counter, defaultdict

from analytics import advanced
from analytics.csv_safe import unsafe_cell as _unsafe_cell
from analytics.pool import Pool, SHOT_ZONES
from analytics.rules import RULES_BEFORE_2025

SUPERIORITY_SITUATIONS = {'superiorite', 'inferiorite'}
# P1-245 : actions minimales d'une équipe pour conclure que l'autre, sans aucune action, n'a pas été codée.
ONE_TEAM_MIN_EVENTS = 20
# P1-301 : types qu'un codage limité à une équipe enregistre aussi au nom de l'adversaire.
OPPONENT_LOGGED_TYPES = {'exclusion', 'penalty_concede', 'faute', 'temps_mort'}
def cap_ref(cap):
    """P3-380 : référence d'une joueuse dans un message : « #7 » pour un numéro de bonnet (ou « #? »), le NOM tel quel
    sinon. Un fichier qui ne donne que le nom (« Dupont ») produisait « #Dupont » dans les messages de contrôle."""
    text = str(cap if cap is not None else '').strip()
    return f'#{text}' if (text == '?' or re.fullmatch(r'\d{1,3}(?:[.,]\d+)?', text)) else text


def period_label(p):
    """P2-122 : « P1 »…« P4 », puis « Prol. 1 », « Prol. 2 »… (périodes 5+ = prolongations, comme les feuilles officielles)."""
    try:
        n = int(p)
    except (TypeError, ValueError):
        return f'P{p}'
    return f'P{n}' if n <= 4 else f'Prol. {n - 4}'


PERIOD_S = 480  # 4 x 8 min (seniors World Aquatics) ; jeunes 4 x 7 / 4 x 6 : durée paramétrable
TYPES = {'possession', 'tir', 'passe', 'duel', 'relance', 'faute', 'exclusion', 'penalty_concede', 'perte',
         'interception', 'contre', 'sprint', 'temps_mort', 'entree', 'sortie'}
BINARY_ISSUES = {'passe': {'reussie', 'ratee'}, 'duel': {'gagne', 'perdu'}, 'relance': {'reussie', 'ratee'}}
POSSESSION_ISSUES = {'but', 'tir_rate', 'perte', 'exclusion_obtenue', 'penalty_obtenu', 'fin_30s', 'fin_periode'}
SHOT_ISSUES = {'but', 'arret', 'hors_cadre', 'contre', 'poteau'}
SITUATIONS = ['jeu_place', 'superiorite', 'inferiorite', 'contre_attaque', 'penalty', 'centre', 'coup_franc']
# P1-345 : tir importé d'une source qui ne code AUCUNE situation, alors qu'une autre source du même match en code (ex.
# fichier P1-P2 avec la colonne « situation », fichier P3-P4 sans) : sa situation est inconnue, pas « jeu placé ».
# Avant, la cellule vide valait « jeu placé » : tableau par situation gonflé, buts listés « Jeu placé (6c6) » à tort.
NOT_CODED = 'non_codee'
# Valeurs d'une colonne situation qui ne disent rien d'une situation spéciale (défaut ou inconnue).
UNSPECIFIED_SITUATIONS = ('jeu_place', NOT_CODED)
SHOOTOUT = 'tirs_au_but'
# P1-238 : « TAB » écrit dans la colonne periode du format natif (fichier du logiciel local, CLI) = séance de tirs au
# but, comme à l'import de l'application (app_bridge.SHOOTOUT_PERIODS) : numéro interne 9, pas de chrono pendant la
# séance. Avant : ligne rejetée « periode illisible … TAB = tirs au but » (message contradictoire).
SHOOTOUT_PERIOD_WORDS = {'tab', 'tirs_au_but', 'shootout', 'shoot_out', 'penalty_shootout', 'pso'}
SHOOTOUT_PERIOD_NUMBER = '9'
# P1-263 : plus grand numéro de période accepté (4 périodes + prolongations jusqu'à 8 ; 9 = séance de tirs au but).
MAX_PERIOD = 9
# Libellés courants d'une situation à effectifs égaux (6 contre 6) : jeu placé.
SITUATION_ALIASES = {'egalite': 'jeu_place', 'égalité': 'jeu_place', '6c6': 'jeu_place', 'inconnue': NOT_CODED,
                     'non_code': NOT_CODED}
SITUATION_LABEL = {'jeu_place': 'Jeu placé (6c6)', 'superiorite': 'Supériorité (6c5)', 'inferiorite': 'Infériorité (5c6)',
                   'contre_attaque': 'Contre-attaque', 'penalty': 'Penalty', 'centre': 'Centre (2 m)',
                   'coup_franc': 'Coup franc direct (+6 m)', SHOOTOUT: 'Tirs au but',
                   NOT_CODED: 'Situation non codée'}
# P2-206 : libellés affichés des valeurs codées (la chronologie montrait « arret », « hors_cadre », « temps_mort »).
TYPE_LABEL = {'possession': 'Possession', 'tir': 'Tir', 'passe': 'Passe', 'duel': 'Duel', 'relance': 'Relance',
              'faute': 'Faute', 'exclusion': 'Exclusion', 'penalty_concede': 'Penalty concédé', 'perte': 'Perte de balle',
              'interception': 'Interception', 'contre': 'Contre', 'sprint': 'Sprint (engagement)',
              'temps_mort': 'Temps mort', 'entree': 'Entrée', 'sortie': 'Sortie'}
ISSUE_LABEL = {'but': 'But', 'arret': 'Arrêt', 'hors_cadre': 'Hors cadre', 'contre': 'Contré', 'poteau': 'Poteau',
               'reussie': 'Réussie', 'ratee': 'Ratée', 'gagne': 'Gagné', 'perdu': 'Perdu', 'tir_rate': 'Tir raté',
               'perte': 'Perte de balle', 'exclusion_obtenue': 'Exclusion obtenue', 'penalty_obtenu': 'Penalty obtenu',
               'fin_30s': 'Temps de possession écoulé', 'fin_periode': 'Fin de période'}


def coded_label(value, table) -> str:
    """Libellé affiché d'une valeur codée ; valeur inconnue = lisible (« mon_type » -> « Mon type »), vide = ''."""
    key = str(value or '').strip()
    if not key:
        return ''
    return table.get(key) or (key.replace('_', ' ')[:1].upper() + key.replace('_', ' ')[1:])


# P2-399 : « 7:00 restant », « reste 7:00 », « 7:00 rest. » (le mot répète que le chrono est le temps RESTANT, comme
# ce format l'attend) et le deux-points pleine chasse « 7：00 » (clavier asiatique ; les chiffres pleine chasse étaient
# déjà lus) étaient refusés « illisible ». Le mot n'est retiré que s'il entoure un temps ; « écoulé » n'est jamais traduit.
_REMAINING_WORDS = re.compile(r'^(?:reste|restant|remaining)\s*:?\s*(?P<a>.+?)$|^(?P<b>.+?)\s*(?:restante?s?|rest\.?|remaining|left)$',
                              re.I)


_CLOCK_PLACEHOLDER = re.compile(r'[-\u2013\u2014\u2212_./\\|*?\u2026:\s]+')
_CLOCK_NOT_NOTED = {'n/a', 'na', 'n.a', 'nc', 'n.c', 'nd', 'n.d', 'none', 'null', 'nil', 'unknown', 'inconnu', 'tbd',
                    'xx:xx', 'x:xx', '??:??'}


_EXCEL_FRACTION = re.compile(r'0?[.,](\d{3,})')


def _excel_day_fraction(s):
    """P1-1413 : « 0.003472222 » / « 0,3125 » = heure d'Excel (fraction de journée) exportée en nombre, jamais un temps de jeu
    (un tableau affiche au plus les centièmes). Avant : lu 0,003 s / 0,31 s, l'action placée à la dernière seconde de la période
    sans un mot. Renvoie le motif du refus (avec la lecture probable, jamais appliquée) ou None."""
    m = _EXCEL_FRACTION.fullmatch(s)
    if not m:
        return None
    value = float('0.' + m.group(1))
    if value <= 0:
        return None
    guesses = []
    for seconds, typed in ((value * 86400, 'saisi 0:m:ss'), (value * 1440, 'saisi m:ss, compté en heures:minutes')):
        if seconds <= 1200 and abs(seconds - round(seconds)) < 0.02:
            whole = int(round(seconds))
            guesses.append(f"{whole // 60}:{whole % 60:02d} ({typed})")
    hint = f" — sans doute {' ou '.join(guesses)}" if guesses else ''
    return (f"chrono « {s[:20]} » : heure d'Excel exportée en nombre (fraction de journée), pas un temps de jeu{hint} : "
            "formater la colonne en texte m:ss (ex. 7:30) puis réimporter")


def parse_clock(s):
    s = str(s).strip().replace('\uff1a', ':')
    if not s:
        return None
    marked = _REMAINING_WORDS.match(s)
    if marked and re.search(r'\d', marked.group('a') or marked.group('b')):
        s = (marked.group('a') or marked.group('b')).strip()
    # P2-456 : case « non relevée » écrite (« - », « --:-- », « ? », « n/a ») : avant « chrono '-' négatif » (faux, le
    # temps n'a pas été noté) ou « illisible ». La ligne reste refusée (sans temps, l'action ne peut pas être placée dans
    # le match, jamais inventé), avec la vraie raison.
    if _CLOCK_PLACEHOLDER.fullmatch(s) or s.lower().strip('. ') in _CLOCK_NOT_NOTED:
        raise ValueError(f"chrono « {s[:20]} » non relevé : sans temps de jeu l'action ne peut pas être placée dans le "
                         "match — écrire le temps restant au tableau (m:ss, ex. 7:30)")
    # P1-392 : « -0:10 » était lu 0:10 (int('-0') == 0, signe perdu) : un chrono de tableau n'est jamais négatif.
    if s.startswith(('-', '\u2212')):
        raise ValueError(f"chrono '{s}' négatif : un temps de jeu n'est jamais négatif (écrire m:ss, ex. 7:30)")
    if ':' in s:
        m, sec = s.split(':', 1)
        # « 0:05,3 » : dixièmes du tableau avec la virgule décimale française (P1-150) ; sans deux-points, « 7,30 »
        # reste ambigu (m.ss ou minutes décimales) et n'est pas concerné.
        if re.fullmatch(r'\s*\d+,\d+\s*', sec):
            sec = sec.replace(',', '.')
        try:
            m, sec = int(m), float(sec)
        except ValueError:
            raise ValueError(f"chrono '{s}' illisible : écrire m:ss (ex. 7:30) ou des secondes") from None
        # « 1:75 » n'est pas un chrono de tableau : refusé plutôt que lu 2:15 sans le dire.
        if not 0 <= sec < 60:
            raise ValueError(f"chrono '{s}' : secondes entre 00 et 59")
        return m * 60 + sec
    excel = _excel_day_fraction(s)
    if excel:
        raise ValueError(excel)
    try:
        return float(s)
    except ValueError:
        raise ValueError(f"chrono '{s}' illisible : écrire m:ss (ex. 7:30) ou des secondes") from None


def period_length(period, period_s=PERIOD_S, overtime_s=None):
    """Durée (s) d'une période : périodes 1-4 = period_s, prolongations (5+) = overtime_s (défaut period_s)."""
    return (overtime_s or period_s) if period >= 5 else period_s


def elapsed(period, clock_remaining, period_s=PERIOD_S, overtime_s=None):
    """Temps de jeu écoulé depuis le début du match (s), chrono = temps RESTANT dans la période."""
    start = sum(period_length(q, period_s, overtime_s) for q in range(1, period))
    return start + period_length(period, period_s, overtime_s) - clock_remaining


def period_end(e):
    """Fin (temps écoulé) de la période d'un événement chargé par load_events."""
    return e.get('fin_periode_t', elapsed(e['periode'], 0))


def parse_period_length(value):
    """'7', '7:00', '420s' ou 420 -> secondes (minutes si ≤ 20) ; None si vide ; ValueError si hors 2-15 min."""
    if value is None or str(value).strip() == '':
        return None
    raw = str(value).strip().lower().replace(',', '.')
    # P3-97 : « 8 min », « 8 minutes », « 8 mn », « 8' » (minutes) et « 480 s », « 480 sec » (secondes) acceptés ;
    # illisible = message sur la DURÉE (avant : « chrono '8 min' illisible », qui renvoyait à la colonne chrono).
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(min|mins|minute|minutes|mn|'|′)", raw)
    sec = re.fullmatch(r'(\d+(?:\.\d+)?)\s*(s|sec|secs|seconde|secondes)', raw)
    # P3-590 : minutes ET secondes écrites en toutes lettres (« 7 min 30 », « 7'30 », « 7m30s », « 7 min 30 s ») : avant,
    # refusées comme illisibles. Secondes de 0 à 59 seulement (« 7'75 » reste refusé).
    ms = re.fullmatch(r"(\d+)\s*(?:min|mins|minute|minutes|mn|m|'|′)\s*([0-5]?\d)\s*(?:s|sec|secs|seconde|secondes|\"|″)?", raw)
    if ms:
        secs = int(ms.group(1)) * 60 + int(ms.group(2))
    elif m:
        secs = float(m.group(1)) * 60
    elif sec:
        secs = float(sec.group(1))
    else:
        try:
            secs = parse_clock(raw)
        except ValueError:
            raise ValueError(f"durée de période illisible « {str(value).strip()[:20]} » : écrire des minutes "
                             "(ex. 8 ou 8 min), m:ss (ex. 7:00) ou 7 min 30") from None
        if ':' not in raw and secs <= 20:
            secs *= 60
    if not 120 <= secs <= 900:
        raise ValueError('durée de période entre 2 et 15 min')
    return int(round(secs))


def _period_number(value):
    """Période entière ; vide ou illisible -> message clair (avant : « invalid literal for int() », P1-149)."""
    value = (value or '').strip()
    if not value:
        raise ValueError('periode manquante')
    if not re.fullmatch(r'-?\d+', value):
        raise ValueError(f"periode illisible « {value[:20]} » (numéro attendu : 1 à 4, 5+ = prolongations, TAB = tirs au but)")
    return int(value)


_UNITS = {'x': 'm', 'y': 'm', 'video_s': 's'}


def _number(value, name):
    """Nombre facultatif d'une colonne (x, y en mètres ; video_s en secondes) : vide -> None ; virgule décimale acceptée
    (« 3,5 », tableurs français, P1-148) ; illisible -> message clair au lieu de l'erreur Python brute."""
    value = (value or '').strip()
    if not value:
        return None
    # P1-152 : unité écrite dans la case (« 3.5 m », « 3,5m », vidéo « 95 s ») : avant, toute la ligne était rejetée.
    # Seule l'unité attendue est retirée (mètres pour x / y, secondes pour video_s) ; « 350 cm » ou « 2 min » restent
    # refusés (jamais convertis en silence).
    unit = _UNITS.get(name)
    if unit:
        value = re.sub(rf'(?<=\d)\s*{unit}\.?$', '', value, flags=re.I)
    try:
        number = float(value.replace(',', '.') if re.fullmatch(r'-?\d+,\d+', value) else value)
    except ValueError:
        raise ValueError(f"{name} illisible « {value[:20]} » (nombre attendu, ex. 3.5)") from None
    if number != number or number in (float('inf'), float('-inf')):
        raise ValueError(f"{name} illisible « {value[:20]} » (nombre attendu, ex. 3.5)")
    if name == 'video_s' and 0 < number < 1 and _EXCEL_FRACTION.fullmatch(value):
        # P1-1413 : « 0.0454 » = heure d'Excel (1:05:23) exportée en nombre ; avant : action placée à 0,05 s de vidéo.
        seconds = number * 86400
        hint = ''
        if abs(seconds - round(seconds)) < 0.02:
            whole = int(round(seconds))
            hint = f" — sans doute {whole // 3600}:{whole % 3600 // 60:02d}:{whole % 60:02d}"
        raise ValueError(f"video_s « {value[:20]} » : heure d'Excel exportée en nombre (fraction de journée){hint} : "
                         "formater la colonne en texte h:mm:ss ou en secondes puis réimporter")
    return number


_CAP_TEXT = re.compile(r'#\s*0*(\d{1,3})|0+(\d{1,3})')


def _cap_text(value):
    """P1-1032 : bonnet « #7 » ou « 07 » = « 7 ». La page de codage (et l'API) enregistrent la case telle quelle ; les imports
    passaient déjà par ``app_bridge._cap_label``. Avant, « #7 » et « 7 » étaient deux joueuses : passes, réseau, plaque
    tournante, passes décisives déduites et temps de jeu éclatés. Un nom ou une autre écriture est gardé tel quel."""
    text = (value or '').strip()
    m = _CAP_TEXT.fullmatch(text)
    return str(int(m.group(1) or m.group(2))) if m else text


def load_events(text, period_s=PERIOD_S, overtime_s=None):
    period_s = period_s or PERIOD_S
    text = text.lstrip('﻿')
    dialect = ';' if text.split('\n', 1)[0].count(';') > text.split('\n', 1)[0].count(',') else ','
    rows, errors = [], []
    for n, r in enumerate(csv.DictReader(io.StringIO(text), delimiter=dialect), start=2):
        # P1-617 : « '=1+2 » (cellule neutralisée à l'export, P1-163) relu « =1+2 »
        r = {k.strip().lower(): _unsafe_cell((v or '').strip()) for k, v in r.items() if k}
        if re.sub(r'[\s\-]+', '_', r.get('periode', '').lower()) in SHOOTOUT_PERIOD_WORDS:
            r['periode'], r['situation'] = SHOOTOUT_PERIOD_NUMBER, SHOOTOUT
            r['chrono'] = r.get('chrono') or '0:00'
        try:
            e = dict(periode=_period_number(r['periode']), chrono=parse_clock(r['chrono']), equipe=r['equipe'].upper(),
                     joueur=_cap_text(r.get('joueur', '')), type=r['type'].lower(), issue=r.get('issue', '').lower(),
                     situation=r.get('situation', '').lower() or 'jeu_place', joueur2=_cap_text(r.get('joueur2', '')),
                     situation_vide=r.get('situation', '').lower() in ('', NOT_CODED, 'inconnue', 'non_code'),
                     x=_number(r.get('x'), 'x'), y=_number(r.get('y'), 'y'),
                     video_s=_number(r.get('video_s'), 'video_s'), note=r.get('note', ''),
                     gardienne=_cap_text(r.get('gardienne', '')), nom=r.get('nom', ''),
                     nom_gardienne=r.get('nom_gardienne', ''), nom_joueur2=r.get('nom_joueur2', ''),
                     zone=' '.join(r.get('zone', '').split())[:40])
            if e['video_s'] is not None and e['video_s'] < 0:
                # P1-222 : un instant vidéo négatif n'existe pas ; avant, la ligne était gardée et le rapport affichait
                # un lien « ▶ -1:30 » vers #t=-30 (et la reconstitution 3D du tir visait un instant impossible).
                raise ValueError(f"video_s négatif « {r.get('video_s', '')[:20]} » (secondes depuis le début de la vidéo, ≥ 0)")
            if (e['x'] is None) != (e['y'] is None):
                # Une seule coordonnée : avant, le calcul de la zone de tir plantait et le rapport entier échouait (P1-73).
                raise ValueError('position du tir : renseigner x ET y (ou aucun des deux)')
            if e['gardienne'] and e['type'] != 'tir':
                raise ValueError('gardienne renseignée seulement sur un tir')
            if not e['type']:  # P2-456 : case vide / « - » : avant « type inconnu '' » (rien à corriger visible)
                raise ValueError("type manquant (case vide ou « - ») : écrire l'action, ex. tir, exclusion, perte")
            if e['type'] not in TYPES:
                raise ValueError(f"type inconnu '{e['type']}'")
            if e['equipe'] not in ('A', 'B'):
                raise ValueError("equipe doit être A ou B")
            if e['type'] == 'tir' and e['issue'] not in SHOT_ISSUES:
                raise ValueError(f"issue de tir inconnue '{e['issue']}' (attendu : {', '.join(sorted(SHOT_ISSUES))})")
            if e['type'] in BINARY_ISSUES and e['issue'] not in BINARY_ISSUES[e['type']]:
                raise ValueError(f"issue de {e['type']} : {' ou '.join(sorted(BINARY_ISSUES[e['type']]))}")
            if e['type'] == 'possession':
                e['issue'] = {'fin_28s': 'fin_30s'}.get(e['issue'], e['issue'])
                if e['issue'] and e['issue'] not in POSSESSION_ISSUES:
                    # Issue inconnue (faute de frappe) : avant gardée telle quelle -> possession comptée sans issue
                    # reconnue (buts/pertes par possession faussés) sans le dire (P1-35). Vide = issue non codée.
                    raise ValueError(f"issue de possession inconnue '{e['issue']}' "
                                     f"(attendu : {', '.join(sorted(POSSESSION_ISSUES))} ou vide)")
            if e['type'] == 'sprint' and e['issue'] not in ('', 'gagne'):
                # Une ligne sprint = le sprint GAGNÉ par l'équipe codée (compté tel quel dans « sprints gagnés ») :
                # un sprint « perdu » compté comme gagné fausserait les deux équipes ; il n'est jamais inversé d'office.
                raise ValueError("sprint : coder l'équipe qui GAGNE le sprint (issue vide ou « gagne »)")
            if e['periode'] < 1:
                raise ValueError('periode doit être ≥ 1')
            if e['periode'] > MAX_PERIOD:
                # P1-263 : « 99 » (faute de frappe, colonne mal reconnue) était acceptée : le rapport créait les
                # prolongations 1 à 95, dont 94 « non codées » (colonnes, frise, meilleure période « Prol. 95 »).
                raise ValueError(f"periode {e['periode']} hors limites (1 à 4, 5 à 8 = prolongations, "
                                 f"TAB = tirs au but)")
            e['situation'] = SITUATION_ALIASES.get(e['situation'], e['situation'])
            if e['situation'] not in SITUATIONS and e['situation'] not in (SHOOTOUT, NOT_CODED):
                # Situation inconnue (faute de frappe, vocabulaire d'un autre outil non traduit) : avant, gardée telle
                # quelle -> tir compté nulle part par situation (supériorité sous-estimée) sans le dire (P1-34).
                raise ValueError(f"situation inconnue '{e['situation']}' (attendu : {', '.join(SITUATIONS)} ou {SHOOTOUT})")
            if (e['type'] in ('tir', 'passe') and e['joueur'] and e['joueur2']
                    and e['joueur'].lstrip('#').lower() == e['joueur2'].lstrip('#').lower()):
                # P1-159 : passeuse = tireuse (tir) ou = receveuse (passe) : une joueuse ne se passe pas le ballon.
                # Avant, la buteuse recevait une passe décisive de sa propre action (liste des buts, feuille joueuses,
                # comparaison aux feuilles de totaux). La ligne est gardée (le tir / la passe comptent), la passeuse /
                # receveuse devient inconnue ; le contrôle de cohérence 4g la signale toujours.
                e['passeuse_identique'], e['joueur2'] = e['joueur2'], ''
            if e['situation'] == SHOOTOUT and e['type'] != 'tir':
                raise ValueError('situation tirs_au_but réservée aux tirs')
            if e['periode'] == int(SHOOTOUT_PERIOD_NUMBER) and e['situation'] != SHOOTOUT:
                # P1-264 : 9 = numéro interne de la séance de tirs au but. « 9,0:00,A,5,tir,but » sans la situation
                # tirs_au_but devenait un but de « Prol. 5 » AJOUTÉ au score du match (alors qu'une séance n'y compte
                # jamais). Jamais deviné : la ligne est rejetée avec la marche à suivre.
                raise ValueError("periode 9 réservée à la séance de tirs au but : écrire TAB en période "
                                 "(ou la situation tirs_au_but) ; prolongations = 5 à 8")
            length = period_length(e['periode'], period_s, overtime_s)
            if e['chrono'] is None or not 0 <= e['chrono'] <= length:
                raise ValueError(('chrono manquant : écrire le temps restant au tableau (m:ss, ex. 7:30)'  # P2-456
                                  if e['chrono'] is None else 'chrono invalide') if e['chrono'] is None or e['chrono'] < 0
                                 else f'chrono invalide (période de {length // 60}:{length % 60:02d})')
            e['t'] = elapsed(e['periode'], e['chrono'], period_s, overtime_s)
            e['fin_periode_t'] = elapsed(e['periode'], 0, period_s, overtime_s)
            e['debut_periode_t'] = e['fin_periode_t'] - length
            rows.append(e)
        except KeyError as exc:
            errors.append(f'ligne {n} : colonne « {exc.args[0]} » absente')   # avant : « 'periode' » seul (P1-149)
        except ValueError as exc:
            errors.append(f'ligne {n} : {exc}')
    rows.sort(key=lambda e: (e['t'], e['type'] != 'possession'))
    inherit_shot_situation(rows)
    infer_assists(rows)
    return rows, errors


ASSIST_MAX_S = 5  # passe réussie à la buteuse au plus 5 s de jeu avant le but, rien de codé entre les deux


def infer_assists(rows):
    """P1-162 : but (hors penalty / tirs au but) codé SANS passeuse alors que la passe réussie qui le précède
    immédiatement est codée vers la buteuse (même équipe, même période, ≤ ASSIST_MAX_S, aucun autre événement entre
    les deux sauf entrées / sorties) : cette passe est la passe décisive. Avant, un codage des passes sans colonne
    joueur2 sur les buts affichait « 0 passe décisive » pour toutes les joueuses (passes codées = mesurées, P1-83).
    Une passeuse saisie n'est jamais modifiée ; les buts concernés sont marqués ``passeuse_deduite``."""
    def assist_of(p, e):
        return (p is not None and p['type'] == 'passe' and p['issue'] == 'reussie' and p['equipe'] == e['equipe']
                and p['periode'] == e['periode'] and 0 <= e['t'] - p['t'] <= ASSIST_MAX_S
                and p['joueur'] and p['joueur2']
                and p['joueur2'].lstrip('#').lower() == e['joueur'].lstrip('#').lower()
                and p['joueur'].lstrip('#').lower() != e['joueur'].lstrip('#').lower())

    plays = [e for e in rows if e['type'] not in ('entree', 'sortie')]
    for i, e in enumerate(plays):
        if not (e['type'] == 'tir' and e['issue'] == 'but' and not e['joueur2'] and e['joueur']
                and e['situation'] not in ('penalty', SHOOTOUT)):
            continue
        j = i - 1
        # P1-1023 : possession ADVERSE codée à la seconde du but = remise en jeu qui SUIT le but (les possessions sont triées
        # avant les autres lignes d'un même instant) : elle ne sépare pas la passe décisive du but. Avant, tout codage
        # « possessions + passes » perdait la passe décisive dès que la possession adverse suivante portait le chrono du but.
        while j >= 0 and plays[j]['type'] == 'possession' and plays[j]['equipe'] != e['equipe'] and plays[j]['t'] == e['t']:
            j -= 1
        last = plays[j] if j >= 0 else None
        nxt = plays[i + 1] if i + 1 < len(plays) else None
        if assist_of(last, e):
            e['joueur2'], e['passeuse_deduite'] = last['joueur'], True
        elif nxt is not None and nxt['t'] == e['t'] and assist_of(nxt, e):
            # P1-214 : passe codée à la même seconde que le but mais rangée APRÈS lui (ordre des lignes à égalité de
            # chrono) : c'est la même passe décisive. Avant, elle n'était reconnue que rangée avant le but.
            e['joueur2'], e['passeuse_deduite'] = nxt['joueur'], True
    return rows


INHERITED_SITUATIONS = ('superiorite', 'inferiorite', 'contre_attaque')


INHERIT_MAX_S = 35  # au-delà, le tir n'appartient plus à la possession codée (30 s de possession + marge)
MAN_UP_INHERIT_MAX_S = 22  # exclusion de 20 s (18 s depuis 2025) + 2 s de saisie


def _numbers_back_even(rows, poss, shot):
    """P2-1021 : possession codée en supériorité / infériorité COMMENCÉE avec une exclusion codée au même instant (celle
    qui crée le surnombre), tir sans situation plus de 22 s de jeu après la dernière exclusion de ce camp pendant la
    possession : l'exclue est revenue, le tir est à égalité numérique et n'hérite pas du surnombre. Avant, un but marqué
    26 s après le début d'une possession 6c5 (supériorité écoulée sans tir) comptait comme but en supériorité. Sans
    exclusion codée au début de la possession (possession commencée avant l'exclusion), rien ne change."""
    excluded = poss['equipe'] if poss['situation'] == 'inferiorite' else ('B' if poss['equipe'] == 'A' else 'A')
    marks = [x['t'] for x in rows if x['type'] == 'exclusion' and x['equipe'] == excluded
             and x['periode'] == poss['periode'] and poss['t'] <= x['t'] <= shot['t']]
    return bool(marks) and min(marks) == poss['t'] and shot['t'] - max(marks) > MAN_UP_INHERIT_MAX_S


def inherit_shot_situation(rows):
    """Tir codé SANS situation pendant une possession de la même équipe codée en supériorité, infériorité ou
    contre-attaque : il prend la situation de cette possession (P1-77). Avant, il tombait en « jeu placé » et le tableau
    par situation contredisait les totaux de supériorité. Même rattachement que le moment du tir : dernière possession
    codée de la période avant le tir (une possession adverse au même instant est celle qui SUIT le tir). Une situation
    saisie sur le tir n'est jamais modifiée. Les tirs concernés sont marqués ``situation_heritee``."""
    # P1-129 : comme le moment du tir (P1-90), pas d'héritage si le tir vient plus de 35 s après le début de la
    # possession ou si un tir ADVERSE a été codé entre les deux (possessions intermédiaires non codées) : avant, un tir
    # sans situation une minute après une possession 6c5, tir adverse entre-temps, comptait comme but en supériorité.
    last, opp_shots = {}, {}
    for e in rows:
        if e['type'] == 'possession':
            last[e['periode']] = e
            opp_shots[e['periode']] = []
            continue
        if e['type'] == 'tir' and e['periode'] in last and e['equipe'] != last[e['periode']]['equipe']:
            opp_shots[e['periode']].append(e['t'])
        if e['type'] != 'tir' or not e.pop('situation_vide', False):
            continue
        p = last.get(e['periode'])
        if p is not None and p['t'] == e['t'] and p['equipe'] != e['equipe']:
            p = None
        if p is not None and (e['t'] - p['t'] > INHERIT_MAX_S
                              or any(p['t'] < t < e['t'] for t in opp_shots.get(e['periode'], ()))):
            p = None
        if p is not None and p['situation'] in ('superiorite', 'inferiorite') and _numbers_back_even(rows, p, e):
            p = None
        if p is not None and p['equipe'] == e['equipe'] and p['situation'] in INHERITED_SITUATIONS:
            e['situation'] = p['situation']
            e['situation_heritee'] = True
    for e in rows:
        e.pop('situation_vide', None)
    return rows


def pct(a, b):
    return 100.0 * a / b if b else None


def _mean(v):
    return sum(v) / len(v) if v else None


GOALS_ONLY_TEAM_MIN = 3


GOALS_ONLY_OPP_MISSES_PER_GOAL = 3


def _goals_only_team(shots, team):
    """P1-251 : ``team`` n'a que des buts codés (au moins GOALS_ONLY_TEAM_MIN) alors que l'adversaire a des tirs manqués.

    P1-276 : 2 buts seuls suffisent quand l'adversaire a au moins GOALS_ONLY_OPP_MISSES_PER_GOAL fois plus de tirs
    MANQUÉS codés (ex. 2 buts sans un tir manqué face à 8 tirs manqués codés) : un tel déséquilibre ne se voit pas dans
    un codage complet ; avant, le rapport affirmait « 2/2 (100 %) » et « 0 % d'arrêts » pour la gardienne adverse. Un
    extrait de 1–2 buts sans codage adverse fourni reste lu tel quel."""
    own = [e for e in shots if e['equipe'] == team]
    if not own or any(e['issue'] != 'but' for e in own):
        return False
    opp_misses = sum(1 for e in shots if e['equipe'] != team and e['issue'] != 'but')
    if len(own) >= GOALS_ONLY_TEAM_MIN:
        return opp_misses > 0
    return len(own) >= 2 and opp_misses >= GOALS_ONLY_OPP_MISSES_PER_GOAL * len(own)


def shots_measured(S, team):
    """Tirs tentés / réussite / cadrage de ``team`` mesurés (P1-243 au niveau match, P1-251 par équipe).

    Les arrêts de la gardienne de ``team`` dépendent des tirs ADVERSES : ``shots_measured(S, other(team))``.
    Ancien snapshot sans les clés : mesuré."""
    if S.get('tirs_manques_mesures') is False:
        return False
    return (S.get('tirs_manques_mesures_equipe') or {}).get(team, True) is not False


def other(t):
    return 'B' if t == 'A' else 'A'


def missing_regular_periods(rows):
    """Périodes réglementaires (1 à 4) sans aucun événement codé (P1-58) : un codage arrêté à la mi-temps ou un
    fichier d'une seule période donne un score et des statistiques PARTIELS — à dire, jamais à compléter."""
    coded = {e['periode'] for e in rows if e.get('situation') != SHOOTOUT}
    return [p for p in range(1, 5) if p not in coded] if coded else []


def split_shootout(events):
    """(événements du match, tirs de la séance de tirs au but) : la séance ne compte pas dans le score."""
    match = [e for e in events if e.get('situation') != SHOOTOUT]
    return match, [e for e in events if e.get('situation') == SHOOTOUT]


def shootout_summary(shootout):
    """Résultat de la séance de tirs au but codée, ou None s'il n'y en a pas."""
    if not shootout:
        return None
    out = {T: dict(tirs=sum(e['equipe'] == T for e in shootout),
                   buts=sum(e['equipe'] == T and e['issue'] == 'but' for e in shootout)) for T in ('A', 'B')}
    a, b = out['A']['buts'], out['B']['buts']
    out['vainqueur'] = 'A' if a > b else 'B' if b > a else None
    # P1-258 : séance codée avec ses seuls buts. Une séance conclue a toujours au moins un tir manqué de l'équipe
    # perdante (sinon elle serait encore à égalité ou aurait encore un tir pour égaliser) : aucun tir manqué codé dans
    # toute la séance -> tirs tentés des deux équipes inconnus ; perdante sans tir manqué -> ses tirs inconnus. Avant :
    # « 3/3 – 2/2 » affiché comme une séance parfaite. Les buts (et le vainqueur) restent comptés.
    missed = {T: any(e['equipe'] == T and e['issue'] != 'but' for e in shootout) for T in ('A', 'B')}
    loser = other(out['vainqueur']) if out['vainqueur'] else None
    # P1-1405 : une équipe SANS AUCUN tir codé dans une séance codée n'a pas « 0 tir » (les deux équipes tirent en
    # alternance, au moins 2 tirs chacune avant qu'un vainqueur soit acquis) : ses tirs ne sont pas codés -> inconnus
    # (« 0/– »), jamais « 0/0 ». Ses buts restent comptés à 0 (séance codée avec ses seuls buts, P1-258).
    out['tirs_mesures'] = {T: bool(out[T]['tirs'])
                           and not (not missed[T] and (not any(missed.values()) or T == loser))
                           for T in ('A', 'B')}
    # Détail tir par tir dans l'ordre codé (P2-57) : tireuse (vide si non codée) et issue.
    out['detail'] = [dict(equipe=e['equipe'], joueur=e.get('joueur') or '', issue=e['issue'],
                          gardienne=e.get('gardienne') or '') for e in shootout]
    # P2-195 : arrêts de chaque gardienne pendant la séance (tirs adverses « arret ») ; un tir hors cadre / sur le
    # poteau / contré n'est pas un arrêt. Par gardienne seulement quand elle est codée sur le tir (colonne gardienne).
    out['gardiennes'] = {}
    for T in ('A', 'B'):
        faced = [e for e in shootout if e['equipe'] != T]
        gks = {}
        for e in faced:
            if e.get('gardienne') and e['issue'] in ('but', 'arret'):
                g = gks.setdefault(e['gardienne'], dict(arrets=0, cadres=0))
                g['cadres'] += 1
                g['arrets'] += e['issue'] == 'arret'
        if not out['tirs_mesures'][other(T)]:
            # P1-258 : arrêts de la gardienne de T = tirs adverses manqués, inconnus si l'adversaire n'a que ses buts.
            out['gardiennes'][T] = dict(arrets=None, cadres_subis=None, par_gardienne={})
            continue
        out['gardiennes'][T] = dict(arrets=sum(e['issue'] == 'arret' for e in faced),
                                    cadres_subis=sum(e['issue'] in ('but', 'arret') for e in faced), par_gardienne=gks)
    return out


def drop_outside_positions(events, pool):
    """P1-155 : position de tir hors du bassin (au-delà de la marge de ``Pool.inside``) = tir NON localisé pour les
    zones, distances, cartes et le choix de tir (avant : « distance moyenne 27 m », tir à x = -2 rangé « 0-2 m »). Le tir
    reste compté partout ailleurs ; la position saisie est gardée dans ``position_saisie`` et la cohérence la signale."""
    out = []
    for e in events:
        if (e.get('type') == 'tir' and e.get('x') is not None and e.get('y') is not None
                and not pool.inside(e['x'], e['y'])):
            e = dict(e, x=None, y=None, position_saisie=(e['x'], e['y']))
        out.append(e)
    return out


_OPPONENT_BALL = ('tir', 'perte', 'passe')
_OWN_POSSESSION_END = ('tir', 'perte')


def _possession_end_before_opponent_ball(events, poss, end):
    """P1-1031 : fin d'une possession quand l'ADVERSAIRE a eu le ballon avant la possession suivante codée (tir, perte ou
    passe adverse entre les deux, ou adversaire sans aucune possession codée dans la période). Cas courant : un club ne code que SES possessions ; la durée allait jusqu'à sa
    possession suivante et comptait le temps de l'attaque adverse (20 s + 15 s = « 35 s »). Fin = dernier tir / perte de
    l'équipe avant ce ballon adverse ; aucun : durée non mesurée (None). Sans ballon adverse entre les deux : inchangé."""
    T, p = poss['equipe'], poss['periode']
    opp = [x['t'] for x in events if x['periode'] == p and x['equipe'] not in (T, '') and x['equipe'] in ('A', 'B')
           and x['type'] in _OPPONENT_BALL and poss['t'] < x['t'] < end]
    if not opp:
        # Adversaire sans AUCUNE possession codée dans la période (codage d'une seule équipe) : le temps qui suit le
        # dernier tir / la dernière perte de l'équipe est inconnu (ballon adverse non codé).
        if any(x['type'] == 'possession' and x['periode'] == p and x['equipe'] != T for x in events):
            return end
        opp = [end]
    first = min(opp)
    own = [x['t'] for x in events if x['periode'] == p and x['equipe'] == T and x['type'] in _OWN_POSSESSION_END
           and poss['t'] <= x['t'] <= first]
    if own:
        return max(own)
    # Possession remise par une exclusion / un penalty adverse (nouvelle possession de la même équipe) : pas de ballon adverse.
    if first == end and any(x['periode'] == p and x['equipe'] not in (T, '') and x['type'] in ('exclusion', 'penalty_concede')
                            and poss['t'] < x['t'] <= end for x in events):
        return end
    return None


def compute(events, pool=None, team_names=None, rules=None):
    """``rules`` (``analytics.rules.rules_for(date du match)``) : durées d'exclusion et de possession de la saison ; absent =
    règles d'avant juillet 2025 (20 s / 30 s)."""
    rules = rules or RULES_BEFORE_2025
    excl_window = rules.exclusion_s
    pool = pool or Pool()
    events, shootout = split_shootout(events)
    coded = events  # positions telles que saisies, pour les contrôles de cohérence
    events = drop_outside_positions(events, pool)
    names = team_names or {'A': 'Équipe A', 'B': 'Équipe B'}
    shots = [e for e in events if e['type'] == 'tir']
    goals = [e for e in shots if e['issue'] == 'but']
    periods = sorted({e['periode'] for e in events}) or [1]
    S = dict(noms=names, periodes=periods, equipes={}, joueuses={}, timeline=[], qualite={},
             tirs_au_but=shootout_summary(shootout), regles=rules.as_dict())
    # Bornes réelles de chaque période (durée paramétrable) : début, fin en temps écoulé.
    bounds = {}
    for e in events:
        if 'fin_periode_t' in e:
            bounds[e['periode']] = (e.get('debut_periode_t', e['fin_periode_t'] - PERIOD_S), e['fin_periode_t'])
    S['bornes_periodes'] = {p: bounds.get(p, ((p - 1) * PERIOD_S, p * PERIOD_S)) for p in periods}

    # P1-243 : feuille de buteuses (seuls des tirs « but » codés, aucun arrêt / hors cadre / contre / poteau) : les
    # tirs manqués sont inconnus -> nombre de tirs, réussite, cadrage et arrêts non mesurés (avant : « 100 % de
    # réussite », « 0 % d'arrêts » affirmés). Ancien snapshot sans la clé : mesuré.
    S['tirs_manques_mesures'] = not shots or any(e['issue'] != 'but' for e in shots)
    # P1-251 : même règle PAR ÉQUIPE — une équipe codée avec ses seuls buts (≥ GOALS_ONLY_TEAM_MIN, aucun tir manqué)
    # pendant que l'autre a des tirs manqués codés (feuille de buteuses adverse importée à côté d'un codage complet) :
    # ses tirs / réussite / cadrage et les arrêts de la gardienne ADVERSE sont inconnus (avant : « 100 % » et « 0 %
    # d'arrêts » affirmés). Seuil : 3 buts sans un seul tir manqué sur un match ne se voit pas dans un codage complet.
    S['tirs_manques_mesures_equipe'] = {T: S['tirs_manques_mesures'] and not _goals_only_team(shots, T) for T in ('A', 'B')}
    sup_column_used = any(e['type'] in ('tir', 'possession') and e['situation'] in SUPERIORITY_SITUATIONS for e in events)
    man_up_unknown = advanced.man_up_opportunities_unknown(events)  # P1-314
    # P1-335 : équipe sans aucune exclusion codée face à une adversaire qui en commet EXCL_ONE_SIDE_MIN ou plus :
    # exclusions d'un seul côté probablement codées -> ses exclusions commises, les exclusions obtenues / occasions de
    # supériorité de l'adversaire et sa propre infériorité sont inconnues (« – » / plancher), jamais « 0 » ni « 0/0 ».
    excl_one_side = advanced.one_side_exclusions(events)
    S['exclusions_un_seul_cote'] = excl_one_side
    S['occasions_surnombre_inconnues'] = man_up_unknown
    for T in ('A', 'B'):
        O = other(T)
        ts = [e for e in shots if e['equipe'] == T]
        tg = [e for e in ts if e['issue'] == 'but']
        on_target = [e for e in ts if e['issue'] in ('but', 'arret')]
        opp_on_target = [e for e in shots if e['equipe'] == O and e['issue'] in ('but', 'arret')]
        by_sit = {}
        for s in SITUATIONS + [NOT_CODED]:
            a = [e for e in ts if e['situation'] == s]
            if a:
                by_sit[s] = dict(tirs=len(a), buts=sum(e['issue'] == 'but' for e in a), pct=pct(sum(e['issue'] == 'but' for e in a), len(a)))
        by_zone = {}
        for z in SHOT_ZONES:
            # Penalties exclus (P1-128) : tirés à 5 m, ils gonflaient « 2-5 m axe » et la part des buts « à moins de
            # 5 m » ; ils restent comptés dans « par situation ». Même règle que le choix de tir et les zones par gardienne.
            a = [e for e in ts if e['x'] is not None and e['situation'] != 'penalty'
                 and pool.shot_zone(e['x'], e['y'], 'gauche') == z]
            if a:
                g = sum(e['issue'] == 'but' for e in a)
                by_zone[z] = dict(tirs=len(a), buts=g, pct=pct(g, len(a)))
        poss = [e for e in events if e['type'] == 'possession' and e['equipe'] == T]
        # Durée de possession = écart au début de la possession suivante (même période)
        allposs = [e for e in events if e['type'] == 'possession']
        durs = []
        for i, e in enumerate(allposs):
            if e['equipe'] != T:
                continue
            nxt = next((f for f in allposs[i + 1:] if f['periode'] == e['periode']), None)
            end = nxt['t'] if nxt else period_end(e)
            end = _possession_end_before_opponent_ball(events, e, end)
            if end is None:
                continue
            # P1-889 : une exclusion adverse remet le temps de possession à 18 s : attaque de plus de 40 s possible.
            if 0 < end - e['t'] and end <= advanced.possession_limit(e, events, 40):
                durs.append(end - e['t'])
        excl_against_opp = [e for e in events if e['type'] == 'exclusion' and e['equipe'] == O]
        # P1-891 : exclusions simultanées des deux équipes = égalité numérique, aucune occasion de supériorité.
        # P1-892 : exclusion jouée à la période suivante = occasion de cette période.
        opp_down, own_down = (advanced.man_down_exclusions(events, X, excl_window) for X in (O, T))
        excl_committed = [e for e in events if e['type'] == 'exclusion' and e['equipe'] == T]
        # Supériorité : possessions codées si présentes, sinon exclusions adverses
        mu_poss = [e for e in poss if e['situation'] == 'superiorite']
        # Buts en supériorité : tirs codés « superiorite » ET/OU possessions 6c5 terminées par un but (P1-76 : situation
        # codée sur la seule ligne de possession -> « 0 but en supériorité » à côté d'une possession 6c5 marquée). Le plus
        # grand des deux comptes, jamais la somme.
        goals_by_period = Counter(e['periode'] for e in tg)
        opp_goals_by_period = Counter(e['periode'] for e in shots if e['equipe'] == O and e['issue'] == 'but')
        mu_goals = advanced.per_period_max([e for e in ts if e['issue'] == 'but' and e['situation'] == 'superiorite'],
                                  [e for e in poss if e['issue'] == 'but' and e['situation'] == 'superiorite'],
                                  cap=goals_by_period)
        # Chaque but marqué en supériorité suppose au moins une occasion (sinon > 100 % ou défense négative).
        # Occasions comptées période par période (P1-127) : possessions 6c5 de la période, sinon exclusions adverses.
        mu_args = (mu_poss, opp_down,
                   [e for e in ts if e['issue'] == 'but' and e['situation'] == 'superiorite'],
                   [e for e in poss if e['issue'] == 'but' and e['situation'] == 'superiorite'],
                   advanced.situation_attempts(events, T, 'superiorite'),  # P1-283 : tirs ratés 6c5 inclus
                   advanced.situation_attempts(events, O, 'inferiorite'))  # P1-284 : tir adverse à 5c6
        mu_opps = advanced.per_period_occasions(*mu_args)
        # P1-259 : occasions relevées au nombre de buts (exclusions adverses non codées) -> % de supériorité non mesuré.
        mu_floor = advanced.occasions_floored(*mu_args) or man_up_unknown or O in excl_one_side  # P1-314, P1-335
        # Lacune passage 71 : occasions de supériorité comptées depuis une exclusion adverse tombée à moins de 20 s de la
        # fin de la période (supériorité tronquée par la fin de période). Elles restent au dénominateur (convention des
        # feuilles officielles : toute exclusion = une occasion) mais sont dénombrées pour être signalées. Seulement dans
        # les périodes où les occasions viennent des exclusions (pas de possession 6c5 codée dans la période).
        mu_coded_periods = {e['periode'] for e in mu_poss}
        # P1-1564 : l'exclusion continue à la période suivante (art. 2.3.8.1) : écourtée seulement sans période suivante codée.
        mu_late = sum(1 for x in opp_down
                      if x['periode'] not in mu_coded_periods and period_end(x) - x['t'] < excl_window
                      and not advanced.next_period_coded(events, x))
        # P1-242 : aucun tir ni possession codé en supériorité / infériorité (colonne situation inutilisée pour les
        # surnombres) mais un but de l'équipe tombe dans les 20 s qui suivent une exclusion adverse : ce but a pu être
        # marqué à 6 contre 5, « 0 but en supériorité » serait affirmé sans preuve -> buts en supériorité inconnus.
        # Sans but dans ces fenêtres, 0 reste exact (pas de but, donc pas de but en surnombre).
        # P1-244 : aucun tir codé du tout (feuille de fautes seule) : buts, donc buts en surnombre, inconnus.
        sup_goals_unknown = (not sup_column_used and not shots) or (not sup_column_used and any(
            g['situation'] != 'penalty' and any(advanced.in_exclusion_window(x, g, excl_window)  # P1-1564 : après la pause aussi
                                                for x in opp_down) for g in tg))
        # P1-335 : exclusions adverses non codées (une seule équipe en a) et colonne situation inutilisée pour les
        # surnombres : les buts marqués à 6 contre 5 ne peuvent pas être repérés -> inconnus, pas « 0 ».
        sup_goals_unknown = sup_goals_unknown or (O in excl_one_side and not sup_column_used)
        md_poss = [e for e in allposs if e['equipe'] == O and e['situation'] == 'superiorite']
        md_coded_periods = {e['periode'] for e in md_poss}
        md_late = sum(1 for x in own_down
                      if x['periode'] not in md_coded_periods and period_end(x) - x['t'] < excl_window
                      and not advanced.next_period_coded(events, x))  # P1-1564
        md_conc = advanced.per_period_max([e for e in shots if e['equipe'] == O and e['issue'] == 'but' and e['situation'] == 'superiorite'],
                                 [e for e in md_poss if e['issue'] == 'but'], cap=opp_goals_by_period)
        md_args = (md_poss, own_down,
                   [e for e in shots if e['equipe'] == O and e['issue'] == 'but' and e['situation'] == 'superiorite'],
                   [e for e in md_poss if e['issue'] == 'but'],
                   advanced.situation_attempts(events, O, 'superiorite'),  # P1-283
                   advanced.situation_attempts(events, T, 'inferiorite'))  # P1-284
        md_opps = advanced.per_period_occasions(*md_args)
        md_floor = advanced.occasions_floored(*md_args) or man_up_unknown or T in excl_one_side  # P1-314, P1-335
        ca = [e for e in poss if e['situation'] == 'contre_attaque']
        # Chaque but codé en contre-attaque (tir) suppose une contre-attaque : jamais « 0 contre-attaque » à côté de buts
        # en contre-attaque dans le tableau par situation quand seule la ligne de tir porte la situation (P1-71).
        ca_goals = advanced.per_period_max([e for e in ca if e['issue'] == 'but'],
                                  [e for e in ts if e['situation'] == 'contre_attaque' and e['issue'] == 'but'],
                                  cap=goals_by_period)
        ca_n = advanced.per_period_occasions(ca, [], [e for e in ca if e['issue'] == 'but'],
                                             [e for e in ts if e['situation'] == 'contre_attaque' and e['issue'] == 'but'],
                                             advanced.counter_attack_shots(events, T))  # P1-282
        cnt = Counter(e['type'] for e in events if e['equipe'] == T)
        # Penalties : lignes « penalty_concede » de l'adversaire, jamais moins que les tirs de penalty codés (un tir de
        # penalty sans la faute codée affichait « 0 penalty obtenu » à côté du penalty tiré, P1-72). Hors tirs au but.
        # Possession terminée par « penalty_obtenu » = un penalty obtenu aussi (P1-87 : sans faute ni tir codés, le
        # rapport disait « – » non codé à côté de la possession « Penalty obtenu »). Compte d'équipe seulement : jamais
        # attribué à une fautive (fautes personnelles inchangées).
        pen_won = advanced.per_period_max([e for e in events if e['type'] == 'penalty_concede' and e['equipe'] == O],
                                          [e for e in ts if e['situation'] == 'penalty'],
                                          [e for e in poss if e['issue'] == 'penalty_obtenu'])
        pen_conceded = advanced.per_period_max([e for e in events if e['type'] == 'penalty_concede' and e['equipe'] == T],
                                               [e for e in shots if e['equipe'] == O and e['situation'] == 'penalty'],
                                               [e for e in allposs if e['equipe'] == O and e['issue'] == 'penalty_obtenu'])
        saves = sum(e['issue'] == 'arret' for e in shots if e['equipe'] == O)
        # Pertes : lignes « perte » (avec joueuse) ET/OU possessions terminées par une perte. Une même perte est souvent
        # codée des deux façons : on retient le plus grand des deux comptes (jamais la somme, jamais 0 si l'une existe).
        poss_losses = sum(e['issue'] == 'perte' for e in poss)
        losses = advanced.per_period_max([e for e in events if e['type'] == 'perte' and e['equipe'] == T],
                                [e for e in poss if e['issue'] == 'perte'])
        # Contres : lignes « contre » de l'équipe ET/OU tirs adverses d'issue « contre ». Un même contre est souvent codé
        # des deux façons : le plus grand des deux comptes (jamais la somme, jamais 0 si l'une existe) (P1-46).
        shot_blocks = sum(e['issue'] == 'contre' for e in shots if e['equipe'] == O)
        blocks = advanced.per_period_max([e for e in events if e['type'] == 'contre' and e['equipe'] == T],
                                [e for e in shots if e['equipe'] == O and e['issue'] == 'contre'])
        # Ratios « par possession » calculés seulement sur les périodes où l'équipe a des possessions codées (P1-88 :
        # pertes / buts d'une période sans possession codée rapportés aux possessions des autres périodes donnaient
        # jusqu'à 200 % de pertes). Plus de pertes que de possessions dans ce périmètre = incohérent -> % non affiché.
        poss_periods = {e['periode'] for e in poss}
        tg_scope = [e for e in tg if e['periode'] in poss_periods]
        ts_scope = [e for e in ts if e['periode'] in poss_periods]
        # P1-176 : un but clôt une possession. Plus de buts (périodes à possessions codées) que de possessions pouvant se
        # terminer par un but (issue autre que perte / tir raté / 30 s / fin de période) = possessions incomplètement codées : « 0.75 but par
        # possession » s'affichait à côté de 4 possessions toutes perdues. Ratio non affiché, écart expliqué.
        poss_can_score = sum(1 for e in poss if e['issue'] not in ('perte', 'tir_rate', 'fin_30s', 'fin_periode'))
        poss_can_lose = sum(1 for e in poss if e['issue'] in ('', 'perte'))
        losses_scope = advanced.per_period_max(
            [e for e in events if e['type'] == 'perte' and e['equipe'] == T and e['periode'] in poss_periods],
            [e for e in poss if e['issue'] == 'perte'])
        # P1-180 : buts / tirs comptés aussi depuis les issues de possession (« but », « tir_rate ») dans le périmètre
        # des possessions codées, période par période (minimum sûr, jamais la somme). Avant, un codage des seules
        # possessions affichait « 0.00 but / possession » et « 0.00 tir / possession » à côté de possessions « but ».
        poss_goals = [e for e in poss if e['issue'] == 'but']
        goals_scope_n = advanced.per_period_max(tg_scope, poss_goals)
        shots_scope_n = advanced.per_period_max(ts_scope, [e for e in poss if e['issue'] in ('but', 'tir_rate')])
        # Buts des possessions sans tir « but » correspondant : le score (tirs « but ») les ignore -> signalés en tête.
        goals_from_poss_only = advanced.per_period_max(tg, poss_goals) - len(tg)
        # Lacune passage 73 : buts de situation des possessions « but » écartés par le plafond P1-154 (pas de tir « but »
        # dans la période) -> « 2 contre-attaques, 0 but » sans explication. Dénombrés pour être annoncés sous le score.
        sup_goal_groups = ([e for e in ts if e['issue'] == 'but' and e['situation'] == 'superiorite'],
                           [e for e in poss if e['issue'] == 'but' and e['situation'] == 'superiorite'])
        ca_goal_groups = ([e for e in ca if e['issue'] == 'but'],
                          [e for e in ts if e['situation'] == 'contre_attaque' and e['issue'] == 'but'])
        situation_goals_capped = dict(superiorite=advanced.per_period_max(*sup_goal_groups) - mu_goals,
                                      contre_attaque=advanced.per_period_max(*ca_goal_groups) - ca_goals)
        S['equipes'][T] = dict(
            nom=names[T], buts=len(tg), tirs=len(ts), pct_tir=pct(len(tg), len(ts)),
            buts_possessions_sans_tir=goals_from_poss_only,
            buts_situation_hors_score=situation_goals_capped,
            cadres=len(on_target), pct_cadre=pct(len(on_target), len(ts)),
            buts_periode={p: sum(e['periode'] == p for e in tg) for p in periods},
            issues=Counter(e['issue'] for e in ts), par_situation=by_sit, par_zone=by_zone,
            distance_tir_moy=_mean([pool.distance_to_goal(e['x'], e['y'], 'gauche') for e in ts
                                    if e['x'] is not None and e['situation'] != 'penalty']),
            possessions=len(poss),
            buts_par_possession=goals_scope_n / len(poss) if poss and goals_scope_n <= poss_can_score else None,
            buts_par_possession_incoherent=(goals_scope_n, poss_can_score) if poss and goals_scope_n > poss_can_score else None,
            tirs_par_possession=shots_scope_n / len(poss) if poss else None,
            duree_possession_moy=sum(durs) / len(durs) if durs else None,
            # P1-1042 : nombre de possessions dont la durée est mesurée (poids de la moyenne de saison).
            duree_possession_n=len(durs),
            issues_possession=Counter(e['issue'] for e in poss),
            pertes=losses, pertes_lignes=cnt['perte'], pertes_possessions=poss_losses,
            pertes_perimetre_possessions=losses_scope,
            # P2-209 (décision) : la fin des 30 s n'est PAS ajoutée aux pertes de balle (une perte = ballon perdu en jeu,
            # souvent codée deux fois : ligne « perte » + issue de possession) ; elle est comptée à part et affichée.
            fins_30s=sum(e['issue'] == 'fin_30s' for e in poss),
            # P2-661 : lignes « perte » dont la raison est le dépassement des 30 s (« Shot clock violation », « Turnover -
            # 30s ») : comptées DANS les pertes de balle (une ligne perte), détail affiché sous « Pertes de balle ».
            pertes_30s=sum(1 for e in events if e['type'] == 'perte' and e['equipe'] == T and e['issue'] == 'fin_30s'),
            # P1-297 : une possession close par un but / tir / exclusion / penalty / fin des 30 s ne peut pas AUSSI être
            # perdue. Plus de pertes que de possessions pouvant finir par une perte (issue « perte » ou vide) = possessions
            # incomplètement codées : avant, « perd le ballon sur 100 % de ses possessions » à côté d'une seule possession
            # « but » et d'une perte codée plus tard. % non affiché, écart expliqué (même logique que P1-176).
            pct_pertes=pct(losses_scope, len(poss)) if poss and losses_scope <= poss_can_lose else None,
            pertes_possessions_incoherent=(losses_scope, poss_can_lose) if poss and losses_scope > poss_can_lose else None,
            interceptions=cnt['interception'], contres=blocks, contres_lignes=cnt['contre'], contres_tirs=shot_blocks,
            sprints=cnt['sprint'], temps_morts=cnt['temps_mort'],
            # P1-181 : exclusions d'équipe comptées aussi depuis les possessions terminées par « exclusion_obtenue »
            # (minimum sûr période par période, comme les penalties P1-87) : avant, « Exclusions obtenues (non codé) »
            # à côté de 7 possessions « Exclusion obtenue ». Fautes personnelles inchangées (fautive inconnue).
            exclusions_commises=advanced.per_period_max(
                excl_committed, [e for e in allposs if e['equipe'] == O and e['issue'] == 'exclusion_obtenue']),
            exclusions_obtenues=advanced.per_period_max(excl_against_opp, [e for e in poss if e['issue'] == 'exclusion_obtenue']),
            penalties_concedes=pen_conceded, penalties_obtenus=pen_won,
            sup_buts_inconnus=sup_goals_unknown,
            sup_occasions=mu_opps, sup_occasions_fin_periode=min(mu_late, mu_opps), sup_buts=mu_goals, sup_pct=None if mu_floor else pct(mu_goals, mu_opps), sup_occasions_plancher=mu_floor,
            # P1-272 : plancher dû à une brutalité (4 min de supériorité, plusieurs buts possibles), pas à une exclusion oubliée.
            sup_occasions_plancher_brutalite=mu_floor and advanced.floor_from_brutality(*mu_args),
            inf_occasions=md_opps, inf_occasions_fin_periode=min(md_late, md_opps), inf_buts_encaisses=md_conc, inf_pct_defendu=None if md_floor else pct(md_opps - md_conc, md_opps), inf_occasions_plancher=md_floor,
            inf_occasions_plancher_brutalite=md_floor and advanced.floor_from_brutality(*md_args),
            contre_attaques=ca_n, contre_attaques_buts=ca_goals,
            # P1-346 : possessions de l'équipe sans situation (source qui n'en code pas) -> nombre de contre-attaques
            # = minimum (celles de ces possessions sont inconnues), pas un total mesuré.
            contre_attaques_possessions_non_codees=sum(1 for e in poss if e['situation'] == NOT_CODED),
            arrets=saves, pct_arrets=pct(saves, len(opp_on_target)),
            # P1-130 : un but sur penalty n'a jamais de passe décisive (règle des feuilles World Aquatics / LEN).
            passes_decisives=sum(1 for e in tg if e['joueur2'] and e['situation'] != 'penalty'),
        )

    for T in ('A', 'B'):
        S['equipes'][T].update(passes=advanced.passing(events, T), transitions=advanced.transitions(events, T),
                               par_periode=advanced.per_period(events, T, periods, other(T) in excl_one_side, excl_window),
                               choix_tir=advanced.shot_selection(events, T, pool), discipline=advanced.discipline(events, T),
                               moment_tir=advanced.shot_timing(events, T))
        # Actions défensives : contres comptés comme le total d'équipe (lignes ou tirs adverses contrés, P1-46).
        d = S['equipes'][T]['discipline']
        d['actions_defensives'] += S['equipes'][T]['contres'] - S['equipes'][T]['contres_lignes']

    # Joueuses
    P = defaultdict(lambda: Counter())
    for e in events:
        if e['joueur']:
            k = (e['equipe'], e['joueur'])
            if e['type'] == 'tir':
                P[k]['tirs'] += 1
                P[k]['buts'] += e['issue'] == 'but'
                P[k]['cadres'] += e['issue'] in ('but', 'arret')
            elif e['type'] in ('exclusion', 'perte', 'interception', 'contre', 'sprint', 'penalty_concede', 'faute'):
                P[k][e['type']] += 1
                if e['type'] == 'perte' and e['issue'] == 'fin_30s':
                    P[k]['pertes_30s'] += 1  # P2-677 : dont dépassements des 30 s (raison codée sur la ligne perte)
            elif e['type'] == 'passe':
                P[k]['passes'] += 1
                P[k]['passes_ok'] += e['issue'] == 'reussie'
            elif e['type'] == 'duel':
                P[k]['duels'] += 1
                P[k]['duels_gagnes'] += e['issue'] == 'gagne'
            elif e['type'] == 'relance':
                P[k]['relances'] += 1
                P[k]['relances_ok'] += e['issue'] == 'reussie'
            elif e['type'] == 'entree':
                P[k]['entrees'] += 1
        if e['joueur2']:
            k2 = (e['equipe'] if e['type'] == 'tir' else other(e['equipe']), e['joueur2'])
            if e['type'] == 'tir' and e['issue'] == 'but':
                if e['situation'] != 'penalty':
                    P[k2]['passes_dec'] += 1
            elif e['type'] == 'exclusion':
                P[k2]['excl_provoquees'] += 1
            elif e['type'] == 'penalty_concede':
                # P1-237 : penalty provoqué compté à part (comme les feuilles officielles et le total d'équipe
                # « penalties obtenus ») ; avant, il gonflait les « exclusions provoquées » de la joueuse.
                P[k2]['penalties_obtenus'] += 1
            elif e['type'] == 'passe' and e['issue'] == 'reussie':
                P[(e['equipe'], e['joueur2'])]['passes_recues'] += 1
    # Gardiennes : tirs cadrés subis quand la gardienne adverse est codée sur le tir.
    for e in shots:
        if e['type'] == 'tir' and e.get('gardienne') and e['issue'] in ('but', 'arret') and e['situation'] != SHOOTOUT:
            gk = P[(other(e['equipe']), e['gardienne'])]
            gk['gk_cadres'] += 1
            gk['gk_arrets'] += e['issue'] == 'arret'
            gk['gk_buts'] += e['issue'] == 'but'
            gs = S.setdefault('gardiennes_situation', {}).setdefault((other(e['equipe']), e['gardienne']), {})
            cs = gs.setdefault(e['situation'], dict(cadres=0, arrets=0))
            cs['cadres'] += 1
            cs['arrets'] += e['issue'] == 'arret'
            if e['x'] is not None and e['y'] is not None and e['situation'] != 'penalty':
                # Arrêts par zone de tir (P2-44) : tirs cadrés LOCALISÉS hors penalty (le penalty a sa propre ligne).
                gz = S.setdefault('gardiennes_zone', {}).setdefault((other(e['equipe']), e['gardienne']), {})
                cz = gz.setdefault(pool.shot_zone(e['x'], e['y'], 'gauche'), dict(cadres=0, arrets=0))
                cz['cadres'] += 1
                cz['arrets'] += e['issue'] == 'arret'
    minutes, plusminus, lineups_ok = playing_time(events)
    # P1-135 : période non codée avant la dernière codée = entrées, sorties et buts inconnus pendant ce temps ; avant, une
    # joueuse entrée en P1 « jouait » toute la P2 non codée et son +/- ignorait les buts de cette période.
    lineup_gaps = [p for p in range(1, max(periods) + 1) if p not in periods] if lineups_ok else []
    if lineup_gaps:
        minutes, plusminus = {}, {}
    for k, m in minutes.items():
        P[k]['_sec'] = m
    for k, c in P.items():
        sec = c.pop('_sec', None)
        S['joueuses'][k] = dict(c, minutes=sec / 60 if sec is not None else None,
                                plus_moins=plusminus.get(k) if lineups_ok else None)
    S['temps_de_jeu_disponible'] = lineups_ok
    # P2-230 : nom lu dans les fichiers importés (colonne « Nom » / « Player », « 7 Dupont »), rattaché au bonnet.
    S['noms_joueuses'] = {(e['equipe'], e['joueur']): e['nom'] for e in events if e.get('nom') and e.get('joueur')}
    # P2-234 : gardienne nommée sur un tir = joueuse de l'équipe adverse (le nom porté comme tireuse prime).
    for e in events:
        if e.get('nom_gardienne') and e.get('gardienne') and e['equipe'] in ('A', 'B'):
            S['noms_joueuses'].setdefault(('B' if e['equipe'] == 'A' else 'A', e['gardienne']), e['nom_gardienne'])
        # P2-237 : passeuse décisive d'un tir / receveuse d'une passe = même équipe.
        if e.get('nom_joueur2') and e.get('joueur2') and e['type'] in ('tir', 'passe') and e['equipe'] in ('A', 'B'):
            S['noms_joueuses'].setdefault((e['equipe'], e['joueur2']), e['nom_joueur2'])
        # P2-1080 : auteure d'une exclusion / d'un penalty provoqués = joueuse de l'équipe adverse de la fautive.
        if e.get('nom_joueur2') and e.get('joueur2') and e['type'] in ('exclusion', 'penalty_concede') and e['equipe'] in ('A', 'B'):
            S['noms_joueuses'].setdefault(('B' if e['equipe'] == 'A' else 'A', e['joueur2']), e['nom_joueur2'])
    S['temps_de_jeu_lacune'] = lineup_gaps

    # Chronologie du score et séries
    sc = {'A': 0, 'B': 0}
    for g in goals:
        sc[g['equipe']] += 1
        S['timeline'].append(dict(t=g['t'], periode=g['periode'], chrono=g['chrono'], equipe=g['equipe'], joueur=g['joueur'],
                                  passeuse=g['joueur2'] if g['situation'] != 'penalty' else '',
                                  passeuse_deduite=bool(g.get('passeuse_deduite')), video_s=g['video_s'], A=sc['A'], B=sc['B'], situation=g['situation']))
    best = {'A': 0, 'B': 0}; run, cur = 0, None
    for g in goals:
        run = run + 1 if g['equipe'] == cur else 1; cur = g['equipe']
        best[cur] = max(best[cur], run)
    S['meilleure_serie'] = best
    S['deroule_score'] = score_flow(S['timeline'], S.get('bornes_periodes') or {})
    S['apres_temps_mort'] = after_timeouts(events)
    S['apres_exclusion'] = after_exclusions(events, excl_window)
    S['tirs_joueuse_situation'] = shots_by_player_situation(shots)
    S['tirs_joueuse_zone'] = shots_by_player_zone(shots, pool)
    S['fautes_joueuse_periode'] = fouls_by_player_period(events)
    # Exclusions et penalties concédés, dans l'ordre, avec la suite factuelle (but adverse dans les 20 s suivantes,
    # même période : durée d'une exclusion) — calculée depuis le codage, jamais devinée.
    S['fautes_graves'] = []
    even_excl = advanced.simultaneous_exclusions(events)  # P1-891
    S['exclusions_simultanees'] = len(even_excl) // 2
    carried = advanced.carried_exclusions(events, excl_window)  # P1-892
    grave_fouls = Counter()  # P2-478 : exclusion définitive (3e faute, brutalité…) repérée dans l'ordre du jeu
    for e in sorted(events, key=lambda x: x['t']):
        if e['type'] not in ('exclusion', 'penalty_concede'):
            continue
        definitive = definitive_foul(e, grave_fouls)
        # P1-136 : pour une exclusion, un but sur penalty ne compte pas (il suit une AUTRE faute, qui a sa propre ligne)
        # — même règle que « Exclusions adverses suivies d'un but (hors penalty) » ; avant, les deux sections se
        # contredisaient. Pour un penalty concédé, tout but adverse compte (le penalty converti en premier).
        after = [g for g in goals if g['equipe'] == other(e['equipe']) and g['periode'] == e['periode']
                 and 0 <= g['t'] - e['t'] <= excl_window and (e['type'] == 'penalty_concede' or g['situation'] != 'penalty')]
        if e['type'] == 'exclusion':
            # P1-215 : un but met fin à l'exclusion (retour de l'exclue) — seul le PREMIER but de la fenêtre compte,
            # comme dans « Exclusions adverses suivies d'un but » (after_exclusions). Avant, un but de l'équipe en
            # infériorité suivi d'un but adverse dans les 20 s donnait « oui » ici et « suivie d'un but encaissé » là.
            # P1-1564 : l'exclusion continue à la période suivante (art. 2.3.8.1), situation codée ou non.
            first = next((g for g in sorted(goals, key=lambda g: g['t'])
                          if ((g['periode'] == carried.get(id(e), e)['periode'] and 0 <= g['t'] - e['t'] <= excl_window)
                              or (g['periode'] == e['periode'] + 1 and advanced.in_exclusion_window(e, g, excl_window)))
                          and g['situation'] != 'penalty'),
                         None)
            if id(e) in even_excl:
                first = None  # P1-891 : but marqué à égalité numérique, pas la suite d'une infériorité
            after = [first] if first is not None and first['equipe'] == other(e['equipe']) else []
        S['fautes_graves'].append(dict(t=e['t'], periode=e['periode'], chrono=e['chrono'], equipe=e['equipe'],
                                       type=e['type'], joueur=e['joueur'], provoquee_par=e['joueur2'],
                                       video_s=e['video_s'], but_adverse_20s=bool(after),
                                       note=(e.get('note') or '').strip(), definitive=definitive,
                                       simultanee=id(e) in even_excl,
                                       suite_codee=e['type'] == 'exclusion' and advanced.next_period_coded(events, e),  # P1-1564
                                       fautes_perso=grave_fouls[(e['equipe'], e['joueur'])] if e['joueur'] else 0))
    from analytics import consistency
    for k, rec in consistency.personal_fouls(events).items():
        if k in S['joueuses']:
            S['joueuses'][k]['fautes_perso'] = rec['fautes']
    S['coherence'] = consistency.checks(coded, pool, names, shootout=shootout, rules=rules)
    # Types d'événements effectivement codés : un type jamais codé est « non codé », pas zéro (rapport, comparatif).
    S['types_codes'] = sorted({e['type'] for e in events})
    # P1-245 : équipe sans AUCUNE action codée alors que l'autre en a (codage de sa seule équipe) : ses buts, tirs et
    # fautes sont inconnus -> score, supériorités, arrêts adverses non mesurés (avant : « 2 – 0 », « jamais en tête »).
    # Seulement sur un vrai codage (≥ ONE_TEAM_MIN_EVENTS actions de l'autre équipe) : un extrait de quelques lignes
    # (une action, un but) ne dit pas que l'adversaire n'a rien fait de notable.
    # P1-301 : idem quand ses seules lignes sont des actions que le codage de l'AUTRE équipe enregistre à son nom (fautes
    # commises = exclusions / penalties obtenus par l'équipe codée, temps morts) : avant, « 1 – 0 », « 0 tir »,
    # « jamais en tête » pour un adversaire dont aucun tir ni aucune possession n'était codé.
    S['equipes_non_codees'] = [T for T in ('A', 'B')
                               if not any(e['equipe'] == T and e['type'] not in OPPONENT_LOGGED_TYPES for e in events)
                               and sum(e['equipe'] == other(T) for e in events) >= ONE_TEAM_MIN_EVENTS]
    S['equipes_non_codees_fautes'] = [T for T in S['equipes_non_codees'] if any(e['equipe'] == T for e in events)]
    # P2-2444 : équipe sans aucune action propre codée dans un extrait court (< ONE_TEAM_MIN_EVENTS, ses chiffres restent 0) :
    # dite sous le score (listes, bandeau : « score non mesuré », P1-318) — ses 0 ne sont pas mesurés.
    S['equipes_sans_action'] = [T for T in ('A', 'B') if T not in S['equipes_non_codees']
                                and not any(e['equipe'] == T and e['type'] not in OPPONENT_LOGGED_TYPES for e in events)
                                and any(e['equipe'] == other(T) for e in events)]
    # P1-280 : fautes ordinaires codées pour une seule équipe -> celles de l'autre sont inconnues (« – »), pas « 0 » : au
    # water-polo une faute ordinaire est sifflée sur presque chaque possession, aucune équipe n'en commet zéro sur un
    # match ; leur absence d'un côté dit seulement qu'elles n'y ont pas été codées (ex. un fichier par équipe).
    # P1-298 : possessions codées pour une seule équipe -> celles de l'autre sont inconnues (« – »), pas « 0 » : une équipe
    # qui a joué (tirs, actions codées) a forcément eu le ballon ; l'absence de lignes « possession » de son côté dit
    # seulement qu'elles n'y ont pas été codées (avant : « Possessions 1 – 0 » au comparatif).
    S['possessions_inconnues'] = [T for T in ('A', 'B') if not any(e['type'] == 'possession' and e['equipe'] == T for e in events)
                                  and any(e['type'] == 'possession' and e['equipe'] == other(T) for e in events)]
    # P1-306 : lignes « perte » codées pour une seule équipe et AUCUNE possession codée pour l'autre -> ses pertes sont
    # inconnues aussi (avant : « Pertes de balle 3 – 0 », 0 perte par joueuse) : comme les fautes ordinaires (P1-280),
    # une équipe perd des ballons sur tout match ; leur absence dit seulement qu'elles n'y ont pas été codées (fichier
    # d'une équipe). Équipe dont des possessions sont codées : pertes mesurées par leurs issues (inchangé, 0 possible).
    S['pertes_inconnues'] = [T for T in ('A', 'B')
                             if not any(e['type'] in ('possession', 'perte') and e['equipe'] == T for e in events)
                             and any(e['type'] in ('possession', 'perte') and e['equipe'] == other(T) for e in events)]
    S['fautes_inconnues'] = [T for T in ('A', 'B') if not any(e['type'] == 'faute' and e['equipe'] == T for e in events)
                             and any(e['type'] == 'faute' and e['equipe'] == other(T) for e in events)]
    # P1-103 : types codés pour une équipe mais JAMAIS avec la joueuse (colonne joueur vide partout) — les colonnes
    # individuelles correspondantes de cette équipe sont inconnues (« – »), pas « 0 » pour chaque joueuse.
    S['types_sans_joueuse'], S['types_avec_joueuse'] = {}, {}
    for T in ('A', 'B'):
        mine = [e for e in events if e['equipe'] == T]
        S['types_avec_joueuse'][T] = sorted({e['type'] for e in mine if e['joueur']})
        S['types_sans_joueuse'][T] = sorted({e['type'] for e in mine} - set(S['types_avec_joueuse'][T]))
    # Même règle pour les exclusions / penalties PROVOQUÉS (joueur2 de la faute adverse) : équipe bénéficiaire dont
    # aucune faute adverse ne porte la provocatrice.
    fouls = [e for e in events if e['type'] in ('exclusion', 'penalty_concede') and e['equipe'] in ('A', 'B')]
    S['provocations_sans_joueuse'] = [T for T in ('A', 'B') if any(other(e['equipe']) == T for e in fouls)
                                      and not any(other(e['equipe']) == T and e['joueur2'] for e in fouls)]
    # P1-237 : même règle par type de faute (exclusions provoquées et penalties obtenus sont deux colonnes).
    S['provocations_sans_joueuse_type'] = {
        ft: [T for T in ('A', 'B') if any(other(e['equipe']) == T and e['type'] == ft for e in fouls)
             and not any(other(e['equipe']) == T and e['type'] == ft and e['joueur2'] for e in fouls)]
        for ft in ('exclusion', 'penalty_concede')}
    # P1-104 : passes codées pour une équipe sans jamais la receveuse (joueur2) = passes reçues inconnues, pas 0.
    passes = [e for e in events if e['type'] == 'passe']
    S['receptions_sans_receveuse'] = [T for T in ('A', 'B') if any(e['equipe'] == T for e in passes)
                                      and not any(e['equipe'] == T and e['joueur2'] for e in passes)]
    # P1-299 : passes codées pour une seule équipe -> passes (données, reçues) de l'autre inconnues, pas « 0 » pour chaque
    # joueuse : une équipe fait toujours des passes (le bloc « Passes et réseau » disait déjà « Aucune passe codée »).
    # P1-300 : même règle pour les duels (un duel codé pour une équipe a forcément été disputé contre l'autre) et les
    # relances de la gardienne (chaque gardienne relance) : « 0/0 » chez l'équipe sans ligne codée serait inventé.
    S['inconnus_un_cote'] = {
        t: [T for T in ('A', 'B') if not any(e['type'] == t and e['equipe'] == T for e in events)
            and any(e['type'] == t and e['equipe'] == other(T) for e in events)]
        for t in ('passe', 'duel', 'relance')}
    S['passes_inconnues'] = S['inconnus_un_cote']['passe']
    # Supériorité / infériorité mesurées seulement si des exclusions sont codées ou si au moins une possession / un tir
    # porte une situation autre que « jeu placé » (valeur par défaut d'une colonne vide) : sinon 0/0 serait faux (P1-41).
    # P1-168 : seules les situations 6c5 / 5c6 comptent ; un tir « penalty » ou « contre_attaque » (situation nécessaire
    # pour identifier le penalty / la transition) ne dit rien des exclusions : supériorité non mesurée, pas « 0/0 ».
    S['situations_codees'] = (any(e['type'] == 'exclusion' for e in events)
                              or any(e['type'] in ('tir', 'possession') and e['situation'] in SUPERIORITY_SITUATIONS
                                     for e in events))
    # P1-315 : colonne « situation » remplie sur au moins un tir (autre que la valeur par défaut « jeu placé ») : sinon
    # les buts / tirs par situation d'une joueuse (export CSV) sont inconnus hors jeu placé, pas 0.
    # P1-376 : un tir de penalty (situation tirée du TYPE d'action, que tout codage note) ne prouve pas que les
    # situations de jeu sont codées : sinon contre-attaque / supériorité « 0 » mesurés pour chaque joueuse.
    S['situations_tirs_codees'] = any(e['situation'] not in UNSPECIFIED_SITUATIONS + ('penalty',) for e in shots)
    S['tirs_penalty_codes'] = any(e['situation'] == 'penalty' for e in shots)
    # Contre-attaques comptées sur les possessions « contre_attaque » : mesurées seulement si la situation est codée sur
    # au moins une possession ; possessions toutes en « jeu placé » (colonne vide) = non mesuré, pas 0 (P1-45).
    # Contres mesurés si des lignes « contre » sont codées ou si au moins un tir a l'issue « contre » (P1-46).
    S['contres_mesures'] = any(e['type'] == 'contre' for e in events) or any(e['issue'] == 'contre' for e in shots)
    # Penalties mesurés si des fautes « penalty_concede » sont codées ou si au moins un tir de penalty est codé (P1-81 :
    # le plancher P1-72 affichait « – » non codé à côté du penalty tiré quand la faute n'était pas codée).
    S['exclusions_mesurees'] = any(e['type'] == 'exclusion' or (e['type'] == 'possession' and e['issue'] == 'exclusion_obtenue')
                                   for e in events)
    S['penalties_mesures'] = (any(e['type'] == 'penalty_concede' for e in events)
                              or any(e['situation'] == 'penalty' for e in shots)
                              or any(e['type'] == 'possession' and e['issue'] == 'penalty_obtenu' for e in events))
    # Passes décisives mesurées seulement si au moins un but porte sa passeuse (colonne joueur2) ou si des passes sont
    # codées : un codage sans passeuse affichait « 0 passe décisive » pour toutes les joueuses (P1-83).
    # P1-313 : des passes codées SANS aucun tir codé ne mesurent pas les passes décisives (aucun but connu à
    # attribuer) : « Passes déc. 0 » pour chaque passeuse était inventé.
    S['passes_dec_mesurees'] = (any(e['issue'] == 'but' and e['joueur2'] and e['situation'] != 'penalty' for e in shots)
                                or (bool(shots) and any(e['type'] == 'passe' for e in events)))
    # P1-105 : même règle par équipe — une équipe dont aucun but (hors penalty) ne porte la passeuse et qui n'a aucune
    # passe codée a des passes décisives inconnues (codage des passeuses pour l'autre équipe seulement), pas « 0 ».
    S['passes_dec_inconnues'] = [T for T in ('A', 'B')
                                 if any(e['equipe'] == T and e['situation'] != 'penalty' for e in goals)
                                 and not any(e['equipe'] == T and e['joueur2'] and e['situation'] != 'penalty'
                                             for e in goals)
                                 and not any(e['type'] == 'passe' and e['equipe'] == T for e in events)]
    S['contre_attaques_codees'] = any(e['type'] == 'possession' and e['situation'] not in UNSPECIFIED_SITUATIONS for e in events)
    # P1-210 : les BUTS en contre-attaque sont mesurés dès qu'un tir porte la situation « contre_attaque » (le tableau
    # « par situation » les compte déjà) ; seul le NOMBRE de contre-attaques exige des possessions codées (P1-45, P1-84).
    # Avant, « Buts encaissés en contre-attaque – » et l'export « Buts en contre-attaque » vide contredisaient
    # « Contre-attaque 1/1 » du même rapport.
    S['buts_contre_attaque_mesures'] = (S['contre_attaques_codees']
                                        or any(e['situation'] == 'contre_attaque' for e in shots))
    S['qualite'] = dict(evenements=len(events), tirs=len(shots),
                        tirs_localises=sum(e['x'] is not None for e in shots),
                        tirs_hors_bassin=sum('position_saisie' in e for e in shots),
                        possessions_codees=sum(e['type'] == 'possession' for e in events),
                        tirs_avec_tireuse=sum(bool(e['joueur']) for e in shots),
                        tirs_situation_heritee=sum(bool(e.get('situation_heritee')) for e in shots),
                        periodes_non_codees=missing_regular_periods(events))
    return S


def player_stat_measured(S, team, types, provoked=False, received=False, assist=False):
    """Colonne individuelle (types d'événements ``types``) mesurée pour les joueuses de ``team`` (P1-103).

    Non mesurée si aucun de ces types n'est codé dans le match, ou si ceux codés pour cette équipe ne portent jamais la
    joueuse (alors « 0 » serait inventé pour chacune). ``received`` : passes reçues (joueur2 de la passe). Type codé
    dans le match mais pas pour cette équipe : mesuré (0 probable, l'adversaire en a), sauf les fautes (P1-280),
    les passes (P1-299), les duels et relances (P1-300) : une équipe en a toujours. ``provoked`` : exclusions /
    penalties provoqués (joueur2 de la faute adverse).
    ``assist`` : passes décisives (passeuse en joueur2 des buts, P1-83 / P1-105).
    Ancien instantané sans les clés : comportement d'avant."""
    if assist:
        return bool(S.get('passes_dec_mesurees', True)) and team not in (S.get('passes_dec_inconnues') or [])
    if tuple(types) == ('faute',) and team in (S.get('fautes_inconnues') or []):
        return False  # P1-280 : fautes ordinaires codées pour l'autre équipe seulement
    if len(types) == 1 and team in ((S.get('inconnus_un_cote') or {}).get(types[0]) or []):
        return False  # P1-299 / P1-300 : passes, duels, relances codés pour l'autre équipe seulement
    if tuple(types) == ('passe',) and team in (S.get('passes_inconnues') or []):
        return False  # P1-299 (instantané sans « inconnus_un_cote »)
    if 'exclusion' in types and not provoked and team in (S.get('exclusions_un_seul_cote') or {}):
        return False  # P1-335 : exclusions de l'équipe probablement non codées (l'autre : 6 ou plus, elle : aucune)
    if 'exclusion' in types and provoked and other(team) in (S.get('exclusions_un_seul_cote') or {}):
        return False  # P1-335 : exclusions provoquées = exclusions adverses, non codées
    if tuple(types) == ('perte',) and team in (S.get('pertes_inconnues') or []):
        return False  # P1-305 : pertes de l'équipe non mesurées (ni ligne « perte » ni possession codée, P1-298)
    coded = S.get('types_codes')
    if coded is not None and not set(types) & set(coded):
        return False
    if provoked:
        by_type = S.get('provocations_sans_joueuse_type')
        if by_type is not None and len(types) == 1 and types[0] in by_type:
            return team not in (by_type[types[0]] or [])  # P1-237 : une seule sorte de faute provoquée
        return team not in (S.get('provocations_sans_joueuse') or [])
    if received:
        return team not in (S.get('receptions_sans_receveuse') or [])
    missing = set(types) & set((S.get('types_sans_joueuse') or {}).get(team) or [])
    attributed = set(types) & set((S.get('types_avec_joueuse') or {}).get(team) or [])
    # Mesurée si l'un des types demandés est attribué à une joueuse de l'équipe (ex. fautes perso : exclusions sans
    # fautive mais penalties avec — total partiel, comme les autres colonnes).
    return not missing or bool(attributed)


_LINEUP_RANK = {'sortie': 1, 'entree': 2}


def _is_penalty_shot(e):
    return e['type'] == 'tir' and e.get('situation') == 'penalty'


def lineup_order(events):
    """Événements dans l'ordre du jeu pour les entrées / sorties (P1-213) : au même instant, les actions d'abord (un but
    marqué puis un changement pendant l'arrêt de jeu : le but appartient aux joueuses qui étaient dans l'eau), puis les
    sorties, puis les entrées (un changement codé « entrée » avant « sortie » ne fait pas 8 joueuses en jeu ; fin de
    période P1 0:00 et début de P2 8:00 tombent au même instant : sortie puis entrée = joueuse toujours en jeu).
    Exception : un penalty se tire chrono arrêté, au même instant que la faute, et un changement de gardienne AVANT le
    penalty est courant — au même instant qu'un tir de penalty, l'ordre des lignes est gardé (rien n'est deviné).
    Avant, l'ordre des lignes du fichier décidait toujours. Tri stable : l'ordre des autres événements est inchangé."""
    out = sorted(events, key=lambda e: (e['t'], 1 if e['type'] in _LINEUP_RANK or _is_penalty_shot(e) else 0))
    i = 0
    while i < len(out):
        j = i
        while j < len(out) and out[j]['t'] == out[i]['t']:
            j += 1
        block = [e for e in out[i:j] if e['type'] in _LINEUP_RANK or _is_penalty_shot(e)]
        if block and not any(_is_penalty_shot(e) for e in block):
            out[j - len(block):j] = sorted(block, key=lambda e: _LINEUP_RANK[e['type']])
            out[i:j] = _actor_enters_first(out[i:j])
        i = j
    return out


def _actor_enters_first(seg):
    """P1-1030 : au même instant, une joueuse dont l'ENTRÉE est codée et qui marque (ou fait une autre action) à cet
    instant était forcément dans l'eau avant son action : son entrée passe avant les actions. Avant, « actions
    d'abord » (P1-213) lui retirait son propre but du +/- et la signalait « pas en jeu ». Si son équipe a exactement
    une sortie et une entrée à cet instant (un changement), la sortie passe aussi avant (sinon 8 joueuses dans l'eau
    pour ce but) ; plusieurs changements : seule l'entrée est avancée (on ne devine pas qui est sortie)."""
    actors = {(e['equipe'], e['joueur']) for e in seg if e['type'] not in _LINEUP_RANK and e.get('joueur')}
    first = [e for e in seg if e['type'] == 'entree' and e.get('joueur') and (e['equipe'], e['joueur']) in actors]
    if not first:
        return seg
    for team in {e['equipe'] for e in first}:
        ins = [e for e in seg if e['type'] == 'entree' and e['equipe'] == team]
        outs = [e for e in seg if e['type'] == 'sortie' and e['equipe'] == team]
        if len(ins) == 1 and len(outs) == 1 and (outs[0]['equipe'], outs[0]['joueur']) not in actors:
            first = outs + first
    moved = {id(e) for e in first}
    return first + [e for e in seg if id(e) not in moved]


MAX_PERSONAL_FOULS = 3
# Notes posées par app_bridge sur les exclusions « pour le reste du match » (P2-92 brutalité, P2-131 EWS).
# P1-743 : « exclusion définitive » (type ou issue d'une exclusion) = pour le reste du match, comme l'EWS.
DEFINITIVE_EXCLUSION_NOTES = ('brutalité', 'exclusion avec remplacement', 'exclusion définitive')


def definitive_foul(e, fouls):
    """Faute (exclusion / penalty concédé avec fautive codée) qui exclut la joueuse pour le reste du match : 3e faute
    personnelle, ou exclusion notée brutalité / exclusion avec remplacement. « fouls » (Counter) est mis à jour ; à
    appeler dans l'ordre du jeu, une fois par événement (P1-239, P1-241)."""
    if e['type'] not in ('exclusion', 'penalty_concede') or not e['joueur']:
        return False
    if brutality_second_row(e, fouls):
        return False
    k = (e['equipe'], e['joueur'])
    fouls[k] += 1
    note = (e.get('note') or '').strip().lower()
    return fouls[k] == MAX_PERSONAL_FOULS or ((e['type'] == 'exclusion' or note.startswith('brutalité'))
                                              and note.startswith(DEFINITIVE_EXCLUSION_NOTES))


def brutality_second_row(e, seen):
    """P1-1050 : une brutalité est lue en DEUX lignes de la même joueuse au même instant (exclusion + penalty concédé,
    toutes deux notées « brutalité », P2-92) mais c'est UNE faute personnelle. Rend True pour la 2e ligne (déjà comptée) ;
    ``seen`` (Counter ou dict) garde la trace. Avant, une joueuse auteure d'une seule faute puis d'une brutalité avait
    « 3 fautes personnelles ⛔ » et le rapport disait « exclue pour le reste du match (3e faute personnelle) ».
    P1-1061 : même règle pour toute paire exclusion + penalty concédé de la même joueuse au même instant, sans note
    (import « Exclusion + penalty », P1-743 / P1-744) : World Aquatics (CR 2026, art. 17.1) inscrit UNE faute personnelle
    par faute d'exclusion ou de penalty ; le penalty accordé avec une exclusion (action violente, art. 10.8.2 ; entrée
    irrégulière, art. 11.1.6.2 : « only one Personal Foul ») est la sanction du même acte. L'exclusion et le penalty
    restent comptés chacun dans leur colonne. Deux lignes du MÊME type au même instant : jamais fusionnées ici."""
    if e.get('type') not in ('exclusion', 'penalty_concede') or not e.get('joueur'):
        return False
    key = ('_acte', e['equipe'], e['joueur'], e['periode'], e['t'])
    prev = seen.get(key)
    if prev in ('exclusion', 'penalty_concede') and prev != e['type']:
        seen[key] = 'paire'
        return True
    if not prev:
        seen[key] = e['type']
    return False


def drop_minutes_if_length_contradicted(S, longer, period_s):
    """P1-2600 (suite de P1-2590, sonde 699 : périodes réglées à 7:00, tableau lu « Q2 7:44 ») : le temps de jeu des
    joueuses est un temps ÉCOULÉ calculé sur la durée réglée (une titulaire qui joue toute la P1 compte 7:00 même si la
    période dure 8:00) ; quand le tableau lu par la vidéo contredit cette durée (chrono lu au-dessus de la durée EN
    VIGUEUR + 5 s), les minutes ne sont plus mesurées (None, raison dans ``S['minutes_duree_contredite']``). Le +/- (ordre
    des buts et des entrées / sorties) reste. Durée corrigée ensuite : rien ne change. Renvoie True si appliqué."""
    if not (isinstance(longer, dict) and longer.get('clock') is not None and S.get('temps_de_jeu_disponible')):
        return False
    length = int(period_s or PERIOD_S)
    if int(longer['clock']) <= length + 5:
        return False
    if not any(c.get('minutes') is not None for c in (S.get('joueuses') or {}).values()):
        return False
    for c in S['joueuses'].values():
        c['minutes'] = None
    S['minutes_duree_contredite'] = {'period': int(longer.get('period') or 1), 'clock': int(longer['clock']),
                                     'length': length}
    return True


def playing_time(events):
    """Temps de jeu et +/- à partir des lignes entree / sortie (titulaires = entree au début de P1).
    P1-239 : une joueuse exclue pour le reste du match (3e faute personnelle — exclusion ou penalty concédé —, brutalité,
    exclusion avec remplacement) quitte l'eau à l'instant de cette faute, même sans « sortie » codée : avant, son temps
    de jeu courait jusqu'à la fin du match et son +/- comptait les buts marqués après son exclusion définitive. Une
    entrée codée ensuite reste lue telle quelle (signalée par consistency : numéro ou équipe à vérifier)."""
    on = {}; total = defaultdict(float); pm = defaultdict(int); seen = False
    fouls = Counter()
    end_t = max((period_end(e) for e in events), default=0)
    for e in lineup_order(events):
        k = (e['equipe'], e['joueur'])
        if e['type'] in ('exclusion', 'penalty_concede'):
            if definitive_foul(e, fouls) and k in on:
                total[k] += e['t'] - on.pop(k)
            continue
        if e['type'] == 'entree' and e['joueur']:
            # P1-138 : entrée d'une joueuse déjà en jeu (titulaires recodés à chaque période, sortie non codée) : le
            # temps continue depuis la 1re entrée. Avant, il repartait de la 2e et perdait le temps déjà joué, alors que
            # le +/- comptait les buts de cet intervalle (temps et +/- incohérents). Signalé par consistency (4h).
            seen = True; on.setdefault(k, e['t'])
            # Joueuse entrée = +/- mesuré, même si aucun but n'est marqué pendant son temps de jeu : 0, pas « – »
            # (avant, seules les joueuses présentes lors d'un but avaient un +/-, P1-89).
            pm[k] += 0
        elif e['type'] == 'sortie' and k in on:
            total[k] += e['t'] - on.pop(k)
        elif e['type'] == 'tir' and e['issue'] == 'but':
            for (team, j) in on:
                pm[(team, j)] += 1 if team == e['equipe'] else -1
    for k, t0 in on.items():
        total[k] += end_t - t0
    return dict(total), dict(pm), seen


def score_flow(timeline, bornes, filmed_end=None, filmed_start=None, unfilmed=None):
    """``unfilmed`` (P2-1474) : morceaux du match absents de la vidéo À L'INTÉRIEUR d'une période codée PENDANT LESQUELS LE
    SCORE A CHANGÉ (score lu au tableau avant ≠ après) : liste de ``{'debut', 'fin', 'buts'}`` (temps écoulés, buts
    marqués pendant le morceau d'après le tableau). Un morceau sans changement de score ne change rien (score de chaque
    équipe croissant : même équipe en tête avant, pendant et après). Si les buts du morceau sont codés (instant dans le
    morceau) : le morceau est retiré du temps mesuré (moment exact du but non vu : équipe en tête inconnue pendant le
    morceau ; ``temps['non_filme']``) et coupe les périodes sans marquer. Sinon (but non filmé absent du codage : score
    codé faux ensuite) : temps en tête, disette et dernière minute mesurés jusqu'au début du morceau (comme ``filmed_end``).

    ``filmed_end`` (P2-1468) : temps écoulé où s'arrête la vidéo qui a servi au codage (dernière lecture du tableau,
    vidéo arrêtée en cours de période) : le temps en tête, la plus longue période sans marquer et les buts de la dernière
    minute ne sont mesurés que jusque-là (la suite de la période n'est pas filmée : score inconnu). ``filmed_start``
    (P2-1469) : même borne au début (vidéo commencée en cours de période, score encore 0–0 à la première lecture).

    Déroulé du score (P2-33), calculé sur les buts codés (séance de tirs au but exclue en amont) :
    changements d'équipe en tête, égalisations, plus grand écart en faveur de chaque équipe, temps de jeu passé en tête
    ou à égalité entre le début de la 1re période codée et la fin de la dernière (bornes réglées), buts marqués dans la
    dernière minute d'une période (chrono restant ≤ 1:00). Sans but : None
    (rien à dérouler). Temps = None si les bornes des périodes sont inconnues (jamais deviné)."""
    if not timeline:
        return None
    time = None
    # P1-131 : période non codée AVANT la dernière période codée (P1 absente, P2 manquante entre P1 et P3…) = score
    # inconnu pendant ce temps : avant, ce temps était compté « en tête » / « à égalité » et dans la plus longue période
    # sans marquer (« 31:00 sans but » à travers une P2 non codée). Temps en tête et disette non mesurés, raison écrite.
    gaps = [p for p in range(1, max(bornes) + 1) if p not in bornes] if bornes else []
    holes, cut, outside = [], None, None
    if bornes and not gaps:
        start = min(b[0] for b in bornes.values())
        end = max(b[1] for b in bornes.values())
        if filmed_end is not None and start < filmed_end < end:
            end = filmed_end
        if filmed_start is not None and start < filmed_start < end:
            start = filmed_start
        for u in sorted(unfilmed or [], key=lambda u: u['debut']):
            if not start < u['debut'] < u['fin'] <= end:
                continue
            coded = sum(1 for g in timeline if u['debut'] < g['t'] < u['fin'])
            # P3-2172 : buts du morceau par équipe connus (côté du bandeau prouvé) : un but de l'AUTRE équipe codé dans le
            # morceau ne comble pas celui de l'équipe qui a marqué (comme P2-1512 pour un but filmé)
            by_team = u.get('buts_equipes') or {}
            lacking = [T for T in ('A', 'B') if sum(1 for g in timeline if u['debut'] < g['t'] < u['fin']
                                                   and g.get('equipe') == T) < int(by_team.get(T) or 0)]
            # P2-1509 / P2-1512 : coupure décidée au tableau (but filmé absent du codage, ou codé pour l'autre équipe) :
            # jamais un « trou » (un but de l'AUTRE équipe codé dans la fenêtre ne la comble pas)
            if coded >= int(u.get('buts') or 0) and not u.get('tableau') and not lacking:
                holes.append(dict(u, codes=coded))
            else:
                cut = dict(u, codes=coded)  # P2-1474 : but non filmé et non codé : score codé faux à partir d'ici
                if lacking and not u.get('tableau') and coded >= int(u.get('buts') or 0):
                    cut['autre_equipe'] = lacking  # P3-2172 : assez de buts codés dedans, mais pas pour cette équipe
                    cut['codes_autre'] = sum(1 for g in timeline if u['debut'] < g['t'] < u['fin']
                                             and g.get('equipe') not in lacking)
                end = u['debut']
                break
        holes = [h for h in holes if h['fin'] <= end]
        flow = [g for g in timeline if g['t'] <= end] if cut else timeline
        # P2-1713 : but codé juste après l'arrêt de la vidéo (≤ 10 s, toléré par ``filmed_end``) ou juste avant son début :
        # temps non mesuré, raison dite (avant : « bornes des périodes inconnues », alors qu'elles le sont).
        outside = {'apres': sum(1 for g in flow if g['t'] > end) if filmed_end is not None and end == filmed_end else 0,
                   'avant': sum(1 for g in flow if g['t'] < start)
                   if filmed_start is not None and start == filmed_start else 0}
        if end > start and all(start <= g['t'] <= end for g in flow):
            time = {'A': 0.0, 'B': 0.0, 'egalite': 0.0}
            state, last = None, start
            for g in flow:
                time[state or 'egalite'] += g['t'] - last
                diff = g['A'] - g['B']
                state, last = ('A' if diff > 0 else 'B' if diff < 0 else None), g['t']
            time[state or 'egalite'] += end - last
            time['total'] = end - start
            if holes:  # P2-1474 : équipe en tête inconnue pendant un morceau non filmé où le score a changé
                for h in holes:
                    before = [g for g in timeline if g['t'] <= h['debut']]
                    diff = (before[-1]['A'] - before[-1]['B']) if before else 0
                    inside = [g for g in timeline if h['debut'] < g['t'] < h['fin']]
                    # temps compté pendant le morceau, état par état (buts codés dans le morceau à un instant non vu)
                    marks = [h['debut']] + [g['t'] for g in inside] + [h['fin']]
                    states = [diff] + [g['A'] - g['B'] for g in inside]
                    for (a, b), dv in zip(zip(marks, marks[1:]), states):
                        time['A' if dv > 0 else 'B' if dv < 0 else 'egalite'] -= b - a
                    time['total'] -= h['fin'] - h['debut']
                time['non_filme'] = sum(h['fin'] - h['debut'] for h in holes)
    last_minute = None
    if bornes and all(g.get('periode') in bornes for g in timeline):
        last_minute = {'A': 0, 'B': 0}
        for g in timeline:
            if 0 <= bornes[g['periode']][1] - g['t'] <= 60:
                last_minute[g['equipe']] += 1
        if filmed_end is not None and any(b[0] < filmed_end < b[1] for b in bornes.values()):
            last_minute = None  # P2-1468 : dernière minute d'une période codée non filmée : non mesurée
        if last_minute is not None and time is not None and (cut or any(
                b[1] - 60 < h['fin'] and h['debut'] < b[1] for h in holes for b in bornes.values())):
            last_minute = None  # P2-1474 : but non filmé dans (ou avant) une dernière minute : non mesurée
    # P2-1511 : but absent du codage (non filmé, P2-1474, ou lu au tableau, P2-1509) : score codé faux ensuite ;
    # changements en tête, égalisations, plus grand écart et séries ne sont comptés que jusque-là (avant : « 0
    # égalisation » alors que le tableau montrait l'égalisation oubliée).
    counted = [g for g in timeline if g['t'] <= cut['debut']] if (time is not None and cut) else timeline
    leader, changes, ties = None, 0, 0
    max_lead = {'A': 0, 'B': 0}
    for g in counted:
        diff = g['A'] - g['B']
        now = 'A' if diff > 0 else 'B' if diff < 0 else None
        if now is None:
            ties += 1
        elif leader is not None and now != leader:
            changes += 1
        if now is not None:
            leader = now
            max_lead[now] = max(max_lead[now], abs(diff))
    # Plus longue série de buts consécutifs sans réponse adverse, par équipe (P2-41).
    runs, cur, cur_team = {'A': 0, 'B': 0}, 0, None
    for g in counted:
        cur = cur + 1 if g['equipe'] == cur_team else 1
        cur_team = g['equipe']
        runs[cur_team] = max(runs[cur_team], cur)
    # Plus longue disette (temps de jeu sans marquer) par équipe, seulement si les bornes sont connues.
    drought = None
    if time is not None:
        drought = {}
        for team in ('A', 'B'):
            marks = [start] + [g['t'] for g in timeline if g['equipe'] == team and g['t'] <= end] + [end]
            # P2-1474 : un morceau non filmé où le score a changé coupe la période sans marquer (but à un instant non vu)
            spans = []
            for a, b in zip(marks, marks[1:]):
                for h in holes:
                    if a < h['fin'] and h['debut'] < b:
                        spans.append(max(0.0, h['debut'] - a))
                        a = max(a, h['fin'])
                spans.append(max(0.0, b - a))
            drought[team] = max(spans)
    return {'changements_en_tete': changes, 'egalisations': ties, 'ecart_max': max_lead, 'temps': time,
            'derniere_minute': last_minute, 'serie_max': runs, 'disette_max': drought, 'periodes_manquantes': gaps,
            'fin_filmee': filmed_end if time is not None and filmed_end is not None and time['total'] and
            start + time['total'] == filmed_end else None,
            'debut_filme': filmed_start if time is not None and filmed_start is not None and start == filmed_start
            else None,
            'trous_non_filmes': holes if time is not None and holes else [],
            'coupure_non_filmee': cut if time is not None and cut else None,
            'buts_hors_bornes_video': outside if time is None and outside and any(outside.values()) else None}


TIMEOUT_WINDOW_S = 35


def after_timeouts(events, filmed_end=None):
    """Suite de chaque temps mort (P2-34) : 1er tir de l'équipe qui l'a demandé dans les 35 s suivantes de la même
    période (une possession après un temps mort dure au plus 28-30 s). Par équipe : temps morts, suivis d'un tir,
    suivis d'un but. None si aucun temps mort n'est codé (non mesuré, pas zéro). Un tir précédé d'une possession adverse
    codée après le temps mort n'est pas une suite du temps mort (P1-79)."""
    timeouts = [e for e in events if e['type'] == 'temps_mort' and e['equipe'] in ('A', 'B')]
    if not timeouts:
        return None
    out = {T: {'temps_morts': 0, 'suivis_tir': 0, 'suivis_but': 0, 'sans_tir_fin_periode': 0} for T in ('A', 'B')}
    if filmed_end is not None:  # P2-1497 : clé ajoutée seulement quand une fin de vidéo borne le codage
        for rec in out.values():
            rec['sans_tir_fin_video'] = 0
    shots = sorted((e for e in events if e['type'] == 'tir'), key=lambda e: e['t'])
    rank = {id(e): i for i, e in enumerate(events)}
    for to in timeouts:
        rec = out[to['equipe']]
        rec['temps_morts'] += 1
        nxt = next((e for e in shots if e['equipe'] == to['equipe'] and e['periode'] == to['periode']
                    and 0 <= e['t'] - to['t'] <= TIMEOUT_WINDOW_S
                    # P1-966 : tir écrit AVANT le temps mort au même instant (tir, corner, puis temps mort) : il ne le suit pas.
                    and (e['t'] > to['t'] or rank[id(e)] > rank[id(to)])), None)
        # P1-79 : possession ADVERSE codée entre le temps mort et ce tir = ballon perdu entre-temps ; le tir appartient à
        # une possession ultérieure, il ne « suit » pas le temps mort (une possession adverse au même instant que le tir
        # est celle qui suit le tir).
        if nxt is not None and any(p['type'] == 'possession' and p['equipe'] != to['equipe'] and p['periode'] == to['periode']
                                   and to['t'] < p['t'] < nxt['t'] for p in events):
            nxt = None
        # P1-1051 : même règle sans possessions codées (codage le plus courant) : perte de l'équipe, interception ou tir
        # ADVERSE entre le temps mort et ce tir = ballon perdu entre-temps. Avant, « temps mort suivi d'un tir » comptait le
        # tir d'une attaque suivante (temps mort, perte, tir adverse, puis tir 30 s plus tard).
        if nxt is not None and any(p['periode'] == to['periode'] and to['t'] < p['t'] < nxt['t']
                                   and ((p['type'] == 'perte' and p['equipe'] == to['equipe'])
                                        or (p['type'] in ('tir', 'interception') and p['equipe'] != to['equipe']))
                                   for p in events):
            nxt = None
        if nxt is not None:
            rec['suivis_tir'] += 1
            rec['suivis_but'] += nxt['issue'] == 'but'
        elif period_end(to) - to['t'] < TIMEOUT_WINDOW_S:
            # P2-128 : temps mort sans tir à moins de 35 s de la fin de la période : la période a pu s'achever avant
            # le tir (fenêtre incomplète) — signalé pour ne pas le lire comme une possession ratée.
            rec['sans_tir_fin_periode'] += 1
        elif filmed_end is not None and 0 <= filmed_end - to['t'] < TIMEOUT_WINDOW_S:
            # P2-1497 : temps mort sans tir à moins de 35 s de la fin de la VIDÉO qui borne le codage (P2-1468) : la
            # suite n'est pas filmée, donc pas codée — fenêtre incomplète, pas « non suivi d'un tir ».
            rec['sans_tir_fin_video'] += 1
    return out


EXCLUSION_WINDOW_S = 20


def after_exclusions(events, window_s=EXCLUSION_WINDOW_S, filmed_end=None):
    """Suite de chaque exclusion temporaire (P2-43) : but marqué / encaissé dans les 20 s (18 s depuis 2025) de jeu suivantes, de la même
    période ou du début de la suivante (P1-1564 : l'exclusion continue après la pause, art. 2.3.8.1) (durée réglementaire d'une exclusion). Fait chronologique, indépendant de la colonne « situation » : il ne
    prouve pas que le surnombre durait encore (retour anticipé après changement de possession). Par équipe qui
    BÉNÉFICIE de l'exclusion (= adversaire de l'équipe codée) : exclusions, suivies d'un but, suivies d'un but encaissé.
    Penalties exclus. None si aucune exclusion n'est codée (non mesuré, pas zéro)."""
    # P1-891 : exclusions simultanées (une par équipe) = égalité numérique, aucune équipe n'en bénéficie.
    excl = [e for T in ('A', 'B') for e in advanced.man_down_exclusions(events, T, window_s)]
    if not excl:
        return None
    goals = sorted((e for e in events if e['type'] == 'tir' and e['issue'] == 'but' and e['situation'] != 'penalty'),
                   key=lambda e: e['t'])
    out = {T: {'exclusions': 0, 'suivies_but': 0, 'suivies_but_encaisse': 0, 'fenetre_incomplete': 0} for T in ('A', 'B')}
    if filmed_end is not None:  # P2-1497
        for rec in out.values():
            rec['fenetre_fin_video'] = 0
    for x in excl:
        T = other(x['equipe'])
        rec = out[T]
        rec['exclusions'] += 1
        # P2-127 : exclusion à moins de 20 s de la fin de la période -> fenêtre d'observation tronquée (la période
        # s'arrête avant) : comptée, mais signalée pour ne pas lire « non suivie d'un but » comme un échec du surnombre.
        # P1-1564 : l'exclusion continue à la période suivante (World Aquatics, art. 2.3.8.1) : fenêtre tronquée seulement si
        # aucune période suivante n'est codée (fin du match, ou suite non codée) ; but du début de la période suivante compté.
        truncated = period_end(x) - x['t'] < window_s and not advanced.next_period_coded(events, x)
        rec['fenetre_incomplete'] += truncated
        first = next((g for g in goals if (g['periode'] == x['periode'] and 0 <= g['t'] - x['t'] <= window_s)
                      or (g['periode'] == x['periode'] + 1 and advanced.in_exclusion_window(x, g, window_s))), None)
        if first is not None:
            rec['suivies_but'] += first['equipe'] == T
            rec['suivies_but_encaisse'] += first['equipe'] != T
        elif not truncated and filmed_end is not None and 0 <= filmed_end - x['t'] < window_s:
            # P2-1497 : fenêtre coupée par la fin de la vidéo qui borne le codage (suite non filmée, non codée).
            rec['fenetre_fin_video'] += 1
    return out


def shots_by_player_situation(shots):
    """Tirs de chaque joueuse (bonnet codé) par situation de jeu : {(équipe, bonnet): {situation: {tirs, buts, cadres}}}.

    Seuls les tirs dont la tireuse est codée sont comptés ; situation non saisie = jeu placé (convention de
    ``load_events``, la même que pour les totaux d'équipe par situation). Séance de tirs au but exclue.
    """
    out = defaultdict(lambda: defaultdict(lambda: dict(tirs=0, buts=0, cadres=0)))
    for e in shots:
        if not e.get('joueur') or not e.get('situation') or e['situation'] == SHOOTOUT:
            continue
        c = out[(e['equipe'], e['joueur'])][e['situation']]
        c['tirs'] += 1
        c['buts'] += e['issue'] == 'but'
        c['cadres'] += e['issue'] in ('but', 'arret')
    return {k: dict(v) for k, v in out.items()}


def shots_by_player_zone(shots, pool):
    """Tirs LOCALISÉS de chaque joueuse par zone de tir : {(équipe, bonnet): {zone: {tirs, buts}}} (P2-38).
    Tir sans coordonnées ou sans tireuse = non classé (jamais placé dans une zone par défaut). Penalties exclus (P1-128)."""
    out = defaultdict(lambda: defaultdict(lambda: dict(tirs=0, buts=0)))
    for e in shots:
        if not e.get('joueur') or e['x'] is None or e['y'] is None or e['situation'] in (SHOOTOUT, 'penalty'):
            continue
        c = out[(e['equipe'], e['joueur'])][pool.shot_zone(e['x'], e['y'], 'gauche')]
        c['tirs'] += 1
        c['buts'] += e['issue'] == 'but'
    return {k: dict(v) for k, v in out.items()}


def fouls_by_player_period(events):
    """Fautes personnelles (exclusions + penalties concédés) de chaque joueuse codée, par période (P2-40) :
    {(équipe, bonnet): {'periodes': {periode: n}, 'total': n, 'definitive': (periode, chrono) de la 3e faute ou None}}.
    Faute sans fautive codée = non attribuée (jamais placée sur une joueuse)."""
    out = {}
    fouls = Counter()
    brut = {}
    for e in sorted((e for e in events if e['type'] in ('exclusion', 'penalty_concede') and e.get('joueur')),
                    key=lambda e: e['t']):
        rec = out.setdefault((e['equipe'], e['joueur']), dict(periodes={}, total=0, definitive=None))
        # P2-194 : exclusion définitive = 3e faute OU brutalité / exclusion avec remplacement (même règle que le temps
        # de jeu, P1-239) ; avant, une brutalité laissait « – » dans la colonne de l'exclusion définitive.
        # P1-1050 : la 2e ligne d'une brutalité (exclusion + penalty) n'est pas une 2e faute personnelle.
        if brutality_second_row(e, brut):
            continue
        rec['periodes'][e['periode']] = rec['periodes'].get(e['periode'], 0) + 1
        rec['total'] += 1
        if definitive_foul(e, fouls) and rec['definitive'] is None:
            rec['definitive'] = (e['periode'], e['chrono'])
    return out
