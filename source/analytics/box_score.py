"""Feuille de match en totaux (une ligne par joueuse : buts, tirs, exclusions…), ex. feuille officielle
ou tableur d'un autre outil, sans chronologie.

Pur Python. Les totaux sont affichés tels qu'importés, jamais transformés en événements datés (aucun
instant n'est inventé). Comparés au codage événementiel quand il existe : les écarts sont signalés
« à vérifier », rien n'est corrigé automatiquement.
"""
import csv
from collections import Counter
import io
import math
import re
from html import escape as E

from analytics.app_bridge import person_key, sniff_delimiter
from analytics.csv_safe import is_missing_cell, unsafe_cell
from analytics.events import cap_ref
from analytics.rounding import half_up

# Colonnes reconnues (clé normalisée -> statistique). Valeurs : entiers ≥ 0.
STATS = ['buts', 'tirs', 'tirs_cadres', 'buts_sup', 'tirs_sup', 'buts_pen', 'tirs_pen', 'buts_ca', 'tirs_ca', 'passes_dec', 'exclusions', 'excl_provoquees', 'penalties_concedes', 'penalties_obtenus',
         'fautes_ord', 'fautes_perso', 'arrets', 'buts_encaisses', 'interceptions', 'contres', 'pertes', 'sprints', 'duels', 'duels_gagnes', 'relances', 'relances_reussies', 'passes_tot', 'passes_reussies', 'passes_recues', 'minutes']
LABELS = {'buts': 'Buts', 'tirs': 'Tirs', 'tirs_cadres': 'Tirs cadrés', 'buts_encaisses': 'Buts encaissés', 'buts_sup': 'Buts sup.', 'tirs_sup': 'Tirs sup.', 'buts_pen': 'Buts pen.',
          'tirs_pen': 'Tirs pen.', 'buts_ca': 'Buts c-a.', 'tirs_ca': 'Tirs c-a.', 'passes_dec': 'Passes déc.', 'exclusions': 'Excl. com.',
          'excl_provoquees': 'Excl. prov.', 'penalties_concedes': 'Pen. concédés', 'penalties_obtenus': 'Pen. obtenus', 'fautes_ord': 'Fautes ord.', 'fautes_perso': 'Fautes perso.',
          'arrets': 'Arrêts', 'interceptions': 'Interc.', 'contres': 'Contres', 'pertes': 'Pertes',
          'sprints': 'Sprints', 'duels': 'Duels', 'duels_gagnes': 'Duels gagnés', 'relances': 'Relances',
          'relances_reussies': 'Relances réussies', 'passes_tot': 'Passes', 'passes_reussies': 'Passes réussies',
          'passes_recues': 'Passes reçues', 'minutes': 'Min', 'plus_moins': '+/-',
          **{f'fautes_perso_p{p}': f'F. perso. P{p}' if p <= 4 else f'F. perso. prol. {p - 4}' for p in range(1, 7)}}
# P2-504 : +/- par joueuse (export de l'appli « plus_moins », « +/- », « Plus/Minus »). Entier SIGNÉ, propre à la
# joueuse : jamais additionné en total d'équipe, jamais comparé d'équipe à équipe ni au codage (hors `STATS`).
SIGNED = ['plus_moins']
# P2-515 : fautes personnelles PAR PÉRIODE de la joueuse (export de l'appli « fautes_perso_p1 »… P5/P6 = prolongations) :
# propres à la joueuse (hors STATS : pas de total d'équipe, ni comparatif, ni comparaison au codage).
FOUL_PERIODS = [f'fautes_perso_p{p}' for p in range(1, 7)]
ROW_STATS = STATS + FOUL_PERIODS + SIGNED
FULL_LABELS = {'buts_sup': 'Buts en supériorité', 'tirs_sup': 'Tirs en supériorité', 'buts_pen': 'Buts sur penalty',
               'tirs_pen': 'Penalties tirés', 'buts_ca': 'Buts en contre-attaque', 'tirs_ca': 'Tirs en contre-attaque',
               'passes_dec': 'Passes décisives', 'exclusions': 'Exclusions commises',
               'excl_provoquees': 'Exclusions provoquées', 'penalties_concedes': 'Penalties concédés',
               'penalties_obtenus': 'Penalties obtenus', 'fautes_ord': 'Fautes ordinaires', 'fautes_perso': 'Fautes personnelles', 'arrets': 'Arrêts gardienne', 'buts_encaisses': 'Buts encaissés (gardienne)',
               'interceptions': 'Interceptions',
               'pertes': 'Pertes de balle', 'sprints': 'Sprints gagnés'}
_SINGULAR = {'buts': 'but', 'arrêts': 'arrêt', 'tirs': 'tir', 'exclusions': 'exclusion', 'tirs cadrés': 'tir cadré',
             'buts encaissés': 'but encaissé', 'duels': 'duel', 'duels gagnés': 'duel gagné',
             'relances': 'relance', 'relances réussies': 'relance réussie', 'passes': 'passe',
             'passes réussies': 'passe réussie', 'passes reçues': 'passe reçue'}


def _nb(n, label):
    """« 1 but », « 2 buts », « 0 exclusion » (P3-20 : avant « 1 but(s) », « 1 buts ») ; abréviations inchangées."""
    return f"{n} {_SINGULAR[label] if label in _SINGULAR and abs(n) < 2 else label}"


SYNONYMS = {
    'team': 'equipe', 'club': 'equipe', 'pays': 'equipe', 'country': 'equipe',
    'bonnet': 'joueur', 'cap': 'joueur', 'numero': 'joueur', 'no': 'joueur', 'num': 'joueur', 'n': 'joueur', 'player': 'joueur',
    'joueuse': 'joueur', 'name': 'nom', 'nom_joueur': 'nom', 'nom_joueuse': 'nom',
    'goals': 'buts', 'but': 'buts', 'g': 'buts', 'shots': 'tirs', 'tir': 'tirs', 'attempts': 'tirs', 'sh': 'tirs',
    'assists': 'passes_dec', 'passes_decisives': 'passes_dec', 'as': 'passes_dec',
    'exclusion': 'exclusions', 'excl': 'exclusions', 'ef': 'exclusions', 'exclusions_commises': 'exclusions',
    'exclusion_fouls': 'exclusions',
    'exclusions_provoquees': 'excl_provoquees', 'exclusions_obtenues': 'excl_provoquees', 'ed': 'excl_provoquees',
    'drawn_exclusions': 'excl_provoquees',
    'penalty_concede': 'penalties_concedes', 'pf': 'penalties_concedes', 'penalty_fouls': 'penalties_concedes',
    'penalty_obtenu': 'penalties_obtenus', 'pd': 'penalties_obtenus', 'drawn_penalties': 'penalties_obtenus',
    'saves': 'arrets', 'arret': 'arrets', 'sv': 'arrets', 'steals': 'interceptions', 'interception': 'interceptions',
    'st': 'interceptions', 'blocks': 'contres', 'contre': 'contres', 'bl': 'contres', 'turnovers': 'pertes',
    'perte': 'pertes', 'to': 'pertes', 'sprints_gagnes': 'sprints', 'swim_offs': 'sprints', 'sp': 'sprints',
    'min': 'minutes', 'mins': 'minutes', 'temps_de_jeu': 'minutes',
    # P2-114 : en-têtes français longs de feuilles de club (avant : colonnes listées « non lues », pertes perdues).
    # « Exclusions subies » (subie = commise ou provoquée ?) et « ballons récupérés » (interceptions ?) restent non lus.
    'pertes_de_balle': 'pertes', 'perte_de_balle': 'pertes', 'balles_perdues': 'pertes', 'ballons_perdus': 'pertes',
    'penalties_provoques': 'penalties_obtenus', 'penaltys_provoques': 'penalties_obtenus',
    'penalty_provoque': 'penalties_obtenus', 'penaltys_obtenus': 'penalties_obtenus',
    'penaltys_concedes': 'penalties_concedes', 'buts_marques': 'buts', 'tirs_tentes': 'tirs',
    'arrets_gardienne': 'arrets', 'arrets_gardien': 'arrets', 'temps_joue': 'minutes', 'minutes_jouees': 'minutes',
    # P2-116 : en-têtes anglais longs (feuilles US / club). « Kickouts », « Ejections » seuls (commises ou provoquées
    # selon les outils), « Blocked shots » (contres faits ou tirs contrés ?) et « Offensive fouls » restent non lus.
    'penalties_drawn': 'penalties_obtenus', 'penalty_drawn': 'penalties_obtenus', 'penalties_earned': 'penalties_obtenus',
    'earned_penalties': 'penalties_obtenus', 'penalties_won': 'penalties_obtenus',
    'exclusions_drawn': 'excl_provoquees', 'exclusions_earned': 'excl_provoquees', 'earned_exclusions': 'excl_provoquees',
    'kickouts_drawn': 'excl_provoquees', 'kick_outs_drawn': 'excl_provoquees', 'ejections_drawn': 'excl_provoquees',
    'ejections_earned': 'excl_provoquees', 'exclusions_won': 'excl_provoquees',
    'sprints_won': 'sprints', 'sprint_won': 'sprints', 'swim_offs_won': 'sprints', 'swimoffs_won': 'sprints',
    'lost_balls': 'pertes', 'ball_losses': 'pertes', 'balls_lost': 'pertes', 'ball_lost': 'pertes',
    'time_played': 'minutes', 'minutes_played': 'minutes', 'playing_time': 'minutes',
    'saves_made': 'arrets', 'field_blocks': 'contres', 'shot_blocks': 'contres',
    # P2-466 : en-têtes de NOM longs (feuille refusée en bloc avant : aucune colonne joueuse reconnue)
    'nom_de_la_joueuse': 'nom', 'nom_du_joueur': 'nom', 'nom_de_joueuse': 'nom', 'nom_de_joueur': 'nom',
    'nom_et_prenom': 'nom', 'nom_prenom': 'nom', 'prenom_nom': 'nom', 'prenom_et_nom': 'nom', 'nom_complet': 'nom',
    'player_name': 'nom', 'name_of_player': 'nom', 'full_name': 'nom', 'athlete': 'nom', 'athlete_name': 'nom',
    'spielername': 'nom', 'spielerinname': 'nom', 'nombre_y_apellidos': 'nom', 'nombre_jugadora': 'nom',
    'nombre_jugador': 'nom', 'nome_e_cognome': 'nom', 'nome_giocatrice': 'nom', 'nome_giocatore': 'nom',
    'ime_i_prezime': 'nom', 'ime_igraca': 'nom', 'ime_igracice': 'nom', 'jatekos_neve': 'nom', 'naam_speler': 'nom',
    'naam_speelster': 'nom',
    # P2-468 : mêmes en-têtes composés que le journal d'actions
    'nom_prenoms': 'nom', 'nombre_apellidos': 'nom', 'apellidos': 'nom', 'player_s_name': 'nom', "player's_name": 'nom',
    'players_name': 'nom', 'joueuse_(nom)': 'nom', 'joueur_(nom)': 'nom', 'player_(name)': 'nom',
    'name_(player)': 'nom', 'nom_(joueuse)': 'nom', 'nom_(joueur)': 'nom', 'first_and_last_name': 'nom',
    'last_name_first_name': 'nom', 'nome_atleta': 'nom', 'nombre_completo': 'nom', 'nome_completo': 'nom',
}
# P2-329 : en-têtes de feuilles de TOTAUX des pays majeurs du water-polo (allemand, hongrois, croate/serbe latin et
# cyrillique translittéré, néerlandais, espagnol, italien, russe, grec), comme P2-327/328 pour les journaux
# d'événements : avant, ces feuilles étaient refusées en bloc (aucune colonne « buts » reconnue). Uniquement des
# équivalences sans ambiguïté, ajoutées par setdefault (aucune entrée existante remplacée). Restent non lus : « Tor »
# seul (but ou cage ?), « Passes » / « Передачи » / « Pase » (toutes passes ou décisives ?), « penalty » dans ces
# langues (tiré, obtenu ou concédé ?), « Zeit » / « Idő » / « Vrijeme » / « Время » (temps de jeu ou instant ?).
_P2_329_SYNONYMS = {
    # allemand
    'mannschaft': 'equipe', 'spieler': 'joueur', 'spielerin': 'joueur', 'nr': 'joueur', 'nummer': 'joueur',
    'tore': 'buts', 'wurfe': 'tirs', 'torwurfe': 'tirs', 'schusse': 'tirs', 'hinausstellungen': 'exclusions',
    'paraden': 'arrets', 'ballverluste': 'pertes', 'spielzeit': 'minutes', 'vorlagen': 'passes_dec',
    # hongrois
    'csapat': 'equipe', 'jatekos': 'joueur', 'sapkaszam': 'joueur', 'nev': 'nom', 'golok': 'buts',
    'lovesek': 'tirs', 'kiallitasok': 'exclusions', 'vedesek': 'arrets', 'labdavesztesek': 'pertes',
    'jatekido': 'minutes', 'golpasszok': 'passes_dec',
    # croate / serbe (latin, et cyrillique translittéré par analytics/translit.py)
    'ekipa': 'equipe', 'momcad': 'equipe', 'igrac': 'joueur', 'igracica': 'joueur', 'broj': 'joueur', 'ime': 'nom',
    'golovi': 'buts', 'pogoci': 'buts', 'sutevi': 'tirs', 'udarci': 'tirs', 'iskljucenja': 'exclusions',
    'obrane': 'arrets', 'odbrane': 'arrets', 'izgubljene_lopte': 'pertes', 'asistencije': 'passes_dec',
    'minute': 'minutes', 'minuta': 'minutes',
    # néerlandais
    'ploeg': 'equipe', 'speler': 'joueur', 'speelster': 'joueur', 'naam': 'nom', 'doelpunten': 'buts',
    'schoten': 'tirs', 'uitsluitingen': 'exclusions', 'reddingen': 'arrets', 'balverlies': 'pertes',
    'speeltijd': 'minutes',
    # espagnol
    'equipo': 'equipe', 'jugador': 'joueur', 'jugadora': 'joueur', 'gorro': 'joueur', 'dorsal': 'joueur',
    'nombre': 'nom', 'goles': 'buts', 'tiros': 'tirs', 'lanzamientos': 'tirs', 'expulsiones': 'exclusions',
    'paradas': 'arrets', 'asistencias': 'passes_dec', 'perdidas': 'pertes', 'minutos': 'minutes',
    # italien
    'squadra': 'equipe', 'giocatore': 'joueur', 'giocatrice': 'joueur', 'calottina': 'joueur', 'calotta': 'joueur',
    'nome': 'nom', 'reti': 'buts', 'tiri': 'tirs', 'espulsioni': 'exclusions', 'parate': 'arrets',
    'palle_perse': 'pertes', 'minuti': 'minutes',
    # russe (translittéré)
    'komanda': 'equipe', 'igrok': 'joueur', 'nomer': 'joueur', 'imja': 'nom', 'fio': 'nom', 'goly': 'buts',
    'broski': 'tirs', 'udalenija': 'exclusions', 'sejvy': 'arrets', 'poteri': 'pertes',
    'golevye_peredaci': 'passes_dec', 'perehvaty': 'interceptions', 'minuty': 'minutes',
    # grec (translittéré)
    'omada': 'equipe', 'paiktis': 'joueur', 'paiktria': 'joueur', 'arithmos': 'joueur', 'onoma': 'nom',
    'gkol': 'buts', 'sout': 'tirs', 'apovoles': 'exclusions', 'apokrouseis': 'arrets', 'asist': 'passes_dec',
    'chamenes_mpales': 'pertes', 'lepta': 'minutes',
}
for _k, _v in _P2_329_SYNONYMS.items():
    SYNONYMS.setdefault(_k, _v)
# P2-493 : colonnes de l'export « statistiques_joueuses.csv » de l'appli elle-même (réimporté comme feuille de totaux) :
# avant, arrêts de la gardienne et buts / tirs par situation listés « non lus » et perdus. Même sens exact qu'à l'export
# (situation codée sur le tir) ; jeu placé, infériorité, centre, coup franc, tirs cadrés, passes… restent non lus (aucune
# colonne de la feuille de totaux ne les porte).
for _k, _v in {'gardienne_arrets': 'arrets', 'gardien_arrets': 'arrets',
               'buts_superiorite': 'buts_sup', 'tirs_superiorite': 'tirs_sup',
               'buts_penalty': 'buts_pen', 'tirs_penalty': 'tirs_pen',
               'buts_contre_attaque': 'buts_ca', 'tirs_contre_attaque': 'tirs_ca'}.items():
    SYNONYMS.setdefault(_k, _v)
# P2-494 : tirs cadrés (buts ≤ cadrés ≤ tirs) et buts encaissés de la gardienne : avant, colonnes « non lues » (export de
# l'appli, feuilles officielles « SOG », « Goals against »). « GA » seul n'est PAS lu (ambigu avec « G/A » buts/tirs).
for _k, _v in {'tirs_cadres': 'tirs_cadres', 'cadres': 'tirs_cadres', 'tir_cadre': 'tirs_cadres',
               'tirs_cadre': 'tirs_cadres', 'shots_on_target': 'tirs_cadres', 'shots_on_goal': 'tirs_cadres',
               'on_target': 'tirs_cadres', 'sog': 'tirs_cadres',
               'buts_encaisses': 'buts_encaisses', 'encaisses': 'buts_encaisses', 'but_encaisse': 'buts_encaisses',
               'gardienne_buts_encaisses': 'buts_encaisses', 'gardien_buts_encaisses': 'buts_encaisses',
               'goals_against': 'buts_encaisses', 'goals_conceded': 'buts_encaisses'}.items():
    SYNONYMS.setdefault(_k, _v)
# P2-498 : fautes ordinaires (export de l'appli « fautes_ordinaires », feuilles « Ordinary fouls ») : avant, colonne
# « non lue ». « Fautes » / « Fouls » seuls NE SONT PAS lus (fautes ordinaires ou personnelles = exclusions + penalties ?),
# ni « fautes personnelles » (total dérivé des exclusions et penalties, déjà lus à part).
for _k, _v in {'fautes_ordinaires': 'fautes_ord', 'faute_ordinaire': 'fautes_ord', 'fautes_simples': 'fautes_ord',
               'faute_simple': 'fautes_ord', 'ordinary_fouls': 'fautes_ord', 'ordinary_foul': 'fautes_ord'}.items():
    SYNONYMS.setdefault(_k, _v)
# P2-514 : fautes personnelles (export de l'appli « fautes_personnelles », feuilles « Personal fouls ») : avant, colonne
# « non lue ». Total par joueuse lu tel quel (aucune ligne refusée : une brutalité peut compter double selon la feuille,
# règle non confirmée), jamais comparé au codage ; 3 ou plus = « ⛔ » comme dans le tableau du codage.
# Colonnes PAR PÉRIODE (« fautes_perso_p1 »…) : P2-515. « Fautes » / « Fouls » / « PF » seuls : non lus.
for _p in range(1, 7):  # P2-515 : export de l'appli, « Fautes personnelles P1 »
    for _k in (f'fautes_perso_p{_p}', f'fautes_personnelles_p{_p}', f'personal_fouls_p{_p}', f'personal_fouls_q{_p}'):
        SYNONYMS.setdefault(_k, f'fautes_perso_p{_p}')
for _k, _v in {'fautes_personnelles': 'fautes_perso', 'faute_personnelle': 'fautes_perso', 'fautes_perso': 'fautes_perso',
               'personal_fouls': 'fautes_perso', 'personal_foul': 'fautes_perso'}.items():
    SYNONYMS.setdefault(_k, _v)
# P2-500 : duels (export de l'appli « duels » / « duels_gagnes », feuilles « Duels won ») : avant, colonnes « non lues ».
for _k, _v in {'duel': 'duels', 'duels_disputes': 'duels', 'duels_gagne': 'duels_gagnes', 'duel_gagne': 'duels_gagnes',
               'duels_won': 'duels_gagnes', 'duel_won': 'duels_gagnes'}.items():
    SYNONYMS.setdefault(_k, _v)
# P2-502 : relances de la gardienne (export de l'appli « relances » / « relances_reussies »).
for _k, _v in {'relance': 'relances', 'relances_reussie': 'relances_reussies', 'relance_reussie': 'relances_reussies',
               'relances_ok': 'relances_reussies'}.items():
    SYNONYMS.setdefault(_k, _v)
# P2-503 : passes (export de l'appli « passes » / « passes_reussies » / « passes_recues »). « Passes » seul reste ambigu
# (toutes passes ou décisives ?) : lu comme TOUTES les passes uniquement quand la même feuille a aussi une colonne
# « passes réussies » ou « passes décisives » distincte (voir `_box_header`) ; sinon toujours « non lu ».
_PASSES_AMBIGUOUS = 'passes'
for _k, _v in {'passes_totales': 'passes_tot', 'total_passes': 'passes_tot', 'passes_tentees': 'passes_tot',
               'passes_reussie': 'passes_reussies', 'passes_ok': 'passes_reussies', 'passes_completees': 'passes_reussies',
               'completed_passes': 'passes_reussies', 'passes_completed': 'passes_reussies',
               'passes_recue': 'passes_recues', 'passes_received': 'passes_recues', 'received_passes': 'passes_recues'}.items():
    SYNONYMS.setdefault(_k, _v)


# P1-896 : en-têtes français de club, avant « colonnes non lues » (statistique perdue). « Zone plus » = supériorité numérique
# (FFN : « un bon travail en zone plus (4/8) »). Restent non lus : « contre-fautes » et « balles coulées » (une PARTIE des
# pertes), « ballons récupérés », « BP », « tirs ratés », « engagements » seul (gagnés ou disputés ?).
for _what in ('buts', 'tirs'):
    for _k in ('zone_plus', 'zone_+', 'en_zone_plus', 'en_zone_+', 'homme_en_plus', 'en_homme_en_plus', 'sup_num',
               'superiorite_numerique', 'en_superiorite', 'en_superiorite_numerique'):
        SYNONYMS.setdefault(f'{_what}_{_k}', f'{_what}_sup')
    for _k in ('5m', '5_m', 'a_5m', 'a_5_m', 'sur_penalty', 'penaltys', 'penalties'):
        SYNONYMS.setdefault(f'{_what}_{_k}', f'{_what}_pen')
    for _k in ('en_contre_attaque', 'en_ca', 'contre_attaques'):
        SYNONYMS.setdefault(f'{_what}_{_k}', f'{_what}_ca')
for _k, _v in {'penalties_marques': 'buts_pen', 'penaltys_marques': 'buts_pen', 'penalty_marques': 'buts_pen',
               'penalties_tires': 'tirs_pen', 'penaltys_tires': 'tirs_pen', 'penalty_tires': 'tirs_pen',
               'pdb': 'pertes', 'int': 'interceptions', 'passes_d': 'passes_dec', 'passe_d': 'passes_dec',
               'p_dec': 'passes_dec', 'passes_de': 'passes_dec', 'passe_decisive': 'passes_dec',
               'expulsions': 'exclusions', 'expulsion': 'exclusions', 'expulsions_temporaires': 'exclusions',
               'excl_prov': 'excl_provoquees', 'exclusions_prov': 'excl_provoquees', 'excl_provoquees': 'excl_provoquees',
               'exclusion_provoquee': 'excl_provoquees', 'expulsions_provoquees': 'excl_provoquees',
               'penalty_provoques': 'penalties_obtenus', 'parades': 'arrets', 'parade': 'arrets',
               'engagements_gagnes': 'sprints', 'engagement_gagne': 'sprints'}.items():
    SYNONYMS.setdefault(_k, _v)
for _k in ('zone_+', 'zone_plus', 'superiorite', 'homme_en_plus'):  # colonne combinée ANNONCÉE comme « buts/tirs » seulement
    for _s in ('_(buts/tirs)', '_buts/tirs', '_(b/t)', '_b/t'):
        SYNONYMS.setdefault(_k + _s, '_sit_sup')
for _k in ('exclusions', 'exclusion', 'excl', 'expulsions'):  # durée écrite dans l'en-tête : 20 s, 18 s depuis juillet 2025
    for _s in ('20s', '20_s', '18s', '18_s', '20"', '18"', "20''", "18''", '20', '18'):
        SYNONYMS.setdefault(f'{_k}_{_s}', 'exclusions')


# P1-902 : autres en-têtes français de club non lus (sonde de 80 en-têtes). « Fautes », « Engagements », « Exclusions subies »,
# « Penalties » seuls, « BP », « BE », tirs ratés / arrêtés / contrés restent non lus (sens incertain ou partie d'un total).
for _v, _words in {
        'joueur': ('maillot', 'num_bonnet', 'bonnets', 'buteuse', 'buteur', 'buteuses', 'buteurs', 'marqueuse', 'marqueur'), 'equipe': ('camp', 'nom_equipe', "nom_de_l'equipe"),
        'passes_dec': ('pde',), 'arrets': ('arrets_gb', 'arrets_gk', 'arrets_de_la_gardienne', 'arrets_du_gardien'),
        'interceptions': ('interc', 'inter', 'ballons_interceptes', 'ballons_voles', 'balles_volees', 'balles_interceptees'),
        'pertes': ('pertes_de_balles', 'pertes_balle', 'pertes_balles', 'pertes_de_ballon', 'pertes_de_ballons'),
        'contres': ('contres_defensifs', 'blocs', 'tirs_bloques_en_defense'),
        'excl_provoquees': ('exclusion_prov', 'exclusion_obtenue', 'excl_obtenues'),
        'penalties_concedes': ('penalty_concedes', 'penalties_commis', 'penalty_commis', 'penaltys_commis'),
        'buts_sup': ('buts_en_sup', 'buts_6c5', 'buts_h+', 'buts_6_contre_5'),
        'tirs_sup': ('tirs_en_sup', 'tirs_6c5', 'tirs_h+', 'tirs_6_contre_5'),
        'buts_pen': ('buts_sur_pen', 'buts_de_penalty'), 'tirs_pen': ('tirs_sur_pen', 'tirs_de_penalty'),
        'buts_encaisses': ('buts_encaisse', 'buts_pris', 'buts_concedes'),
        'minutes': ('tps_de_jeu', 'temps_jeu', 'tps_jeu', 'temps_de_jeu_min')}.items():
    for _k in _words:
        SYNONYMS.setdefault(_k, _v)
# P1-898 : feuilles de totaux ESPAGNOLES et ITALIENNES. « Gol » (invariable en italien : « Gol ; Tiri ; Parate ») n'était pas
# lu : tous les buts de la feuille manquaient. Restent non lus : « Recuperi » / « Recuperaciones » (interception ou ballon
# libre ?), « Expulsiones recibidas » / « Espulsioni subite » (commises ou obtenues ?), « Rigori » / « Penaltis » seuls,
# « Falli » / « Faltas » seuls, « Controfalli » (une partie des pertes), « Sprint » seul en italien.
_P1_898_UP = ('superioridad', 'en_superioridad', 'superioridad_numerica', 'en_superioridad_numerica', 'hombre_de_mas',
              'con_hombre_de_mas', 'superiorita', 'in_superiorita', 'superiorita_numerica', 'in_superiorita_numerica',
              'uomo_in_piu', 'con_uomo_in_piu')
for _what, _words in (('buts', ('goles', 'gol', 'reti')), ('tirs', ('tiros', 'lanzamientos', 'tiri'))):
    for _w in _words:
        for _k in _P1_898_UP:
            SYNONYMS.setdefault(f'{_w}_{_k}', f'{_what}_sup')
        for _k in ('penalti', 'penaltis', 'de_penalti', 'de_penaltis', 'rigore', 'su_rigore', 'di_rigore', 'rigori'):
            SYNONYMS.setdefault(f'{_w}_{_k}', f'{_what}_pen')
        for _k in ('contraataque', 'de_contraataque', 'en_contraataque', 'al_contraataque', 'controfuga', 'in_controfuga',
                   'contropiede', 'in_contropiede'):
            SYNONYMS.setdefault(f'{_w}_{_k}', f'{_what}_ca')
for _v, _words in {
        'buts': ('gol', 'gols', 'gol_segnati', 'gol_fatti', 'reti_segnate', 'goles_marcados', 'goles_anotados'),
        'tirs': ('lanzamiento', 'tiros_totales', 'tiri_totali'),
        'buts_pen': ('penaltis_marcados', 'penaltis_anotados', 'rigori_segnati', 'rigori_realizzati'),
        'tirs_pen': ('penaltis_lanzados', 'penaltis_tirados', 'rigori_tirati', 'rigori_calciati'),
        'passes_dec': ('assist', 'asist', 'asistencia', 'assistenze', 'assistenza'),
        'pertes': ('perdidas_de_balon', 'perdida_de_balon', 'balones_perdidos', 'palla_persa', 'perse', 'perdite',
                   'perdite_di_palla'),
        'interceptions': ('robos', 'robos_de_balon', 'balones_robados', 'intercepciones', 'palle_rubate', 'rubate',
                          'intercetti', 'intercettamenti'),
        'contres': ('bloqueos', 'tapones', 'stoppate', 'stoppata'),
        'exclusions': ('expulsiones_cometidas', 'expulsiones_en_contra', 'espulsioni_commesse', 'espulsioni_causate'),
        'excl_provoquees': ('expulsiones_provocadas', 'expulsiones_forzadas', 'expulsiones_a_favor', 'exp_provocadas',
                            'espulsioni_guadagnate', 'espulsioni_procurate', 'espulsioni_a_favore'),
        'penalties_concedes': ('penaltis_cometidos', 'penaltis_en_contra', 'rigori_causati', 'rigori_commessi'),
        'penalties_obtenus': ('penaltis_provocados', 'penaltis_forzados', 'rigori_procurati', 'rigori_guadagnati'),
        'tirs_cadres': ('tiros_a_puerta', 'lanzamientos_a_puerta', 'tiri_in_porta'),
        'buts_encaisses': ('goles_encajados', 'goles_recibidos', 'goles_en_contra', 'gol_subiti', 'reti_subite'),
        'sprints': ('sprints_ganados', 'sprint_ganados', 'sprint_vinti'),
        'fautes_ord': ('faltas_ordinarias', 'faltas_simples', 'falli_semplici', 'falli_ordinari'),
        'fautes_perso': ('faltas_personales', 'falli_personali'),
        'minutes': ('minutos_jugados', 'minuti_giocati', 'tiempo_jugado', 'tempo_giocato')}.items():
    for _k in _words:
        SYNONYMS.setdefault(_k, _v)
for _k in _P1_898_UP:  # colonne combinée ANNONCÉE comme « gol / tiri » seulement
    for _s in ('(gol/tiri)', 'gol/tiri', '(goles/tiros)', 'goles/tiros', '(g/t)', 'g/t', '(goles/lanzamientos)'):
        SYNONYMS.setdefault(f'{_k}_{_s}', '_sit_sup')


# P1-915 : abréviations écrites par l'application elle-même (« Excl. com. », « Pen. concédés », « Buts c-a. », recopiées d'un rapport)
# et ordre inversé (« 6c5 tirs », « Penalty buts ») : avant, colonnes non lues.
for _k, _v in {'excl_com': 'exclusions', 'excl_commises': 'exclusions', 'pen_concedes': 'penalties_concedes', 'pen_obtenus': 'penalties_obtenus',
               'pen_provoques': 'penalties_obtenus', 'pen_marques': 'buts_pen', 'pen_tires': 'tirs_pen', 'buts_c_a': 'buts_ca',
               'tirs_c_a': 'tirs_ca'}.items():
    SYNONYMS.setdefault(_k, _v)
for _k, _v in list(SYNONYMS.items()):
    _what, _, _rest = _k.partition('_')
    if _what in ('buts', 'tirs') and _rest and _v == f'{_what}_{_v[5:]}' and _v[5:] in ('sup', 'pen', 'ca'):
        SYNONYMS.setdefault(f'{_rest}_{_what}', _v)
for _k in ('+/', '+_/', 'plus/minus', 'plus_minus', 'plus/moins', 'plusminus', 'plus_/_minus', 'plus_/_moins'):
    SYNONYMS.setdefault(_k, 'plus_moins')
_SIGNED_CELL = re.compile(r'^([+\-−–]?)\s*(\d{1,3})$')


def _signed_value(cell):
    """« +3 », « -2 », « −1 » (signe moins typographique), « 0 » -> entier ; sinon ValueError."""
    m = _SIGNED_CELL.match(cell.strip())
    if not m:
        raise ValueError(cell)
    return -int(m.group(2)) if m.group(1) in ('-', '−', '–') else int(m.group(2))


def _shot_order_error(row):
    """P2-494 : buts ≤ tirs cadrés ≤ tirs (colonnes fournies seulement) ; message d'erreur ou None.
    P2-500 : aussi duels gagnés ≤ duels."""
    if 'duels_gagnes' in row and 'duels' in row and row['duels_gagnes'] > row['duels']:
        return f"{row['duels_gagnes']} duels gagnés pour {row['duels']} duels (duels gagnés ≤ duels)"
    if 'relances_reussies' in row and 'relances' in row and row['relances_reussies'] > row['relances']:
        return (f"{row['relances_reussies']} relances réussies pour {row['relances']} relances "
                "(relances réussies ≤ relances)")
    if 'passes_reussies' in row and 'passes_tot' in row and row['passes_reussies'] > row['passes_tot']:
        return (f"{row['passes_reussies']} passes réussies pour {row['passes_tot']} passes "
                "(passes réussies ≤ passes)")
    for k in ('sup', 'pen', 'ca'):
        # P1-1417 : buts ≤ tirs DANS chaque situation (supériorité, penalty, contre-attaque) ; avant, « Buts sup. 2 / Tirs sup. 1 »
        # accepté sans un mot (le contrôle « situation ≤ total » ne compare pas buts et tirs d'une même situation).
        g, t = row.get(f'buts_{k}'), row.get(f'tirs_{k}')
        if g is not None and t is not None and g > t:
            return f"{g} buts pour {t} tirs en {_SITUATION_NAMES[k]} (buts ≤ tirs)"
    on = row.get('tirs_cadres')
    if on is None:
        return None
    if 'buts' in row and row['buts'] > on:
        return f"{row['buts']} buts pour {on} tirs cadrés (buts ≤ tirs cadrés)"
    if 'tirs' in row and on > row['tirs']:
        return f"{on} tirs cadrés pour {row['tirs']} tirs (tirs cadrés ≤ tirs)"
    return None


TOTAL_LABELS = {'total', 'totaux', 'equipe', 'team', 'totals', 'team_total',
                # P2-329 : ligne de totaux des feuilles multilingues (sinon lue comme une joueuse « Gesamt »)
                'gesamt', 'summe', 'osszesen', 'ukupno', 'totaal', 'totale', 'itogo', 'vsego', 'synolo'}
# P0-914 : lignes de RÉSUMÉ sans numéro de bonnet. Avant, « Total Granville », « TOTAL : », « Sous-total », « Granville » en bas de
# feuille devenaient une JOUEUSE de plus : buts et tirs de l'équipe comptés DEUX fois ; « % ; 50 » donnait une joueuse à 50 buts.
_RATE_ROW = re.compile(r'(?:%|pourcentages?|moyennes?|moy|average|avg|mean|efficacites?|taux|ratio|reussite|media|mediane|durchschnitt)(?:[_ %:].*)?')
_SECTION_ROW = re.compile(r'(?:titulaires?|remplac(?:ante?|eur|euse)s?|starters?|starting|substitutes?|subs|bench|banc|joueu(?:se|r)s?|gardien(?:ne)?s?|staff|'
                          r'entraineu(?:r|se)s?|coach(?:es)?|observations?|remarques?|notes?|commentaires?|arbitres?|referees?|signatures?|'
                          r'legende|date|lieu|mvp|capitaine|delegue|delegation|officiels?|score|resultat)(?:[_:(].*)?')


_STAFF_ROW = re.compile(r'(?:head_|assistant_)?(?:coach|coatch|entraineu[rs]e?|entraineurs|selectionneur|selectionneuse|staff|delegue|deleguee|dirigeant|dirigeante|adjoint|adjointe|'
                        r'medecin|kine|kinesitherapeute|soigneur|manager|allenatore|entrenador|entrenadora|trainer|trainerin)(?:_|:|$)')


def _summary_row(raw, aliases):
    """'total' (totaux de l'équipe : contrôle seulement), 'taux' (moyenne, %), 'titre' (« Remplaçantes », « Arbitres : … », sans aucune
    statistique) ou None. Jamais une ligne qui porte un numéro de bonnet, ni un nom inconnu."""
    from analytics.app_bridge import _TOTAL_ROW
    cells = [raw.get(k, '').strip() for k in ('joueur', 'nom', 'equipe')]
    if cells[0].lstrip('#').strip()[:1].isdecimal():
        return None
    for i, cell in enumerate(cells):
        key = _norm(cell).strip(':_ ')
        if not key:
            continue
        if key.startswith(('sous_total', 'subtotal', 'sub_total', 's/total')):
            return 'taux'  # une partie de l'équipe : jamais comparée au total
        if key in TOTAL_LABELS or _TOTAL_ROW.match(cell.replace('_', ' ')) or key.startswith('ensemble_') or key == 'ensemble' \
                or i < 2 and len(key) > 1 and _label_team(cell, aliases):
            return 'total'
        if i < 2 and _RATE_ROW.fullmatch(key):
            return 'taux'
    first = cells[0] or cells[1]
    if first and _STAFF_ROW.match(_norm(first)) and not any(str(raw.get(s) or '0').strip('0 -–') for s in (*STATS, GOALS_SHOTS)):
        return 'titre'  # P1-943 : « Coach Paul ; 0 ; 0 » : jamais une joueuse de plus
    if first and not any(v for k, v in raw.items() if k not in ('joueur', 'nom', 'equipe')) and len({c for c in cells[:2] if c}) == 1 \
            and (':' in first or _SECTION_ROW.fullmatch(_norm(first))):
        return 'titre'
    return None


MAX_ROWS = 80
# Cases sans valeur des feuilles officielles (tiret, « n'a pas joué ») : non renseignées, jamais lues comme 0.
EMPTY_CELLS = {'', '-', '_', 'dnp', 'n/a', 'na'}
# P1-460 : autres façons d'écrire « non relevé » dans une case de statistique (« ? », « / », « * », « none »,
# « n.c. » = non communiqué, « DNS », « abs. »…) : avant, la LIGNE ENTIÈRE de la joueuse était rejetée (« doit être un
# entier ≥ 0 ») et ses buts disparaissaient des totaux. Case non renseignée, jamais lue comme 0. « x » (coche ?) et
# « aucun » (zéro ?) restent refusés : ambigus.
_PLACEHOLDER_CELL = re.compile(r'[-–—_./\\|*?…\s]*')
NOT_NOTED_WORDS = {'none', 'nil', 'null', 'unknown', 'inconnu', 'inconnue', 'non_renseigne', 'non_renseignee',
                   'nc', 'n_c', 'nr', 'n_r', 'non_communique', 'dns', 'abs', 'absent', 'absente', 'n_a'}


_MARK_SYMBOLS = re.compile(r'[✓✔✗✘×☑☒✅❌](?:\s*[✓✔✗✘×☑☒✅❌]){0,39}')


def _empty_cell(value):
    """Case sans valeur écrite (tiret, « DNP », « ? », « n.c. »…) : non renseignée, jamais 0."""
    # P1-821 : « NaN », « <NA> », « #N/D »… ; « nan » minuscule dans une statistique reste refusé et signalé (P1-286).
    text = str(value or '').strip()
    if _MARK_SYMBOLS.fullmatch(text):
        return False  # P1-982 : « ✓✓ » effacé par la translittération : lu comme case vide, les buts perdus sans un mot
    return bool(_PLACEHOLDER_CELL.fullmatch(text)) or (is_missing_cell(text) and text != 'nan') or _norm(text) in EMPTY_CELLS or _norm(text) in NOT_NOTED_WORDS


def _norm(value):
    from .translit import fold_ascii
    text = fold_ascii(re.sub('[’‘ʼ´]', "'", str(value or ''))).strip()  # P2-328 : cyrillique / grec translittérés, plus effacés
    return '_'.join(text.replace('-', ' ').replace('#', ' ').replace('.', ' ').split())


# Colonne combinée « buts/tirs » (« G/Sh », « Goals/Shots », « Buts / Tirs »…), cellules « 2/5 » ou « 2-5 » (P2-68) :
# fréquente sur les feuilles de résultats ; avant, la feuille entière n'était pas reconnue (pas de colonne « buts »).
GOALS_SHOTS = 'buts_tirs'
_GOALS_SHOTS_KEYS = {'g/sh', 'g/s', 'g/a', 'goals/shots', 'goals/attempts', 'goals/shot_attempts', 'buts/tirs',
                     'but/tir', 'b/t', 'buts_tirs', 'goals_shots', 'g_sh', 'goals_attempts'}
# P2-331 : même colonne combinée dans les langues de P2-329 (« Tore/Würfe », « Gól/Lövés », « Golovi/Šutevi »,
# « Goles/Tiros », « Reti/Tiri », « Голы/Броски », « Γκολ/Σουτ »…).
_GOALS_SHOTS_KEYS |= {'tore/wurfe', 'tore/schusse', 'tore/torwurfe', 'gol/loves', 'golok/lovesek', 'gol/sut',
                      'golovi/sutevi', 'golovi/udarci', 'pogoci/sutevi', 'doelpunten/schoten', 'goles/tiros',
                      'goles/lanzamientos', 'gol/tiros', 'reti/tiri', 'gol/tiri', 'goly/broski', 'gkol/sout'}
# P1-909 : « Tirs (buts/total) », « Tirs marqués/tentés », « Tirs (B/T) » : colonne combinée ANNONCÉE.
_SHOTS_AS_FRACTION = re.compile(r'(?:tirs?|shots?)_\(?(?:buts?|b|marques?|reussis?|goals?|g|made)/'
                                r'(?:tirs?|t|total|totaux|tentes?|tentatives?|shots?|sh|attempts?|attempted)\)?')
# Pourcentage écrit après la fraction (« 3/6 (50 %) ») : recalculé par le rapport, jamais lu.
_GOALS_SHOTS_CELL = re.compile(r'^(\d{1,3})\s*(?:[/\-]|of|sur)\s*(\d{1,3})(?:\s*\(\s*\d{1,3}(?:[.,]\d+)?\s*%\s*\)|\s+\d{1,3}(?:[.,]\d+)?\s*%)?$', re.I)


# Feuilles World Aquatics (résultats officiels, légende vérifiée sur waterpolo.sportresult.com) : le bloc « Personal
# Fouls » détaille les exclusions commises par type (CP centre, FP champ, DS débordement, M6 coup franc 6 m, CS contre-
# attaque, DE double exclusion), « P » = faute de penalty, « EX » = exclusion définitive avec remplacement (S/N), PAS le
# total des exclusions. « SP » = sprints « gagnés/disputés » (P2-109, P1-147).
_WA_EXCLUSION_TYPES = ('cp', 'fp', 'ds', 'm6', 'cs', 'de')
_WA_EXCLUSION_PREFIX = '_excl_'
# Colonnes « buts/tirs » par situation de la même feuille : X = supériorité numérique, PS = penalty, CA = contre-attaque
# (P2-111). A / C / D / 6m (tir d'action, de centre, en débordement, coup franc direct à 6 m) restent non lues : aucune
# statistique de l'application ne leur correspond.
_WA_SITUATIONS = {'x': 'sup', 'ps': 'pen', 'ca': 'ca'}
_WA_SITUATION_PREFIX = '_sit_'
_SITUATION_NAMES = {'sup': 'supériorité', 'pen': 'penalty', 'ca': 'contre-attaque'}
_UNREAD_HINTS = {'ex': 'exclusion définitive S/N, pas le total des exclusions', 'rb': 'rebonds',
                 'bp': 'ballons perdus ou ballons pris ? écrire le mot entier',
                 'be': 'buts encaissés ? écrire le mot entier',
                 'exclusions_subies': 'commises ou obtenues ? écrire « exclusions commises » ou « exclusions obtenues »',
                 'pd': 'passes décisives ou penalties obtenus ? écrire le mot entier',
                 **{k: 'buts/tirs ? écrire « Zone + (buts/tirs) »' for k in ('zone_+', 'zone_plus', 'superiorite', '6c5')},
                 **{k: 'marqués, tirés, obtenus ou concédés ? écrire « Buts penalty » et « Tirs penalty »'
                    for k in ('penalty', 'penaltys', 'penalties', 'pen')},
                 **{k: 'buts ou tirs ? écrire « Buts contre-attaque » et « Tirs contre-attaque »'
                    for k in ('contre_attaque', 'contre_attaques')},
                 **{k: 'commises ou obtenues ? écrire « exclusions commises » ou « exclusions obtenues »' for k in (
                     'expulsiones_recibidas', 'espulsioni_subite')},
                 **{k: "interceptions ou ballons libres ?" for k in ('recuperi', 'recuperaciones', 'palle_recuperate',
                                                                     'balones_recuperados', 'ballons_recuperes')}}
# P1-896 : « PD » = « penalties drawn » sur une feuille World Aquatics, « passes décisives » sur une feuille française. Avant,
# les passes décisives d'une feuille « Buts ; Tirs ; PD » étaient comptées comme des penalties obtenus, sans rien signaler.
_FRENCH_STAT_KEYS = {'buts', 'but', 'tirs', 'tir', 'arrets', 'pertes', 'contres', 'fautes', 'joueuse', 'bonnet', 'equipe'}
_WA_STAT_KEYS = {'ed', 'ef', 'pf', 'sv', 'st', 'to', 'bl', 'as', 'goals', 'shots', 'g', 'sh', 'ps', 'cp', 'fp'}


# P1-908 : cases d'une feuille tenue à la main puis recopiée. Bâtons (« III », « IIIII II », « ||| ») comptés un par un ; « IV »,
# « x », « 3 (1) » restent refusés (sens incertain).
_TALLY = re.compile(r'[I|l](?:\s*[I|l]){0,39}')
_PIPES = re.compile(r'\|(?:\s*\|)+')
_COUNT_WITH_DETAIL = re.compile(r'(\d{1,3})\s*\(\s*(?:dont\s+|incl\.?\s+|including\s+)?(\d{1,3})\s*(?:x\s*)?(?:sur\s+|en\s+|de\s+)?([^\d\s()][^()]*|5\s*m|6\s*c\s*5)\)', re.I)
_DETAIL_WORDS = {
    'pen': ('pen', 'penalty', 'penaltys', 'penalties', 'penaltis', '5m', '5_m'),
    'sup': ('sup', 'superiorite', 'superiorites', 'zone_+', 'zone_plus', 'z+', '6c5', '6_c_5', 'h+', 'homme_en_plus', 'pp', 'power_play'),
    'ca': ('ca', 'contre_attaque', 'contre_attaques', 'counter', 'counter_attack')}
_COUNT_WITH_UNIT = re.compile(r'(\d{1,3})\s*([^\W\d_][^\d()/]*)')


def _written_counts(raw, pipes=False):
    """P1-908 : « III » -> 3, « 3 (dont 1 pen.) » -> 3 buts dont 1 sur penalty, « 3 buts » -> 3. Modifie ``raw`` (statistiques comptées
    seulement) ; toute autre écriture est laissée telle quelle (refusée plus loin avec la raison). ``pipes`` : la feuille compte
    en barres (« || » ailleurs) : une barre seule y vaut 1 ; sinon « | » reste une case vide."""
    for stat in [s for s in raw if s in STATS and s != 'minutes' and raw[s]]:
        cell = raw[stat].strip()
        if _TALLY.fullmatch(cell) and (cell != '|' or pipes):
            raw[stat] = str(len(re.sub(r'\s', '', cell)))
            continue
        m = _COUNT_WITH_DETAIL.fullmatch(cell)
        if m and stat in ('buts', 'tirs'):
            word = _norm(m.group(3))
            sit = next((k for k, words in _DETAIL_WORDS.items() if word in words), None)
            if sit and int(m.group(2)) <= int(m.group(1)):
                raw[stat] = m.group(1)
                if _empty_cell(raw.get(f'{stat}_{sit}')):  # la colonne de la feuille prime
                    raw[f'{stat}_{sit}'] = m.group(2)
            continue
        m = _COUNT_WITH_UNIT.fullmatch(cell)
        if m and _column(m.group(2)) == stat:
            raw[stat] = m.group(1)
    fraction = _GOALS_SHOTS_CELL.match(raw.get('tirs', ''))
    if fraction and raw.get('buts') == fraction.group(1):  # « Buts 3 ; Tirs 3/6 » : la colonne « Buts » confirme la lecture
        raw['tirs'] = fraction.group(2)


def _wa_fouls(raw_cols, header):
    """Bloc « Personal Fouls » d'une feuille World Aquatics : types d'exclusion -> colonnes internes additionnées en
    « exclusions » (seulement sans colonne d'exclusions explicite), « P » -> penalties concédés. Reconnu seulement
    avec au moins deux colonnes de type d'exclusion (sinon « P » ou « CS » peuvent signifier autre chose)."""
    keys = [_norm(c) for c in raw_cols]
    if sum(k in _WA_EXCLUSION_TYPES for k in keys) < 2 and not {'x', 'ps', 'ca'} <= set(keys):
        return header
    header = list(header)
    for i, k in enumerate(keys):
        if k in _WA_SITUATIONS and header[i] == k and f'buts_{_WA_SITUATIONS[k]}' not in header:
            header[i] = _WA_SITUATION_PREFIX + _WA_SITUATIONS[k]
        elif k in _WA_EXCLUSION_TYPES and 'exclusions' not in header:
            header[i] = _WA_EXCLUSION_PREFIX + k
        elif k == 'p' and 'penalties_concedes' not in header:
            header[i] = 'penalties_concedes'
    return header


_MIN_SEC = (re.compile(r'(\d{1,3}):(\d{2})'),
            re.compile(r'0{1,2}:(\d{1,2}):(\d{2})'),  # P1-980 : durée d'un tableur (« 0:24:35 »)
            re.compile(r"(\d{1,3}) ?(?:'|m|mn|mins?) ?(?:(\d{1,2}) ?(?:''|\"|s|sec)?)?"))  # P1-980 : « 24'35 », « 24 min 35 », « 24m35s », « 24' »


def _playing_minutes(text):
    """Temps de jeu « 24:35 » (min:s, écriture des feuilles officielles) -> minutes décimales (P2-69) ; aussi « 24'35 », « 24'35'' », « 24 min 35 »,
    « 24m35s », « 24' », « 0:24:35 » (P1-980 : avant, la ligne entière était refusée, buts compris) ; ValueError sinon (« 7:75 », « 24h35 »)."""
    t = re.sub(r'\s+', ' ', text.strip().lower().replace('’', "'").replace('′', "'").replace('″', '"'))
    typed = re.fullmatch(r'([1-9]|[1-5]\d):([0-5]\d):00', t)  # « 24:35 » tapé dans un tableur, lu 24 h 35, exporté « 24:35:00 » (même règle que xlsx_import)
    m = typed or next((found for found in (p.fullmatch(t) for p in _MIN_SEC) if found), None)
    if not m or int(m.group(2) or 0) >= 60:
        raise ValueError('minutes')
    return round(int(m.group(1)) + int(m.group(2) or 0) / 60, 2)


def fmt_minutes(value):
    """Minutes décimales -> « 24:35 » (min:s, écriture des feuilles officielles) ; P3-55 : avant « 24.58 » (point anglais,
    secondes illisibles) pour une saisie « 24:35 »."""
    if value is None:
        return '–'
    total = int(round(float(value) * 60))
    return f'{total // 60}:{total % 60:02d}'


def _acronym(key):
    """P1-909 : sigle à points (« P.D. », « B.P. ») = le même sigle sans points (mêmes ambiguïtés, P1-896)."""
    return key.replace('_', '') if re.fullmatch(r'[a-z](?:_[a-z]){1,3}', key) and key not in SYNONYMS else key


def _column(name):
    if str(name or '').strip() in ('±', '+/−', '+/–'):
        return 'plus_moins'  # P2-504 : « ± » effacé par la normalisation
    key = _acronym(_norm(name))
    combined = key.replace('_/_', '/').replace('_/', '/').replace('/_', '/')
    if combined in _GOALS_SHOTS_KEYS or _SHOTS_AS_FRACTION.fullmatch(combined):
        return GOALS_SHOTS
    return SYNONYMS.get(key) or _header_variant(name) or key


_PLAYER_WORDS = ('bonnet', 'joueuse', 'joueur', 'maillot', 'cap')


def _header_variant(name):
    """P1-902 : en-tête connu écrit avec « Nb de… », « Nombre de… », « Total… », une parenthèse, ou « N° de bonnet » / « Bonnet
    n° » : avant, colonne non lue (buts et tirs perdus, bonnet remplacé par le nom). '' si l'en-tête est déjà connu tel quel
    ou reste inconnu ; « % », « moyenne » et tout autre mot ne sont jamais retirés."""
    key = _norm(name)
    if key in SYNONYMS or key in STATS:
        return ''
    plain = re.sub('_+', '_', re.sub(r"[()\[\]':?*°]", '_', key.replace('(s)', 's'))).strip('_')
    number = re.fullmatch(r'(?:n|no|num|numero)_(?:de_|du_|de_la_)?(\w+)|(\w+)_(?:n|no|num|numero)', plain)
    if number and (number.group(1) or number.group(2)) in _PLAYER_WORDS:
        return 'joueur'
    plain = re.sub(r'^(?:nb|nbr|nbre|nombre|total)_(?:de_|d_|des_)?|_total$', '', plain)
    if plain == key:
        return ''
    found = SYNONYMS.get(plain, plain)
    return found if found in STATS else ''


def _header_keys(raw_cols):
    """Clés brutes des en-têtes ; « N° de bonnet », « Bonnet n° » = « bonnet » (P1-902)."""
    return ['bonnet' if _header_variant(c) == 'joueur' else _acronym(_norm(c)) for c in raw_cols]


# P2-466 : au moins deux lettres d'affilée (un nom, pas un bonnet « 7 », « 1A », « #4 »)
_NAME_NOT_CAP = re.compile(r'[^\W\d_]{2,}')
_CAP_KEYS = {'bonnet', 'cap', 'maillot', 'num_bonnet', 'bonnets', 'numero', 'no', 'num', 'n',
             # P2-329 : numéro de bonnet multilingue (« Nr » + « Spieler » : le numéro donne la joueuse, Spieler le nom)
             'nr', 'nummer', 'sapkaszam', 'broj', 'gorro', 'dorsal', 'calottina', 'calotta', 'nomer', 'arithmos'}


def _box_header(raw_cols):
    """En-tête brut -> colonnes ; « Player » + « Cap » : le bonnet donne la joueuse, « Player » devient le nom
    (P1-54) — avant, la dernière colonne lue l'emportait et « Martin » remplaçait le bonnet 5."""
    keys = _header_keys(raw_cols)
    header = [_column(c) for c in raw_cols]
    exact = [SYNONYMS.get(_norm(c), _norm(c)) for c in raw_cols]
    for i, c in enumerate(raw_cols):
        # P1-902 : « Buts » + « Total buts » : la colonne exacte prime, l'autre reste listée non lue (jamais « en double »).
        if header[i] == exact[i] or not _header_variant(c):
            continue
        if header[i] == 'joueur':  # « Joueuse » à côté est le nom ; un second numéro de bonnet reste non lu
            clash = any(j != i and k in _CAP_KEYS and (k == _norm(raw_cols[j]) or j < i) for j, k in enumerate(keys))
        else:
            clash = header[i] in exact or header[i] in header[:i]
        if clash:
            header[i] = keys[i] = exact[i]
    has_cap = any(k in _CAP_KEYS for k in keys)
    if has_cap:
        for i, k in enumerate(keys):
            if header[i] == 'joueur' and k not in _CAP_KEYS:
                header[i] = 'nom' if 'nom' not in header else ''
    if 'pd' in keys and 'passes_dec' not in header and _FRENCH_STAT_KEYS & set(keys) and not _WA_STAT_KEYS & set(keys):
        header[keys.index('pd')] = 'pd'  # P1-896 : non lue, avec la question
    if _PASSES_AMBIGUOUS in header and ({'passes_reussies', 'passes_dec'} & set(header)) and 'passes_tot' not in header:
        header = ['passes_tot' if h == _PASSES_AMBIGUOUS else h for h in header]  # P2-503 : levée d'ambiguïté
    return header


def _line_columns(line):
    try:
        raw = next(csv.reader([line], delimiter=sniff_delimiter(line)), [])
        # P1-898 : journal d'actions en une autre langue (« Period, Clock, Event, … Assist ») : une colonne de chrono ET une
        # colonne d'action ; une colonne « Assist » ou « Gol » n'en fait pas une feuille de totaux.
        from analytics.app_bridge import AMBIGUOUS_TIME_HEADERS, HEADER_SYNONYMS, _canon_header
        kinds = {HEADER_SYNONYMS.get(k, 'chrono' if k in AMBIGUOUS_TIME_HEADERS else k) for k in map(_canon_header, raw)}
        return {_column(c) for c in raw} | ({'chrono', 'type'} if {'chrono', 'type'} <= kinds or {'_ecoule', 'type'} <= kinds
                                            else set())
    except csv.Error:
        return set()


def _is_box_header(cols):
    # P2-82 : une feuille sans colonne buts (ex. fichier des seules exclusions ou des arrêts, complément d'une feuille
    # de buts) est aussi une feuille de totaux dès qu'elle a une colonne de statistique comptée (temps de jeu seul exclu).
    counted = {'buts', GOALS_SHOTS} | (set(STATS) - {'minutes'})
    # P2-463 : colonne « nom » seule (feuille sans bonnets) acceptée aussi
    return bool(counted & cols) and bool({'joueur', 'nom'} & cols) and not ({'periode', 'chrono', 'type'} & cols)


def _header_index(text):
    """Ligne d'en-tête d'une feuille de totaux : la 1re des 10 premières lignes qui en a les colonnes (une
    feuille officielle commence souvent par un titre, la compétition, la date) ; 0 sinon (P2-49)."""
    for i, line in enumerate((text or '').lstrip('\ufeff').splitlines()[:10]):
        cols = _line_columns(line)
        if _is_box_header(cols):
            return i
        if {'periode', 'chrono', 'type'} & cols:
            return 0  # en-tête d'un journal d'événements : pas une feuille de totaux
    return 0


_TEAM_PREFIXES = ('equipe ', 'team ', 'club ')



_FIRST_NAME_KEY = '__prenom__'  # P2-472 : colonne « Prénom » réunie au nom de famille

def _label_team(value, aliases):
    """« A », « Équipe B », « Team A » ou nom exact saisi (alias) -> 'A'/'B' ; None sinon (aucune devinette)."""
    from analytics.app_bridge import _norm_name
    key = _norm_name(value).strip(' :')
    for prefix in _TEAM_PREFIXES:
        if key.startswith(prefix):
            short = key[len(prefix):].strip(' :')
            if short in ('a', 'b'):
                return short.upper()
            if short in (aliases or {}):
                return aliases[short]
    if key in ('a', 'b'):
        return key.upper()
    from analytics.app_bridge import OUR_WORDS, THEIR_WORDS  # P1-900 : titre de bloc ou fichier « Nous » / « Adversaire »
    return (aliases or {}).get(key) or ('A' if key in OUR_WORDS else 'B' if key in THEIR_WORDS else None)


def _cells_team(cells, aliases):
    """Ligne de titre de bloc : une seule cellule non vide qui nomme une équipe (« Équipe A », « Granville »)."""
    cells = [c.strip() for c in cells if c and c.strip()]
    if len(cells) != 1 or cells[0].lstrip('#').strip().isdecimal():
        return None
    return _label_team(cells[0], aliases) or _title_words_team(cells[0], aliases)


_TITLE_FILLERS = re.compile(r"^(?:(?:statistiques?|stats|feuille|totaux|joueu(?:se|r)s|equipe|club|team|match|bonnets|de|du|des|la|le|l'|d')[ :]+)+")


def _title_words_team(cell, aliases):
    """P0-918 : « Statistiques de Granville », « Équipe : Cherbourg (bleus) », « GRANVILLE - bonnets blancs ». Avant, un titre non reconnu
    entre deux blocs laissait les joueuses du 2e bloc à la PREMIÈRE équipe, sans un mot. Le reste du titre ne doit nommer aucune autre
    équipe."""
    from analytics.app_bridge import _norm_name, acronym_sides, short_team_name
    key = _TITLE_FILLERS.sub('', _norm_name(cell))
    key = re.sub(r'\s*\([^()]*\)\s*$|\s*[-–:, ]\s*(?:bonnets? )?(?:blancs?|bleus?|fonces?|noirs?|domicile|exterieur|recevant|visiteur|visiteuses?)\s*$', '',
                 key).strip(' :-–')
    if len(key) < 2:
        return None
    team = (aliases or {}).get(key) or _label_team(key, aliases) or short_team_name(key, aliases or {})
    if team not in ('A', 'B') and ' ' not in key:  # P2-1316 : « LUC », « Statistiques GWP (bleus) » (nom complet saisi)
        team = acronym_sides(cell, aliases).get(key.replace('.', ''))
    return team if team in ('A', 'B') else None


def _title_team(line, delimiter, aliases):
    try:
        cells = next(csv.reader([line], delimiter=delimiter), [])
    except csv.Error:
        return None
    return _cells_team(cells, aliases)


def _name_team(label, aliases, timed=False):
    """``timed`` (P0-953) : la période de la feuille est déjà connue : « Granville Q1 », « Granville MT2 » donnent aussi l'équipe.
    Équipe donnée par le nom du fichier (« A.csv », « Equipe_B.csv », « Granville.csv ») ou de la feuille Excel
    (« match.xlsx › Granville »)."""
    import os
    part = str(label).split('›')[-1].strip()
    stem = os.path.splitext(part)[0] if '›' not in str(label) else part
    found = _label_team(stem, aliases)
    if found is None:
        from analytics.app_bridge import team_and_period_in_name
        team, period = team_and_period_in_name(label, aliases)
        found = team if not period or timed else None  # P1-919 ; « Granville Q1 » : un quart, jamais les totaux du match
        if found is None and timed:
            from analytics.bundle import half_of
            found = _label_team(half_of(label)[1].rpartition('|')[2], aliases) if half_of(label)[0] else None
    return found


def _block_ranges(raw_cols):
    """Feuille officielle aux deux équipes CÔTE À CÔTE (deux tableaux sur les mêmes lignes, P2-86) : plages de
    colonnes [début, fin) de chaque tableau, ou None si l'en-tête ne décrit qu'un tableau.

    Découpe 1) aux colonnes d'en-tête vides qui séparent les tableaux, sinon 2) au retour de la colonne joueuse
    quand chaque tableau a exactement les mêmes colonnes. Chaque tableau doit avoir une colonne joueuse et une
    statistique comptée ; sinon pas de découpe (jamais de colonnes devinées)."""
    cols = [_column(c) if (c or '').strip() else '' for c in raw_cols]
    if 'equipe' in cols:
        return None
    keys = _header_keys(raw_cols)
    cap_like = [i for i, k in enumerate(keys) if k in _CAP_KEYS] or [i for i, c in enumerate(cols) if c == 'joueur']
    if len(cap_like) < 2:
        return None

    def valid(ranges):
        return len(ranges) >= 2 and all(
            sum(1 for i in cap_like if a <= i < b) == 1 and _is_box_header({c for c in cols[a:b] if c})
            for a, b in ranges)

    runs, start = [], None
    for i, c in enumerate(cols + ['']):
        if c and start is None:
            start = i
        elif not c and start is not None:
            runs.append((start, i))
            start = None
    if valid(runs):
        return runs
    offset = cap_like[0]
    starts = [i - offset for i in cap_like]
    ranges = [(a, b) for a, b in zip(starts, starts[1:] + [len(cols)])]
    if starts[0] == 0 and all(a >= 0 for a in starts) and valid(ranges):
        first = [c for c in cols[ranges[0][0]:ranges[0][1]]]
        if all([c for c in cols[a:b]][:len(first)] == first for a, b in ranges):
            return ranges
    return None


def _split_side_by_side(label, text):
    """[(nom, texte)] : un fichier aux tableaux côte à côte devient un « fichier » par tableau (« nom › tableau 2 »),
    titres au-dessus de l'en-tête découpés avec les mêmes colonnes (« Granville;;;;Nantes » → un titre par
    tableau). Le nom du fichier ne donne alors pas l'équipe (il nomme les deux tableaux)."""
    body = (text or '').lstrip('\ufeff')
    lines = body.splitlines()
    skip = _header_index(body)
    if not lines or skip >= len(lines):
        return [(label, text)]
    delimiter = sniff_delimiter(lines[skip])
    try:
        table = list(csv.reader(io.StringIO(body), delimiter=delimiter))
    except csv.Error:
        return [(label, text)]
    if len(table) != len(lines):  # cellule sur plusieurs lignes : pas de découpe hasardeuse
        return [(label, text)]
    ranges = _block_ranges(table[skip])
    if not ranges:
        return [(label, text)]
    out = []
    for k, (a, b) in enumerate(ranges, start=1):
        buf = io.StringIO()
        writer = csv.writer(buf, delimiter=delimiter, lineterminator='\n')
        for row in table:
            writer.writerow(row[a:b])
        out.append((f'{label} › tableau {k}', buf.getvalue()))
    return out


_PERIOD_STAT = re.compile(r'(.+?)_(?:de_la_|du_|en_)?(?:q|qt|p|t|quart|periode|quart_temps)_?([1-6])')


def _relayout(text, notes=None):
    """P1-903 : mises en page de tableur ramenées à « une ligne par joueuse, une colonne par statistique » (texte rendu tel
    quel si aucune n'est reconnue) : une COLONNE par joueuse (« Bonnet ; 1 ; 5 ; 7 » puis « Buts ; 0 ; 3 ; 1 »), en-tête sur
    DEUX lignes (« Buts » fusionné au-dessus de « 6c6 / 6c5 » : avant, « Buts » prenait la seule première sous-colonne, chiffre
    faux), et statistique découpée par période sans total (« Buts Q1 … Buts Q4 » : additionnés, seulement si Q1 à Q4 y sont)."""
    source = _LONE_CR_BOX.sub('\n', str(text or '').lstrip('\ufeff'))
    lines = source.splitlines()
    first = next((ln for ln in lines[:10] if ln.count(sniff_delimiter(ln)) >= 1), '')
    if not first:
        return text
    delimiter = sniff_delimiter(first)
    try:
        table = [[c.strip() for c in row] for row in csv.reader(io.StringIO(source), delimiter=delimiter)]
    except csv.Error:
        return text
    new = _transposed_players(_named_players_row(table)) or _two_line_header(table)
    new = _period_sums(new or table) or new
    new = _shots_from_outcomes(new or table, notes) or new
    if new is None:
        return text
    out = io.StringIO()
    csv.writer(out, delimiter=delimiter, lineterminator='\n').writerows(new)
    return out.getvalue()


_CAP_TITLE = re.compile(r'(?:n\s*[°ºo]?\s*|#\s*)?(\d{1,2})(?:\s*[-–:.]?\s*[^\W\d_].*)?', re.I)


def _named_players_row(table):
    """P1-907 : tableau croisé actions × joueuses (« Action ; 5 ; 7 ; Total » ou « Granville ; 5 - Ana ; 7 - Zoé ») : la 1re case de la
    ligne des joueuses devient « Bonnet » (un autre mot, un nom d'équipe, passe en titre au-dessus). Seulement si TOUTES les autres
    cases sont des bonnets (« Total » admis) suivis d'une ligne de statistique. « ; 1 ; 2 ; 3 ; 4 » reste refusé : bonnets ou
    périodes ?"""
    counted = set(STATS) - {'minutes'}
    out = []
    for i, row in enumerate(table):
        rest = [c for c in row[1:] if c and _norm(c) not in TOTAL_LABELS]
        caps = [_CAP_TITLE.fullmatch(c) for c in rest]
        below = next((r for r in table[i + 1:] if any(r)), [])
        first = row[0] if row else ''
        if not (len(rest) > 1 and all(caps) and below and _column(below[0]) in counted | {'nom'} | set(_OUTCOMES)
                and _column(first) not in set(STATS) | {'joueur', 'nom', 'equipe', 'periode', 'chrono', 'type', GOALS_SHOTS} | set(_OUTCOMES)):
            out.append(row)
            continue
        numbers = [int(m.group(1)) for m in caps]
        bare = all(c.isdecimal() for c in rest)
        if len(set(numbers)) < len(numbers) or bare and sorted(numbers) == list(range(1, len(numbers) + 1)) and len(numbers) <= 6:
            return table
        if first and _norm(first) not in ('action', 'actions', 'statistique', 'statistiques', 'stat', 'stats'):
            out.append([first])
        out.append(['Bonnet'] + row[1:])
    return out


# P1-907 : tirs détaillés par résultat sans colonne « Tirs ».
_OUTCOMES = {}
for _w in ('tirs', 'tir', 'shots', 'shot'):
    for _k, _v in {'arretes': 'arrete', 'arrete': 'arrete', 'saved': 'arrete', 'rates': 'rate', 'rate': 'rate', 'manques': 'rate',
                   'manque': 'rate', 'a_cote': 'rate', 'hors_cadre': 'rate', 'non_cadres': 'rate', 'missed': 'rate', 'wide': 'rate',
                   'contres': 'contre', 'contre': 'contre', 'bloques': 'contre', 'blocked': 'contre', 'poteau': 'poteau',
                   'poteaux': 'poteau', 'sur_le_poteau': 'poteau'}.items():
        if f'{_w}_{_k}' not in SYNONYMS:
            _OUTCOMES[f'{_w}_{_k}'] = _v
_OUTCOMES.update({k: 'poteau' for k in ('poteau', 'poteaux')})


def _shots_from_outcomes(table, notes=None):
    """P1-907 : « Buts ; Tirs arrêtés ; Tirs à côté ; Tirs contrés » sans colonne « Tirs » : la somme est ajoutée (et dite), seulement
    si buts, tirs arrêtés ET tirs manqués y sont (sinon le nombre de tirs serait trop petit). None sinon."""
    for i, row in enumerate(table[:10]):
        kinds = [_column(c) if c else '' for c in row]
        if not {'joueur', 'nom'} & set(kinds):
            continue
        parts = [j for j, k in enumerate(kinds) if k in _OUTCOMES]
        found = [_OUTCOMES[kinds[j]] for j in parts]
        if {'chrono', 'type', 'tirs', GOALS_SHOTS} & set(kinds) or kinds.count('buts') != 1 or not {'arrete', 'rate'} <= set(found) \
                or len(found) != len(set(found)):
            return None
        parts.insert(0, kinds.index('buts'))
        width, out = len(row), [list(r) for r in table]
        out[i].append('Tirs')
        for r in out[i + 1:]:
            if len([c for c in r if c]) < 2:
                continue
            r += [''] * (width - len(r))
            if [_column(c) if c else '' for c in r[:width]] == kinds:
                r.append('Tirs')  # en-tête répété du bloc suivant
                continue
            cells = [{'buts': r[j]} if j == parts[0] else {'tirs': r[j]} for j in parts]
            for c in cells:
                _written_counts(c)
            filled = [v for c in cells for k, v in c.items() if k in ('buts', 'tirs') and not _empty_cell(v)]
            r.append((str(sum(int(v) for v in filled)) if all(v.isdecimal() for v in filled) else ' + '.join(filled)) if filled else '')
        if notes is not None:
            notes.append('tirs = ' + ' + '.join(f'« {row[j]} »' for j in parts) + ' (la feuille n’a pas de colonne « Tirs ») : à '
                         'vérifier si d’autres tirs ne sont pas notés')
        return out
    return None


_WHOLE_MATCH = {'total', 'totaux', 'match', 'match_complet', 'match_entier', 'general', 'total_match', 'total_general', 'final'}


def _split_by_period(text):
    """P0-906 : UNE feuille qui donne les totaux par joueuse ET par période (colonne « Période », ou blocs « Quart 1 », « Quart 2 »…)
    -> {période: texte} (numéros de ligne inchangés), {0: texte} si la feuille a aussi ses totaux du match par joueuse, ou None.
    Avant : colonne = feuille refusée ; blocs = SEUL le 1er quart lu comme le match entier. Une joueuse deux fois dans la même
    période : ce n'est pas une feuille de totaux (None)."""
    source = _LONE_CR_BOX.sub('\n', str(text or '').lstrip('\ufeff'))
    lines = source.splitlines()
    first = next((ln for ln in lines[:10] if ln.count(sniff_delimiter(ln)) >= 1), '')
    if not first or len(lines) > 2000:
        return None
    from analytics.app_bridge import AMBIGUOUS_TIME_HEADERS, HEADER_SYNONYMS, _canon_header, _period_label
    delimiter = sniff_delimiter(first)
    try:
        table = [[c.strip() for c in row] for row in csv.reader(io.StringIO(source), delimiter=delimiter)]
    except csv.Error:
        return None
    if len(table) != len(lines):
        return None

    def number(cell):
        cell = cell.strip(' :')
        if _norm(cell) in _WHOLE_MATCH:
            return 0
        label = _period_label(cell)
        return int(label) if label.isdecimal() and 1 <= int(label) <= 6 else None
    head = col = None
    for i, row in enumerate(table[:12]):
        kinds = {_column(c) for c in row if c}
        spots = [j for j, c in enumerate(row) if c and HEADER_SYNONYMS.get(_canon_header(c), _canon_header(c)) == 'periode']
        if any(_column(c) not in ROW_STATS and (_canon_header(c) in AMBIGUOUS_TIME_HEADERS
               or HEADER_SYNONYMS.get(_canon_header(c), _canon_header(c)) in ('chrono', '_ecoule', 'type')) for c in row if c):
            return None  # journal d'actions
        kinds -= {_column(row[j]) for j in spots} | {'periode'}
        if _is_box_header(kinds) and len(spots) < 2:
            head, col = i, spots[0] if spots else None
            break
    if head is None:
        return None
    ids = [j for j, c in enumerate(table[head]) if c and _column(c) in ('equipe', 'joueur', 'nom')]
    players = [j for j in ids if _column(table[head][j]) != 'equipe']
    current, title, seen, kept, shared, above = None, '', set(), {}, set(), None
    for i, row in enumerate(table):
        cells = [c for c in row if c]
        if len(cells) == 1 and col is None and not cells[0].isdecimal() and number(cells[0]) is not None:
            current = number(cells[0])
            continue
        if i <= head or len(cells) == 1:
            title = cells[0] if len(cells) == 1 else title
            shared.add(i)
            continue
        if not cells or [_column(c) for c in row if c] == [_column(c) for c in table[head] if c]:
            continue
        if col is not None:
            cell = row[col] if col < len(row) else ''
            if number(cell) and not any(row[j] for j in ids if j < len(row)) and above is not None and number(cell) > above[1]:
                for j in ids:  # P1-924 : bonnet et nom écrits (ou fusionnés) sur la seule ligne du 1er quart
                    row[j] = above[0][j]
            above = ([*row], number(cell)) if number(cell) else None
            if any(_norm(row[j]) in TOTAL_LABELS for j in ids if j < len(row)):
                continue
            if cell:
                current = number(cell)
            elif current is None:
                return None
        if current is None:
            return None
        who = tuple(row[j] if j < len(row) else '' for j in ids)
        if not any(row[j] for j in players if j < len(row)):
            continue
        if any(_norm(c) in TOTAL_LABELS for c in who):
            continue
        if (current, title, who) in seen:
            return None
        seen.add((current, title, who))
        kept.setdefault(current, set()).add(i)
    if len([p for p in kept if p]) < 2 and not (col is not None and kept):
        return None
    out = {}
    for p in [0] if 0 in kept else sorted(kept):
        buf = io.StringIO()
        writer = csv.writer(buf, delimiter=delimiter, lineterminator='\n')
        for i, row in enumerate(table):
            row = list(row) if i in shared or i in kept[p] else []
            if col is not None and len(row) > 1 and col < len(row):
                row[col] = ''
            writer.writerow(row or [''] * len(table[head]))
        out[p] = buf.getvalue()
    return out


def _read_period_blocks(name, periods, aliases, names, file_team, errors, ignored, warnings):
    """P0-906 : feuille découpée par `_split_by_period` -> texte d'une feuille du match (somme P1–P4, règles de `sum_periods`), ou None."""
    if 0 in periods:
        if warnings is not None:
            warnings.append(f'{name} : totaux du match écrits par la feuille elle-même : lus tels quels, ses lignes par période ne '
                            'sont pas relues.')
        return periods[0]
    said = []
    parse_files([(name, periods[min(periods)])], aliases, ignored=ignored, names=names, file_team=file_team, warnings=said)
    rows, errs, notes = sum_periods([(name, p, t) for p, t in periods.items()], aliases, names, file_team, absent_is_zero=True)
    once = {}  # même refus dans chaque période (équipe inconnue) : dit une fois
    for e in errs:
        once.setdefault(e.split(' — ', 1)[-1], e)
    errors.extend(k if k.startswith(name) and sum(e.endswith(k) for e in errs) > 1 else e if e.startswith(name) else f'{name} : {e}'
                  for k, e in once.items())
    if rows is None:
        return None
    if warnings is not None:
        warnings.extend(m for m in said if m.startswith(f'{name} : tirs = '))
        shown = [n.replace('(option « joueuse absente = n\'a pas joué » cochée)', '') .strip() for n in notes]
        warnings.append(f'{name} : totaux du match = somme des périodes de la feuille ({", ".join(_PERIOD_NAMES[p] for p in periods)}).')
        if shown:
            warnings.append(f'{name} — à vérifier : ' + ' ; '.join(shown[:8]) + (f' (+{len(shown) - 8})' if len(shown) > 8 else ''))
    return to_csv(rows)


_LONE_CR_BOX = re.compile(r'\r\n?')


def _transposed_players(table):
    """Table à une colonne par joueuse -> table à une ligne par joueuse, ou None. Exige une ligne « Bonnet » / « Joueuse » dont les
    autres cases ne sont pas des statistiques, puis au moins une statistique comptée en première colonne."""
    counted = set(STATS) - {'minutes'}
    blocks, block, titles, tail = [], None, [], []
    for row in table:
        cells = [c for c in row if c]
        if not cells:
            continue
        kind = _column(row[0]) if row[0] else ''
        rest = [c for c in row[1:] if c]
        if kind in ('joueur', 'nom') and rest and (block is None or any(k in counted for k, _ in block['rows'])):
            if any(_column(c) in counted | {'equipe', 'joueur', 'nom', 'type', 'chrono', 'periode', GOALS_SHOTS} for c in rest):
                return None
            block = {'titles': titles, 'rows': [(kind, row)]}
            blocks.append(block)
            titles = []
        elif block is not None and row[0] and rest:
            block['rows'].append((kind, row))
        elif len(cells) == 1:
            titles.append(cells[0])
        elif block is None:
            return None
    if not blocks or not all(any(k in counted for k, _ in b['rows']) for b in blocks):
        return None
    labels = []
    for b in blocks:
        for _k, row in b['rows']:
            if row[0] not in labels:
                labels.append(row[0])
    out = []
    for i, b in enumerate(blocks):
        out.extend([t] for t in b['titles'])
        if not i:
            out.append(labels)
        by_label = {}
        for _k, row in b['rows']:
            if row[0] in by_label:
                return None  # même statistique deux fois : rien n'est choisi
            by_label[row[0]] = row
        head = b['rows'][0][1]
        for col in range(1, len(head)):
            if head[col]:
                out.append([(by_label.get(name) or [])[col] if col < len(by_label.get(name) or []) else '' for name in labels])
    return out


def _two_line_header(table):
    """« Équipe ; Bonnet ; Buts ; ; Tirs ; » au-dessus de « ; ; 6c6 ; 6c5 ; 6c6 ; 6c5 » -> « Buts 6c6 ; Buts 6c5 ; … », ou None."""
    for i, row in enumerate(table[:10]):
        kinds = [_column(c) if c else '' for c in row]
        if not _is_box_header({k for k in kinds if k}):
            continue
        if i + 1 >= len(table):
            return None
        sub = table[i + 1] + [''] * (len(row) - len(table[i + 1]))
        ids = [j for j, k in enumerate(kinds) if k in ('equipe', 'joueur', 'nom')]
        under_blank = [j for j, c in enumerate(row) if not c and j < len(sub) and sub[j]]
        if not under_blank or len([c for c in sub if c]) < 2 or any(sub[j] for j in ids) or any(re.fullmatch(r'[\d.,/ %-]+', c) for c in sub if c):
            return None
        head, top = [], ''
        for j in range(max(len(row), len(sub))):
            cell = row[j] if j < len(row) else ''
            top = cell or (top if j < len(sub) and sub[j] else '')
            head.append(' '.join(x for x in (top, sub[j] if j < len(sub) else '') if x))
        return table[:i] + [[]] + [head] + table[i + 2:]
    return None


_BARE_PERIOD = re.compile(r'(?:q|qt|p|t|quart|periode|quart_temps)_?([1-6])')


def _period_sums(table):
    """Colonnes « Buts Q1 … Buts Q4 » sans colonne « Buts » : une colonne « Buts » (somme) est ajoutée ; sinon None."""
    renamed = False
    for i, row in enumerate(table[:10]):
        kinds = [_column(c) if c else '' for c in row]
        if not {'joueur', 'nom'} & set(kinds) or {'chrono', 'type'} & set(kinds):
            continue
        # P1-915 : « Bonnet ; Q1 ; Q2 ; Q3 ; Q4 ; Total » sous un titre « Buts par quart-temps » : la statistique est celle du titre.
        above = _norm(' '.join(c for r in table[:i] for c in r))
        if re.search(r'(?:^|_)(?:buts|goals)(?:_|$)', above) and not re.search(r'(?:^|_)(?:tirs?|shots?|encaisses|exclusions?|pertes?|arrets?|fautes?)(?:_|$)', above) \
                and not set(kinds) & set(STATS) and {1, 2, 3, 4} <= {int(m.group(1)) for m in (_BARE_PERIOD.fullmatch(_norm(c)) for c in row) if m}:
            row = [f'Buts Q{_BARE_PERIOD.fullmatch(_norm(c)).group(1)}' if _BARE_PERIOD.fullmatch(_norm(c)) else 'Buts' if _norm(c) == 'total' else c
                   for c in row]
            table, renamed = table[:i] + [row] + table[i + 1:], True
            kinds = [_column(c) if c else '' for c in row]
        groups = {}
        for j, cell in enumerate(row):
            m = _PERIOD_STAT.fullmatch(_norm(cell)) if cell and kinds[j] not in STATS else None
            stat = _column(m.group(1)) if m else ''
            if stat in STATS:  # P1-976 : « Temps de jeu Q1 … Q4 » aussi (avant : colonnes « non lues », temps de jeu absent)
                groups.setdefault(stat, {}).setdefault(int(m.group(2)), j)
        groups = {k: v for k, v in groups.items() if k not in kinds and {1, 2, 3, 4} <= set(v)}
        if 'minutes' in groups and any(' + ' in _minutes_sum([r[j].strip() for j in groups['minutes'].values() if j < len(r) and not _empty_cell(r[j])])
                                       for r in table[i + 1:] if len([c for c in r if c]) > 1):
            del groups['minutes']  # une case de temps illisible : colonnes laissées « non lues » (dit), jamais la ligne entière refusée (buts perdus)
        if not groups:
            return table if renamed else None
        width = len(row)
        out = [list(r) for r in table]
        out[i] += [stat for stat in groups]
        for r in out[i + 1:]:
            if len([c for c in r if c]) < 2:
                continue
            r += [''] * (width - len(r))
            for stat, columns in groups.items():
                cells = [r[j] for j in columns.values() if j < width]
                filled = [c.strip() for c in cells if not _empty_cell(c)]
                marks = [len(c) if re.fullmatch(r'[xX✓✔×]{1,9}', c) else int(c) if c.isdecimal() else None for c in filled]  # P2-978 : bâtons « x »
                r.append(_minutes_sum(filled) if stat == 'minutes' else str(sum(marks)) if filled and None not in marks
                         else ' + '.join(filled))
        return out
    return None


def _minutes_sum(cells):
    """P1-976 : temps de jeu des quarts (« 7 », « 7,5 », « 7:30 ») additionné ; écrit en min:s si un quart l'était. Case illisible : cases
    jointes par « + », que la lecture refuse ensuite avec sa raison (rien n'est deviné)."""
    if not cells:
        return ''
    try:
        values = [float(c.replace(',', '.')) if re.fullmatch(r'\d+(?:[.,]\d+)?', c) else _playing_minutes(c) for c in cells]
    except ValueError:
        return ' + '.join(cells)
    if not all(math.isfinite(v) and v >= 0 for v in values):
        return ' + '.join(cells)
    total = sum(values)
    if any(not re.fullmatch(r'\d+(?:[.,]\d+)?', c) for c in cells):
        return fmt_minutes(total)
    return f'{total:g}' if total == int(total) else f'{round(total, 2)}'


def _summed_period(cell, header):
    """« Buts Q1 » quand la feuille a aussi « Buts » (écrit, ou somme faite ici) : lue dans le total, pas une colonne perdue."""
    m = _PERIOD_STAT.fullmatch(_norm(cell))
    return bool(m) and _column(m.group(1)) in STATS and _column(m.group(1)) in header


def _several_matches(raw_cols, header, body):
    """P1-934 : raison du refus d'une feuille de totaux de PLUSIEURS MATCHS (« Adversaire » : Cherbourg, Lille), sinon ''. Avant : seul le premier match
    était gardé, les lignes des autres dites « déjà présentes ». Exigé : une même joueuse sur les lignes de deux matchs."""
    from analytics.journal_layout import _MATCH_COLUMNS
    ids = [i for i, h in enumerate(header) if h in ('equipe', 'joueur', 'nom', _FIRST_NAME_KEY)]
    days = [str(c).strip()[:20] for c in raw_cols if re.fullmatch(r'(?:j|journee|match)_?\d{1,2}', _norm(c))]
    if len(days) > 1:  # P1-974 : « J1 ; J2 ; J3 ; Total » : le total de la saison était pris pour les buts du match
        return f"une colonne par match ou par journée ({', '.join(f'« {d} »' for d in days[:4])}) : ses totaux ne sont pas ceux d'un match — importer une feuille par match"
    for j, name in enumerate(raw_cols):
        if _norm(name) not in _MATCH_COLUMNS:
            continue
        seen = {}
        for r in body:
            who = tuple(r[i].strip() for i in ids if i < len(r))
            if j < len(r) and r[j].strip() and any(who):
                seen.setdefault(who, []).append(r[j].strip())
        values = list(dict.fromkeys(v for vs in seen.values() for v in vs))
        if len(values) > 1 and any(len(set(vs)) > 1 for vs in seen.values()):
            return f"plusieurs matchs dans la même feuille (« {str(name).strip()[:30]} » : {', '.join(values[:3])[:80]}) : importer une feuille par match"
    return ''


def _sum_halves(text, notes=None):
    """P1-933 : une ligne par joueuse et par MI-TEMPS -> une ligne par joueuse (somme). Avant : seule la 1re mi-temps gardée. Les deux mi-temps doivent
    être dans la feuille ; une case vide ou illisible dans une des deux laisse la statistique vide (jamais 0)."""
    source = _LONE_CR_BOX.sub('\n', str(text or '').lstrip('\ufeff'))
    first = next((ln for ln in source.split('\n')[:10] if ln.count(sniff_delimiter(ln)) >= 2), '')
    if not first:
        return text
    delimiter = sniff_delimiter(first)
    try:
        table = [[c.strip() for c in r] for r in csv.reader(io.StringIO(source), delimiter=delimiter)]
    except csv.Error:
        return text
    for i, head in enumerate(table[:10]):
        kinds = [_column(c) if c else '' for c in head]
        col = next((j for j, c in enumerate(head) if _norm(c).replace('-', '_') in ('mi_temps', 'mitemps', 'half', 'mt')), None)
        if col is None or not _is_box_header(set(kinds)):
            continue
        ids = [j for j, k in enumerate(kinds) if k in ('equipe', 'joueur', 'nom')]
        halves, order = {}, []
        for r in table[i + 1:]:
            if len([c for c in r if c]) < 2 or any(_norm(r[j]) in TOTAL_LABELS for j in ids if j < len(r)):
                continue
            r = r + [''] * (len(head) - len(r))
            m = re.fullmatch(r'(?:mt|mi[- ]?temps)?\s*([12])\s*(?:e|er|ere|ère|[èe]me|re|nde?)?\s*(?:mt|mi[- ]?temps|half)?', r[col].lower())
            who = tuple(r[j] for j in ids)
            if not m or m.group(1) in halves.get(who, {}):
                return text
            if who not in halves:
                order.append(who)
            halves.setdefault(who, {})[m.group(1)] = r
        if {h for v in halves.values() for h in v} != {'1', '2'}:
            return text
        out = table[:i] + [[c for j, c in enumerate(head) if j != col]]
        for who in order:
            rows = list(halves[who].values())
            line = list(rows[0])
            for j in range(len(head)):
                if j not in ids and len(rows) == 2:
                    cells = [r[j] for r in rows]
                    line[j] = str(sum(map(int, cells))) if all(c.isdecimal() for c in cells) else ''
                    parts = [re.fullmatch(r'(\d{1,3})\s*/\s*(\d{1,3})', c) for c in cells]
                    if all(parts):  # « 2/5 » buts / tirs
                        line[j] = '/'.join(str(sum(int(m.group(g)) for m in parts)) for g in (1, 2))
            out.append([c for j, c in enumerate(line) if j != col])
        if notes is not None:
            notes.append('totaux du match = somme des deux mi-temps de la feuille')
        buf = io.StringIO()
        csv.writer(buf, delimiter=delimiter, lineterminator='\n').writerows(out)
        return buf.getvalue()
    return text


_SEASON_COLUMNS = {'matchs', 'matches', 'matchs_joues', 'nb_matchs', 'nombre_de_matchs', 'mj', 'games', 'games_played', 'gp', 'partidos', 'partite', 'spiele'}


def is_box_score(text):
    """Vrai si l'en-tête décrit une feuille de totaux (buts par joueuse) et non un journal d'événements."""
    if _split_by_period(text):
        return True
    text = _relayout(text)
    lines = (text or '').lstrip('\ufeff').splitlines()
    head = lines[_header_index(text)] if lines else ''
    return _is_box_header(_line_columns(head))


def _next_block(values, header, first_idx):
    """P0-958 : en-tête du bloc suivant (« Gardiennes » : N° ; Nom ; Arrêts ; Buts encaissés) -> (colonnes, indice du prénom, colonnes en double). Avant, le bloc
    était lu avec les colonnes du PREMIER en-tête : les arrêts devenaient des buts, et les buts encaissés des tirs, sans un mot."""
    from analytics.app_bridge import first_last_name_columns
    new, first = _wa_fouls(values, _box_header(values)), None
    pair = first_last_name_columns({i: _norm(c) for i, c in enumerate(values) if str(c).strip()})
    if pair and new[pair[1]] in ('nom', _norm(values[pair[1]])) and 'nom' not in [h for i, h in enumerate(new) if i not in pair]:
        first = pair[0]
        new[first], new[pair[1]] = _FIRST_NAME_KEY, 'nom'
    if GOALS_SHOTS in new and {'buts', 'tirs'} & set(new):
        new = ['' if h == GOALS_SHOTS else h for h in new]
    while new and not new[-1]:
        new.pop()
    if [h for h in new if h] == [h for h in header if h and h in new] and len([h for h in new if h]) == len([h for h in header if h]):
        return header, first_idx, []  # même en-tête répété
    return new, first, sorted({h for h in new if h and h != 'nom' and new.count(h) > 1})


def parse_files(files, aliases=None, ignored=None, total_checks=None, names=None, file_team=None, warnings=None, timed=False):
    """[(nom, texte)] -> (lignes, erreurs). Ligne : {'equipe','joueur','nom', stat: int, ...}.

    ``ignored`` (liste) reçoit, par fichier, les colonnes dont aucune statistique n'est tirée (« colonnes non lues — … »,
    même préfixe que l'import d'événements, P2-108) : avant, « EX », « TF »… disparaissaient sans le dire.

    Une joueuse présente deux fois (même équipe, même bonnet) est rejetée la 2e fois (pas d'addition
    devinée) ; les lignes « Total » sont ignorées (les totaux sont recalculés) ; buts > tirs = rejet.

    ``total_checks`` (liste) reçoit, par fichier et par équipe, les écarts entre la ligne « Total » de la feuille et la
    somme des lignes de joueuses LUES (P1-285) : une ligne rejetée ou absente rendait les totaux recalculés plus faibles
    sans le dire. Signalé « à vérifier », jamais corrigé (les totaux affichés restent ceux des lignes lues).

    ``warnings`` (liste) reçoit les points à vérifier qui ne rejettent aucune ligne (P2-465 : une équipe désignée par
    des noms SANS bonnet dans un fichier et par des bonnets SANS nom dans un autre — impossible de savoir si ce sont les
    mêmes joueuses ; si oui, les totaux d'équipe comptent double).

    ``file_team`` ('A'/'B') : équipe DÉCLARÉE par l'utilisateur pour une feuille sans colonne equipe ni titre / nom de
    fichier qui la nomme (P2-326) ; jamais appliquée à deux tableaux côte à côte (une seule équipe pour les deux).
    """
    from analytics.app_bridge import normalize_file_team
    file_team = normalize_file_team(file_team)
    rows, errors, seen = [], [], {}
    name_only = []
    expanded = []
    for name, text in files:
        short, notes = str(name or 'fichier')[:80], []
        text = _sum_halves(text, notes)
        periods = _split_by_period(text)
        if periods:
            text = _read_period_blocks(short, periods, aliases, names, file_team, errors, ignored, warnings)
            if text is None:
                continue
        expanded.extend(_split_side_by_side(short, _relayout(text, notes)))
        if warnings is not None:
            warnings.extend(f'{short} : {n}.' for n in notes)
    for name, text in expanded:
        label = str(name or 'fichier')[:100]
        file_totals, file_read = {}, {}
        text = (text or '').lstrip('﻿')
        if '\r' in text:  # P2-416 : fins de ligne « CR » seules (Excel pour Mac) -> « LF »
            text = re.sub(r'\r(?!\n)', '\n', text)
        original = text
        skip = _header_index(text)
        if skip:
            text = ''.join(text.splitlines(keepends=True)[skip:])
        head = text.split('\n', 1)[0]
        delimiter = sniff_delimiter(head)
        reader = csv.reader(io.StringIO(text), delimiter=delimiter)
        raw_cols = next(reader, [])
        header = _wa_fouls(raw_cols, _box_header(raw_cols))
        from analytics.app_bridge import first_last_name_columns, join_first_last
        first_last = first_last_name_columns({i: _norm(c) for i, c in enumerate(raw_cols) if str(c).strip()})
        first_idx = None
        if first_last and header[first_last[1]] in ('nom', _norm(raw_cols[first_last[1]])) \
                and 'nom' not in [h for i, h in enumerate(header) if i not in first_last]:
            # P2-472 : « Nom » + « Prénom » séparés : avant, seul le nom de famille lu (deux sœurs confondues).
            first_idx = first_last[0]
            header[first_idx] = _FIRST_NAME_KEY
            header[first_last[1]] = 'nom'
        if ignored is not None:
            known = set(ROW_STATS) | {'equipe', 'joueur', 'nom', GOALS_SHOTS, _FIRST_NAME_KEY}
            outcomes = {i for i, h in enumerate(header) if h in _OUTCOMES} if raw_cols and raw_cols[-1] == 'Tirs' else set()
            unread = [str(c).strip()[:40] + (f" ({_UNREAD_HINTS[_acronym(_norm(c))]})" if _acronym(_norm(c)) in _UNREAD_HINTS else '')
                      for i, (c, h) in enumerate(zip(raw_cols, header))
                      if str(c).strip() and h not in known and i not in outcomes and not _summed_period(c, header)
                      and not h.startswith((_WA_EXCLUSION_PREFIX, _WA_SITUATION_PREFIX))]
            if unread:
                ignored.append(f"colonnes non lues — {label} : " + ', '.join(f'« {c} »' for c in unread[:12])
                               + (f' (+{len(unread) - 12})' if len(unread) > 12 else ''))
        played = next((i for i, c in enumerate(raw_cols) if _norm(c) in _SEASON_COLUMNS), None)
        if played is not None and any(played < len(r) and re.fullmatch(r'\d{1,3}', r[played].strip()) and int(r[played]) > 1
                                      for r in csv.reader(io.StringIO(text), delimiter=delimiter)):
            errors.append(f"{label} : totaux de SAISON (colonne « {str(raw_cols[played]).strip()[:30]} » supérieure à 1), pas ceux d'un match : non importé.")
            continue
        several = _several_matches(raw_cols, header, list(csv.reader(io.StringIO(text), delimiter=delimiter))[1:])
        if several:
            errors.append(f'{label} : {several}')
            continue
        if GOALS_SHOTS in header and ({'buts', 'tirs'} & set(header)):
            # Colonnes séparées présentes : elles priment, la colonne combinée n'est pas relue (pas de double source).
            header = ['' if h == GOALS_SHOTS else h for h in header]
        doubled = sorted({h for h in header if h and h != 'nom' and header.count(h) > 1})
        if doubled:
            # Avant : la dernière colonne lue écrasait la première (valeurs d'un autre tableau prêtées à la joueuse).
            errors.append(f"{label} : colonnes en double ({', '.join(doubled)}) — une seule colonne par statistique, "
                          'ou deux tableaux côte à côte séparés par une colonne vide.')
            continue
        # Sans colonne equipe (feuille d'une seule équipe, ou feuille officielle en un bloc par équipe, P2-81) :
        # l'équipe vient d'une ligne de titre qui la nomme exactement (avant l'en-tête ou entre deux blocs), sinon du
        # nom du fichier / de la feuille. Jamais devinée : sans nom exact (A/B ou nom saisi), refus comme avant.
        context, declared = None, False
        pipes = any(_PIPES.fullmatch(c.strip()) for c in re.split('[;,\t\n]', text))
        if 'equipe' not in header:
            titles = [_title_team(ln, delimiter, aliases) for ln in original.splitlines()[:skip]]
            titles = [t for t in titles if t]
            context = titles[-1] if titles else _name_team(label, aliases, timed)
            if context is None and not any(
                    _title_team(ln, delimiter, aliases) for ln in text.splitlines()[1:]):
                from analytics.app_bridge import team_for
                if team_for(file_team, label) and '› tableau ' not in label:
                    context, declared = team_for(file_team, label), True  # P2-326 : équipe déclarée dans le formulaire d'import
                elif '› tableau ' in label:  # tableaux côte à côte : le nom du fichier ne peut pas nommer les deux
                    errors.append(f'{label} : équipe inconnue — écrire le nom exact de l\'équipe (ou A/B) au-dessus '
                                  'de chaque tableau, ou ajouter une colonne equipe.')
                    continue
                else:
                    errors.append(f'{label} : colonne equipe absente (A/B ou nom exact de l\'équipe) — ajouter une '
                                  'colonne equipe, un titre avec le nom exact de l\'équipe, nommer le fichier '
                                  'comme l\'équipe (ex. A.csv), ou choisir l\'équipe de ces fichiers à l\'import.')
                    continue
        pending = unknown_title = None
        where = label

        quarter_cells = {}  # P0-969 : {statistique: {quart: colonne}} quand la feuille a « Buts Q1 … Buts Q4 » ET « Buts »
        for i, c in enumerate(raw_cols):
            if warnings is not None and _summed_period(c, header):
                m = _PERIOD_STAT.fullmatch(_norm(c))
                quarter_cells.setdefault(_column(m.group(1)), {})[int(m.group(2))] = i
        quarter_cells = {s: v for s, v in quarter_cells.items() if {1, 2, 3, 4} <= set(v)}

        def next_header(values, n):
            nonlocal header, first_idx, where
            quarter_cells.clear()
            new, first, twice = _next_block(values, header, first_idx)
            if twice:
                errors.append(f"{label}, ligne {n} : colonnes en double ({', '.join(twice)}) dans l'en-tête de ce bloc : non lu.")
                new, first = [''] * len(new), None
            elif new is not header and ignored is not None:
                known = set(ROW_STATS) | {'equipe', 'joueur', 'nom', GOALS_SHOTS, _FIRST_NAME_KEY}
                left = [str(c).strip()[:40] for c, h in zip(values, new) if str(c).strip() and h not in known
                        and not h.startswith((_WA_EXCLUSION_PREFIX, _WA_SITUATION_PREFIX))]
                if left:
                    ignored.append(f"colonnes non lues — {label}, bloc ligne {n} : " + ', '.join(f'« {c} »' for c in left[:12]))
            if new is not header:
                where = f'{label}, bloc ligne {n}'  # colonnes complémentaires d'une même joueuse (gardienne) : réunies
            header, first_idx = new, first
        for n, values in enumerate(reader, start=skip + 2):
            words = {_column(v) for v in values if (v or '').strip()}
            if 'equipe' in header and 'equipe' in words and _is_box_header(words):
                next_header(values, n)  # P0-958
                continue
            # P1-618 : feuille_totaux.csv exportée (formules neutralisées) réimportée à l'identique.
            raw = {h: unsafe_cell((v or '').strip()) for h, v in zip(header, values) if h}
            if not any(raw.values()):
                if 'equipe' not in header:  # titre d'équipe sous une colonne sans en-tête
                    context = _cells_team([v for v in values if (v or '').strip()], aliases) or context
                continue
            only = [v.strip() for v in values if (v or '').strip()]
            if first_idx is not None:
                raw['nom'] = join_first_last(raw.pop(_FIRST_NAME_KEY, ''), raw.get('nom'))
            if 'equipe' not in header:
                switch = _cells_team([v for v in values if (v or '').strip()], aliases)
                if switch:
                    context, pending, declared = switch, None, False  # titre du bloc suivant
                    continue
                if _is_box_header({_column(v) for v in values if (v or '').strip()} | {'equipe'}):
                    if pending:  # P0-918 : bloc suivant sous un titre inconnu : jamais attribué à l'équipe d'avant
                        if rows and rows[-1]['joueur'] == rows[-1]['nom'] == pending[:40]:  # ce titre avait été pris pour une joueuse
                            false = rows.pop()
                            seen = {k: v for k, v in seen.items() if v[1] is not false}
                            name_only = [x for x in name_only if x != (false['equipe'], pending)]
                            file_read[false['equipe']].pop()
                        context, unknown_title, pending = None, pending, None
                    elif declared and warnings is not None:  # P1-961 : les deux équipes l'une sous l'autre, sans nom, et une seule équipe déclarée
                        warnings.append(f"{label}, ligne {n} : un autre tableau commence sans titre : ses joueuses sont comptées pour la même équipe, celle déclarée "
                                        "à l'import. Si c'est l'autre équipe, écrire le nom de chaque équipe au-dessus de son tableau et réimporter")
                    next_header(values, n)
                    continue  # en-tête du bloc suivant
                pending = only[0] if len(only) == 1 and not only[0].isdecimal() and not _SECTION_ROW.fullmatch(_norm(only[0])) \
                    and not _RATE_ROW.fullmatch(_norm(only[0])) else None
                if pending and ':' in pending:
                    continue
            if any(_norm(raw.get(k)) in TOTAL_LABELS for k in ('joueur', 'nom', 'equipe')):
                if total_checks is not None:
                    _note_total_row(raw, context if 'equipe' not in header else None, aliases, file_totals)
                continue
            summary = _summary_row(raw, aliases)
            if summary:
                if summary == 'total' and total_checks is not None:
                    _note_total_row(raw, context if 'equipe' not in header else None, aliases, file_totals)
                continue
            if 'equipe' not in header:
                if context is None:
                    errors.append(f'{label}, ligne {n} : équipe inconnue (aucun titre de bloc avec le nom exact '
                                  'de l\'équipe avant cette ligne).' if not unknown_title else
                                  f'{label}, ligne {n} : équipe inconnue — le titre « {unknown_title[:40]} » de ce bloc n\'est pas le nom d\'une '
                                  'des deux équipes du match.')
                    continue
                raw['equipe'] = context
            team = raw.get('equipe', '').upper()
            if team not in ('A', 'B'):
                from analytics.app_bridge import _norm_name
                from analytics.app_bridge import short_team_name  # P1-900 : « Nous / Adversaire », « Granville WP »
                cell = raw.get('equipe')
                from analytics.app_bridge import team_acronym  # P2-1311
                team = (aliases or {}).get(_norm_name(cell)) or short_team_name(cell, aliases) or team_acronym(cell, aliases, prefix=True) or team
            if team not in ('A', 'B'):
                errors.append(f"{label}, ligne {n} : équipe « {raw.get('equipe', '')[:40]} » inconnue (A/B ou nom exact).")
                continue
            from analytics.app_bridge import split_cap_name
            player, cell_name = split_cap_name(raw.get('joueur', '').lstrip('#').strip())
            if cell_name and not raw.get('nom'):
                raw['nom'] = cell_name  # P1-153 : « 7 Dupont » = bonnet 7, nom Dupont
            if _empty_cell(raw.get('nom')) or is_missing_cell(raw.get('nom')):
                raw['nom'] = ''
            elif raw.get('nom') and not cell_name and player.isdecimal():
                # P2-792 : colonnes bonnet + nom SÉPARÉES, nom « Dupont #7 » / « 7 Dupont » / « Dupont (C) » / « GK » : avant,
                # joueuse nommée ainsi (autre nom que « Dupont » de la feuille d'actions) ; « Dupont (9) » à côté du
                # bonnet 7 nommait le bonnet 7 sans mention. Même règle que l'import d'actions (P2-767).
                from analytics.app_bridge import check_cap_name
                kept, mention = check_cap_name(player, raw['nom'], 'joueuse')
                raw['nom'] = kept
                if mention and warnings is not None:
                    warnings.append(f'{label}, ligne {n} : {mention}.')
            if player and not raw['nom'] and _NAME_NOT_CAP.search(player) and not any(c.isdecimal() for c in player):
                # P2-466 : colonne « Player » / « Joueuse » / « Spieler » SANS colonne bonnet, remplie de noms : avant, le
                # nom était pris pour un BONNET (« bonnet Dupont », nom vide) — jamais relié à la même joueuse écrite
                # avec bonnet + nom dans un autre fichier (comptée deux fois). C'est un nom : traité comme P2-463.
                raw['nom'] = player
                player = ''
            if (not player or _empty_cell(player)) and raw.get('nom'):
                # P2-463 : bonnet absent (« », « - », « ? ») mais nom écrit : la joueuse est désignée par son nom (avant :
                # ligne rejetée « bonnet manquant » — une feuille sans colonne bonnet ne s'importait pas du tout — ou
                # deux joueuses au bonnet « - » confondues, la 2e rejetée « déjà présente » et ses buts perdus).
                player = raw['nom'].strip()
                name_only.append((team, player))
            elif player and raw.get('nom') and player.strip() == raw['nom'].strip() and not any(c.isdecimal() for c in player):
                # P1-469 : ligne « joueur = nom » (feuille DÉJÀ IMPORTÉE relue par « Ajouter » : une joueuse sans bonnet y
                # est enregistrée joueur = nom) : avant, jamais reliée à la même joueuse au bonnet + nom du nouveau
                # fichier — buts comptés deux fois. Même traitement que P2-463.
                name_only.append((team, player))
            if not player or _empty_cell(player):
                errors.append(f'{label}, ligne {n} : bonnet / joueuse manquant.')
                continue
            row = {'equipe': team, 'joueur': player[:40], 'nom': raw.get('nom', '')[:80]}
            _written_counts(raw, pipes)
            combined = raw.get(GOALS_SHOTS, '')
            if not _empty_cell(combined):  # « - », « — », « DNP » : non renseignée
                m = _GOALS_SHOTS_CELL.match(combined)
                if not m:
                    errors.append(f"{label}, ligne {n} : buts/tirs « {combined[:20]} » illisible (écrire buts/tirs, ex. 2/5).")
                    continue
                raw['buts'], raw['tirs'] = m.group(1), m.group(2)
            saves = _GOALS_SHOTS_CELL.match(raw.get('arrets', ''))
            if saves and int(saves.group(1)) <= int(saves.group(2)):  # P1-915 : « 8/15 » (arrêts / tirs reçus) ; avant, ligne rejetée
                raw['arrets'] = saves.group(1)
            sprint = _GOALS_SHOTS_CELL.match(raw.get('sprints', ''))
            if sprint:  # « 2/3 » : sprints gagnés / disputés (World Aquatics) -> gagnés ; avant, toute la ligne rejetée
                if int(sprint.group(1)) > int(sprint.group(2)):
                    errors.append(f"{label}, ligne {n} : sprints « {raw['sprints'][:20]} » : plus de sprints gagnés que "
                                  'disputés (écrire gagnés/disputés, ex. 2/3).')
                    continue
                raw['sprints'] = sprint.group(1)
            situation_error = None
            for h in [h for h in raw if h.startswith(_WA_SITUATION_PREFIX)]:
                if _empty_cell(raw[h]):
                    continue
                m = _GOALS_SHOTS_CELL.match(raw[h])
                if not m or int(m.group(1)) > int(m.group(2)):
                    situation_error = raw[h]
                    break
                sit = h[len(_WA_SITUATION_PREFIX):]
                raw[f'buts_{sit}'], raw[f'tirs_{sit}'] = m.group(1), m.group(2)
            if situation_error is not None:
                errors.append(f"{label}, ligne {n} : buts/tirs par situation « {situation_error[:20]} » illisible "
                              '(écrire buts/tirs avec buts ≤ tirs, ex. 1/2).')
                continue
            parts = [h for h in raw if h.startswith(_WA_EXCLUSION_PREFIX)]
            if parts:  # types d'exclusion World Aquatics -> exclusions commises (somme), cases vides non lues
                if any(not _empty_cell(raw[h]) and not raw[h].isdecimal() for h in parts):
                    bad = next(raw[h] for h in parts if not _empty_cell(raw[h]) and not raw[h].isdecimal())
                    errors.append(f"{label}, ligne {n} : type d'exclusion « {bad[:20]} » : doit être un entier ≥ 0.")
                    continue
                filled = [int(raw[h]) for h in parts if raw[h].isdecimal()]
                if filled:
                    raw['exclusions'] = str(sum(filled))
            try:
                for stat in STATS:
                    cell = raw.get(stat, '').strip()
                    if _empty_cell(cell):
                        continue  # « - », « DNP » : case non renseignée (jamais lue comme 0)
                    try:
                        value = (_playing_minutes(cell) if stat == 'minutes' and not re.fullmatch(r'\d+(?:[.,]\d+)?', cell)
                                 else float(cell.replace(',', '.')))
                    except ValueError:
                        raise ValueError(stat, cell) from None
                    # P1-286 : « inf » / « nan » / « 1e999 » acceptés par float() -> OverflowError (erreur 500 de
                    # l'import) ou valeur absurde ; refusés comme toute case illisible.
                    if not math.isfinite(value) or value < 0 or (stat != 'minutes' and value != int(value)):
                        raise ValueError(stat, cell)
                    row[stat] = value if stat == 'minutes' else int(value)
                for stat in FOUL_PERIODS:  # P2-515 : entiers ≥ 0, propres à la joueuse
                    cell = raw.get(stat, '').strip()
                    if _empty_cell(cell):
                        continue
                    if not cell.isdecimal() or len(cell) > 3:
                        raise ValueError(stat, cell)
                    row[stat] = int(cell)
                for stat in SIGNED:  # P2-504 : +/- signé, propre à la joueuse
                    cell = raw.get(stat, '').strip()
                    if _empty_cell(cell):
                        continue  # tiret seul, « DNP » : non renseigné (jamais 0)
                    try:
                        row[stat] = _signed_value(cell)
                    except ValueError:
                        raise ValueError(stat, cell) from None
            except ValueError as exc:
                stat, cell = exc.args[0], exc.args[1] if len(exc.args) > 1 else ''
                hint = (' (ou min:s, ex. 24:35)' if stat == 'minutes'
                        else ' (buts et tirs dans la même case : nommer la colonne « G/Sh » ou « buts/tirs »)'
                        if stat in ('buts', 'tirs') and '/' in cell else '')
                errors.append(f"{label}, ligne {n} : {LABELS.get(stat, stat).lower()} « {cell[:20]} » : doit être un "
                              + ("entier signé (ex. +2, -1, 0)." if stat in SIGNED else
                                 f"{'nombre' if stat == 'minutes' else 'entier'} ≥ 0{hint}."))
                continue
            if 'tirs' in row and row.get('buts', 0) > row['tirs']:
                errors.append(f"{label}, ligne {n} : {row['buts']} buts pour {row['tirs']} tirs (buts ≤ tirs).")
                continue
            per = sum(row[s] for s in FOUL_PERIODS if s in row)
            if 'fautes_perso' in row and per > row['fautes_perso']:
                # P2-515 : plus de fautes sur les périodes que de fautes personnelles au total : contradiction (une
                # période sans colonne peut cacher des fautes, donc seul « plus » est refusé, jamais « moins »).
                errors.append(f"{label}, ligne {n} : {per} fautes personnelles sur les périodes pour "
                              f"{row['fautes_perso']} au total — ligne ignorée.")
                continue
            order = _shot_order_error(row)
            if order:
                errors.append(f"{label}, ligne {n} : {order} — ligne ignorée.")
                continue
            over = [s for s in ('sup', 'pen', 'ca') if row.get(f'buts_{s}', 0) > row['buts'] or
                    row.get(f'tirs_{s}', 0) > row.get('tirs', row.get(f'tirs_{s}', 0))] if 'buts' in row else []
            if over:  # une situation ne peut pas dépasser le total de la joueuse
                errors.append(f"{label}, ligne {n} : buts/tirs en {_SITUATION_NAMES[over[0]]} supérieurs "
                              'au total de la joueuse — ligne ignorée.')
                continue
            for stat, columns in quarter_cells.items():
                cells = [values[i].strip() for i in columns.values() if i < len(values) and not _empty_cell(values[i])]
                if stat in row and cells and all(c.isdecimal() for c in cells) and sum(map(int, cells)) != row[stat]:
                    warnings.append(f"{label}, ligne {n} : {cap_ref(row['joueur'])} : {LABELS[stat].lower()} {row[stat]:g} au total, mais "
                                    f"{sum(map(int, cells))} en additionnant les quarts : total écrit gardé, à vérifier")
            file_read.setdefault(team, []).append(dict(row))
            key = (team, row['joueur'])
            if row['nom'] and row['joueur'] == row['nom'] and not any(c.isdecimal() for c in row['joueur']):
                # P2-471 : joueuse sans bonnet désignée « Marie Dupont » dans un fichier, « DUPONT Marie » dans un autre :
                # une seule joueuse (ordre des mots et casse ignorés), plus deux lignes comptées deux fois.
                key = (team, '\x00nom:' + person_key(row['nom']))
            if key in seen:
                labels, first = seen[key]
                first_label = labels[0]
                if where in labels:
                    errors.append(f"{label}, ligne {n} : {team} {cap_ref(row['joueur'])} déjà présente ({label}) — ligne ignorée.")
                    continue
                # P2-82 : même joueuse dans un AUTRE fichier (ex. buts dans un fichier, exclusions dans un autre) :
                # colonnes complémentaires réunies ; une même colonne aux valeurs différentes = ligne ignorée et
                # listée (aucune addition ni choix deviné), valeurs égales = doublon sans effet.
                clash = [s for s in ROW_STATS if s in row and s in first and row[s] != first[s]]
                if clash:
                    detail = ', '.join(f"{LABELS[s].lower()} {first[s]} / {row[s]}" for s in clash)
                    errors.append(f"{label}, ligne {n} : {team} {cap_ref(row['joueur'])} déjà présente ({first_label}) avec des "
                                  f"valeurs différentes ({detail}) — ligne ignorée.")
                    continue
                merged = {s: row[s] for s in ROW_STATS if s in row and s not in first}
                if 'buts' in (merged.keys() | first.keys()) and 'tirs' in (merged.keys() | first.keys()) \
                        and {**first, **merged}['buts'] > {**first, **merged}['tirs']:
                    errors.append(f"{label}, ligne {n} : {team} {cap_ref(row['joueur'])} : buts et tirs réunis depuis deux fichiers "
                                  f"incohérents (buts > tirs) — ligne ignorée.")
                    continue
                order = _shot_order_error({**first, **merged})
                if order:
                    errors.append(f"{label}, ligne {n} : {team} {cap_ref(row['joueur'])} : colonnes réunies depuis deux "
                                  f"fichiers incohérentes ({order}) — ligne ignorée.")
                    continue
                first.update(merged)
                labels.append(where)
                if row['nom'] and not first['nom']:
                    first['nom'] = row['nom']
                continue
            seen[key] = ([where], row)
            rows.append(row)
            if len(rows) > MAX_ROWS:
                raise ValueError(f'Trop de lignes de joueuses (max {MAX_ROWS}).')
        if total_checks is not None:
            total_checks.extend(_total_row_gaps(label, file_totals, file_read, names))
    if name_only:
        rows = _merge_name_only(rows, errors)
        if warnings is not None:
            warnings.extend(_name_cap_split_warnings(rows, seen, names))
    return rows, errors


def _name_cap_split_warnings(rows, seen, names=None):
    """P2-465 : par équipe, lignes désignées seulement par un nom (sans bonnet) d'un côté et seulement par un bonnet
    (sans nom) de l'autre, venant de fichiers différents : aucun moyen sûr de les relier. Si ce sont les mêmes
    joueuses, chacune est comptée deux fois dans les totaux d'équipe — signalé, rien n'est deviné ni retiré."""
    labels_of = {id(row): labels for labels, row in seen.values()}
    out = []
    for team in ('A', 'B'):
        named = [r for r in rows if r['equipe'] == team and r['nom'] and r['joueur'] == r['nom']]
        capped = [r for r in rows if r['equipe'] == team and not r['nom']]
        if not named or not capped:
            continue
        files_named = {lab for r in named for lab in labels_of.get(id(r), [])}
        files_capped = {lab for r in capped for lab in labels_of.get(id(r), [])}
        if files_named == files_capped and len(files_named) == 1:
            continue  # un seul fichier : une même joueuse n'y figure pas deux fois
        common = sorted({s for r in named for s in STATS if s in r} & {s for r in capped for s in STATS if s in r},
                        key=STATS.index)
        team_name = (names or {}).get(team) or f'équipe {team}'
        detail = (f" ; colonnes données des deux côtés : {', '.join(LABELS[s].lower() for s in common)}"
                  if common else '')
        out.append(f"{team_name} : {nb_word(len(named), 'joueuse désignée par son nom seul', 'joueuses désignées par leur nom seul')} "
                   f"({', '.join(sorted(files_named))[:120]}) et {nb_word(len(capped), 'par son bonnet seul', 'par leur bonnet seul')} "
                   f"({', '.join(sorted(files_capped))[:120]}) — si ce sont les mêmes joueuses, elles sont comptées deux "
                   f"fois dans les totaux de l'équipe{detail}. Ajouter les bonnets ou les noms pour les relier.")
    return out


def nb_word(n, one, many):
    return f'{n} {one if n < 2 else many}'


def _merge_name_only(rows, errors):
    """P2-463 : une joueuse désignée seulement par son nom (sans bonnet) dans un fichier et par bonnet + même nom dans
    un autre : une seule joueuse (colonnes complémentaires réunies, valeurs égales = doublon), jamais comptée deux fois.
    Valeurs différentes pour une même colonne : la ligne au bonnet est gardée, l'autre ignorée et listée. Nom porté par
    plusieurs bonnets de l'équipe : rien n'est deviné, la ligne sans bonnet est ignorée et listée."""
    from analytics.app_bridge import person_key
    capped = {}
    for r in rows:
        if r['joueur'] != r['nom'] and r['nom']:
            capped.setdefault((r['equipe'], person_key(r['nom'])), []).append(r)
    out = []
    for r in rows:
        if r['joueur'] != r['nom'] or not r['nom']:
            out.append(r)
            continue
        same = capped.get((r['equipe'], person_key(r['nom'])), [])
        if not same:
            out.append(r)
            continue
        if len(same) > 1:
            errors.append(f"{r['nom'][:40]} (équipe {r['equipe']}, sans bonnet) : nom porté par plusieurs bonnets "
                          f"({', '.join(c['joueur'] for c in same)}) — ligne ignorée.")
            continue
        first = same[0]
        clash = [s for s in ROW_STATS if s in r and s in first and r[s] != first[s]]
        if clash:
            detail = ', '.join(f"{LABELS[s].lower()} {first[s]} / {r[s]}" for s in clash)
            errors.append(f"{r['nom'][:40]} (équipe {r['equipe']}) : sans bonnet dans un fichier, {cap_ref(first['joueur'])} "
                          f"dans un autre, valeurs différentes ({detail}) — ligne sans bonnet ignorée.")
            continue
        merged = {**first, **{s: r[s] for s in ROW_STATS if s in r and s not in first}}
        if 'buts' in merged and 'tirs' in merged and merged['buts'] > merged['tirs']:
            errors.append(f"{r['nom'][:40]} (équipe {r['equipe']}) : buts et tirs réunis depuis deux lignes incohérents "
                          "(buts > tirs) — ligne sans bonnet ignorée.")
            continue
        first.update(merged)
    return out


def _note_total_row(raw, context, aliases, file_totals):
    """Valeurs entières de la ligne « Total » d'une équipe identifiée (colonne equipe = nom / A / B, ou titre de bloc) ;
    équipe inconnue (« Total » dans la colonne equipe) ou cellule illisible : rien n'est noté (aucun contrôle deviné)."""
    team = context
    if team is None:
        value = raw.get('equipe', '')
        if _norm(value) not in TOTAL_LABELS:  # « Total Granville » dans la colonne équipe
            value = re.sub(r'^\s*(?:sous[- ]?)?(?:total|totaux)\s*:?\s*(?:équipe|equipe)?\s+(?=\S)', '', value, flags=re.I)
        team = value.upper() if value.upper() in ('A', 'B') else None
        if team is None and _norm(value) not in TOTAL_LABELS:
            from analytics.app_bridge import _norm_name
            from analytics.app_bridge import short_team_name, team_acronym  # P2-1311 : « LUC » pour « Lille Université Club »
            team = (aliases or {}).get(_norm_name(value)) or short_team_name(value, aliases) or team_acronym(value, aliases, prefix=True)
    if team not in ('A', 'B') or team in file_totals:
        return
    values = {}
    combined = _GOALS_SHOTS_CELL.match(raw.get(GOALS_SHOTS, '') or '')
    if combined:
        values['buts'], values['tirs'] = int(combined.group(1)), int(combined.group(2))
    for stat in STATS:
        cell = (raw.get(stat) or '').strip()
        if stat != 'minutes' and cell.isdecimal():
            values[stat] = int(cell)
    if values:
        file_totals[team] = values


def _total_row_gaps(label, file_totals, file_read, names=None):
    names = names or {'A': 'Équipe A', 'B': 'Équipe B'}
    out = []
    for team in ('A', 'B'):
        if team not in file_totals:
            continue
        mine = file_read.get(team, [])
        gaps = [(stat, value, sum(r.get(stat, 0) for r in mine)) for stat, value in file_totals[team].items()]
        gaps = [g for g in gaps if g[1] != g[2]]
        if gaps:
            detail = ', '.join(f"{LABELS[s].lower()} {v} sur la ligne Total, {got} dans les lignes lues" for s, v, got in gaps)
            out.append(f"{label} — {names[team]} : {detail} (ligne de joueuse rejetée, absente ou case vide) — à vérifier ; "
                       "les totaux affichés sont ceux des lignes lues.")
    return out


_PERIOD_NAMES = {1: 'P1', 2: 'P2', 3: 'P3', 4: 'P4', 5: 'Prolongation 1', 6: 'Prolongation 2'}


def sum_halves(declared, aliases=None, names=None, file_team=None, absent_is_zero=False):
    """P0-944 : feuilles par joueuse des DEUX mi-temps -> somme, mêmes règles que ``sum_periods`` (rien n'est compté 0 sans le dire)."""
    rows, errors, unread = sum_periods(declared, aliases, names, file_team, absent_is_zero, need=(1, 2))

    def said(line):
        return re.sub(r'\bP([12])\b', lambda m: '1re mi-temps' if m.group(1) == '1' else '2e mi-temps', line)
    for r in rows or ():
        for s in FOUL_PERIODS:
            r.pop(s, None)
    return rows, [said(e) for e in errors], [said(u) for u in unread]


def sum_periods(declared, aliases=None, names=None, file_team=None, absent_is_zero=False, need=(1, 2, 3, 4)):
    """P2-516 : feuilles de totaux PAR JOUEUSE d'une seule période DÉCLARÉE (un fichier par période) -> (lignes du match,
    erreurs, non additionnés) ou (None, [raison], []).

    ``declared`` = [(nom, période, texte)]. Rien n'est additionné sans période déclarée. P1 à P4 doivent toutes être
    présentes (prolongations facultatives ; prolongation 2 sans prolongation 1 refusée) : une période absente n'est
    jamais comptée zéro. Par joueuse, une colonne n'est additionnée que si elle est renseignée pour TOUTES les périodes
    (joueuse absente d'une feuille de période, ou case vide : non additionnée, dit). Les fautes personnelles d'une
    feuille de période deviennent aussi les fautes de cette période (« F. perso. P3 »). Une feuille de période qui
    donne elle-même des fautes d'une autre période est refusée (période déclarée contredite).

    P2-519 : ``absent_is_zero`` = choix DÉCLARÉ par l'utilisateur (« joueuse absente d'une feuille de période = elle
    n'a pas joué cette période ») : une joueuse ABSENTE d'une feuille de période y compte 0, mais seulement pour les
    colonnes que cette feuille donne (colonne absente de la feuille : toujours non additionnée) ; une case VIDE reste
    non additionnée. Chaque zéro ainsi compté est dit (« comptée 0 en P3, option déclarée »). Jamais par défaut."""
    by_period = {}
    for name, p, text in declared:
        by_period.setdefault(p, []).append((name, text))
    missing = [_PERIOD_NAMES[p] for p in need if p not in by_period]
    if 6 in by_period and 5 not in by_period:
        missing.append(_PERIOD_NAMES[5])
    if missing:
        return None, ["feuilles par joueuse par période : " + ', '.join(missing) + " manquante(s). Rien n'est "
                      "additionné (une période absente n'est jamais comptée zéro) : importer une feuille pour chaque "
                      "période, ou une seule feuille du match complet."], []
    errors, per = [], {}
    for p, files in sorted(by_period.items()):
        rows, errs = parse_files(files, aliases, names=names, file_team=file_team, timed=True)
        errors += [f"{_PERIOD_NAMES[p]} — {e}" for e in errs]
        for r in rows:
            other = [s for s in FOUL_PERIODS if s in r and s != f'fautes_perso_p{p}']
            if other:
                return None, [f"{_PERIOD_NAMES[p]} : {r['equipe']} {cap_ref(r['joueur'])} a des fautes d'une autre "
                              "période (" + ', '.join(LABELS[s] for s in other) + ") — est-ce une feuille du match "
                              "complet ? Rien n'est additionné."], []
            if 'fautes_perso' in r:
                if f'fautes_perso_p{p}' in r and r[f'fautes_perso_p{p}'] != r['fautes_perso']:
                    return None, [f"{_PERIOD_NAMES[p]} : {r['equipe']} {cap_ref(r['joueur'])} : fautes personnelles "
                                  f"{r['fautes_perso']} et {r[f'fautes_perso_p{p}']} pour la même période — rien n'est "
                                  "additionné."], []
                r[f'fautes_perso_p{p}'] = r['fautes_perso']
            per.setdefault(p, {})[(r['equipe'], r['joueur'])] = r
    periods = sorted(per)
    if [p for p in by_period if p not in per]:
        empty = [_PERIOD_NAMES[p] for p in sorted(by_period) if p not in per]
        return None, [f"feuilles par joueuse par période : aucune ligne lue pour {', '.join(empty)} — rien n'est "
                      "additionné."] + errors[:5], []
    out, unread, order = [], [], []
    for p in periods:
        order += [k for k in per[p] if k not in order]
    # colonnes données par chaque feuille de période (pour une joueuse absente : 0 seulement là, si option déclarée)
    sheet_cols = {p: {s for r in per[p].values() for s in r} for p in periods}
    for key in order:
        present = [p for p in periods if key in per[p]]
        row = {'equipe': key[0], 'joueur': key[1],
               'nom': next((per[p][key]['nom'] for p in present if per[p][key].get('nom')), '')}
        for p in present:  # fautes de la période : propres à cette période, jamais additionnées
            if f'fautes_perso_p{p}' in per[p][key]:
                row[f'fautes_perso_p{p}'] = per[p][key][f'fautes_perso_p{p}']
        zero_periods = [p for p in periods if p not in present] if absent_is_zero else []
        for p in zero_periods:  # P2-519 : absente déclarée = 0 faute de la période, si la feuille donne les fautes
            if 'fautes_perso' in sheet_cols[p] or f'fautes_perso_p{p}' in sheet_cols[p]:
                row[f'fautes_perso_p{p}'] = 0
        cols = [s for s in STATS + SIGNED if any(s in per[p][key] for p in present)]
        skipped, zeroed = [], False

        def value(p, s):
            if p in present:
                return per[p][key].get(s)
            return 0 if (absent_is_zero and s in sheet_cols[p]) else None
        for s in cols:
            vals = [value(p, s) for p in periods]
            if all(v is not None for v in vals):
                total = sum(vals)
                row[s] = round(total, 2) if s == 'minutes' else total
                zeroed = zeroed or bool(zero_periods)
            else:
                skipped.append(LABELS[s].lower())
        if zero_periods and zeroed:
            unread.append(f"{key[0]} {cap_ref(key[1])}{' ' + row['nom'] if row['nom'] and row['nom'] != key[1] else ''}"
                          f" : absente de la feuille {', '.join(_PERIOD_NAMES[p] for p in zero_periods)} — comptée 0 "
                          "pour cette période (option « joueuse absente = n'a pas joué » cochée)")
        if skipped:
            absent = [_PERIOD_NAMES[p] for p in periods if key not in per[p]]
            why = (f"absente de la feuille {', '.join(absent)}" if absent and not absent_is_zero
                   else 'colonne absente d\'une feuille de période ou case vide' if absent
                   else 'case vide dans au moins une période')
            unread.append(f"{key[0]} {cap_ref(key[1])}{' ' + row['nom'] if row['nom'] and row['nom'] != key[1] else ''}"
                          f" : {why} — {', '.join(skipped)} non additionné(s)")
        if 'tirs' in row and row.get('buts', 0) > row['tirs']:
            row.pop('buts'), row.pop('tirs')
            unread.append(f"{key[0]} {cap_ref(key[1])} : buts > tirs une fois additionnés — non lus")
        out.append(row)
    return out, errors, unread


def period_goal_totals(declared, aliases=None, names=None, file_team=None):
    """P2-1562 : feuilles par joueuse d'une période (``declared`` = [(nom, période, texte)], déjà additionnées en feuille du match par
    ``sum_periods``) -> buts de chaque équipe dans chaque période {période: {'A': n | None, 'B': n | None}} : None quand une joueuse de
    l'équipe n'a pas de case « buts » renseignée sur la feuille de cette période (jamais compté zéro). {} si une feuille ne se lit pas.
    Gardé après la somme pour comparer le codage période par période (la feuille du match, seule, ne le permet plus)."""
    by_period = {}
    for name, p, text in declared:
        by_period.setdefault(p, []).append((name, text))
    out = {}
    for p, files in sorted(by_period.items()):
        rows, errs = parse_files(files, aliases, names=names, file_team=file_team, timed=True)
        if errs or not rows:
            return {}
        out[p] = {}
        for T in ('A', 'B'):
            mine = [r for r in rows if r['equipe'] == T]
            out[p][T] = sum(r['buts'] for r in mine) if mine and all('buts' in r for r in mine) else None
    return out


def _sheet_upto(period_goals, p):
    """P2-1940 : buts du fichier par période (ou mi-temps) cumulés de la 1re à ``p`` comprise ({'A', 'B'}) ; None si une valeur
    manque (jamais prise pour zéro)."""
    try:
        tot = {'A': 0, 'B': 0}
        for k in range(1, int(p) + 1):
            v = (period_goals or {}).get(k) or {}
            for T in ('A', 'B'):
                if not isinstance(v.get(T), int):
                    return None
                tot[T] += v[T]
        return tot
    except (TypeError, ValueError, AttributeError):
        return None


def _end_already_reached(video_end, upto, lacking=None):
    """P2-1940 : le dernier score lu (``video_end['score']``) compte-t-il déjà au moins autant de buts, au total, que le fichier
    jusqu'à la fin de la période de l'arrêt (``upto``) ? Alors aucun but de ce fichier n'est marqué après la dernière lecture
    dans cette période (un score ne redescend pas ; vrai quel que soit l'ordre des équipes).

    P3-2000 : côtés du bandeau connus (``video_end['a_side']`` = « left » / « right » : côté de l'équipe A, prouvé par les noms
    lus) et équipes dont le fichier compte plus de buts que le codage dans cette période (``lacking``) : vrai aussi quand le score
    lu de CHACUNE de ces équipes atteint déjà son cumul du fichier (sonde 640 : tableau d'équipes 3–1, Lille 1 but de plus que le
    codage en P2, dernier score lu 2–1 : Lille déjà à 1 avant l'arrêt — la fin de P2 non filmée n'explique pas son but)."""
    try:
        score = (video_end or {}).get('score')
        if not upto or not score or len(score) != 2:
            return False
        if int(score[0]) + int(score[1]) >= upto['A'] + upto['B']:
            return True
        side = (video_end or {}).get('a_side')
        if lacking and side in ('left', 'right'):
            read = ({'A': int(score[0]), 'B': int(score[1])} if side == 'left'
                    else {'A': int(score[1]), 'B': int(score[0])})
            return all(read[T] >= upto[T] for T in lacking)
        return False
    except (TypeError, ValueError, KeyError):
        return False


def _coded_period_end_unfilmed(video_end, p, halves, label, upto=None, lacking=None):
    """P3-1831 : période (ou mi-temps) codée dont la feuille compte plus de buts que le codage, la vidéo s'arrêtant PENDANT cette
    période (chrono lu non nul) : « ; fin de MT1 non filmée (vidéo arrêtée en P2 4:30) : des buts marqués ensuite peuvent manquer
    au codage » (captures du lien en attente : « pas encore mesurée … pas encore vus »). '' sinon (sonde 623 : feuille de MT1
    3–1, codage 2–1, vidéo arrêtée en P2 4:30 — avant, rien ne disait que la fin de MT1 n'était pas filmée)."""
    try:
        if not video_end:
            return ''
        stop = int(video_end['period'])
        if video_end.get('clock') == 0:
            # P2-2671 (sonde 707) : vidéo arrêtée à la fin de P1, feuille de MT1 (P1–P2) : P2 entière non filmée
            later = {int(q) for q in video_end.get('later_periods') or []}
            if not (halves and stop == 2 * p - 1 and 2 * p in later) or _end_already_reached(video_end, upto, lacking) \
                    or _waiting_parts_txt(video_end):
                return ''
            return (f" ; P{2 * p} non filmée (vidéo arrêtée à la fin de P{stop}) : des buts de P{2 * p} peuvent manquer au "
                    "codage")
        if stop not in ((2 * p - 1, 2 * p) if halves else (p,)):
            return ''
        clock = video_end.get('clock')
        at = f"P{stop}" + (f" {int(clock) // 60}:{int(clock) % 60:02d}" if isinstance(clock, (int, float)) else '')
    except (TypeError, ValueError, KeyError, AttributeError):
        return ''
    if _end_already_reached(video_end, upto, lacking):
        # P2-1940 (sonde 634) : dernier score lu 2–1 = feuille de MT1 2–1 : la fin non filmée n'explique rien (cause impossible)
        return ''
    waiting = _waiting_parts_txt(video_end)
    if waiting:
        return (f" ; fin de {label} pas encore mesurée (captures arrêtées en {at}, {waiting}) : des buts marqués ensuite peuvent "
                "ne pas encore avoir été vus")
    return f" ; fin de {label} non filmée (vidéo arrêtée en {at}) : des buts marqués ensuite peuvent manquer au codage"


def _goal_in_piece(span, period, clock):
    """P3-2111 : but codé (période, chrono en s) DANS le morceau absent ``span`` (``unfilmed_goal_pieces``) ; faux si inconnu."""
    try:
        kind, p = span.get('kind'), int(span['period'])
        cb, ca = span.get('clock_before'), span.get('clock_after')
        period, clock = int(period), float(clock)
    except (TypeError, ValueError, KeyError, AttributeError):
        return False
    if kind == 'period_end':
        return cb is not None and period == p and clock < float(cb)
    if kind == 'period_start':
        return period == p + 1 and (ca is None or clock > float(ca))
    if kind == 'period_junction':
        return ((period == p and cb is not None and float(cb) > 1 and clock < float(cb))
                or (period == p + 1 and ca is not None and clock > float(ca)))
    if not kind:
        return cb is not None and ca is not None and period == p and float(ca) < clock < float(cb)
    return False


def _coded_period_unfilmed_pieces(pieces, p, halves, lacking=None, a_side=None, events=None):
    """P3-1840 : morceaux absents de la vidéo (``unfilmed_goal_pieces``) situés dans la période (ou mi-temps) ``p`` où le score
    lu au tableau monte : « ; morceau absent de la vidéo (début de P2 → P2 5:56) où le tableau de score lu passe de 1–0 à 1–1 : un but a pu y
    être marqué, sans pouvoir être codé ». '' sinon (lacune 623 : la phrase P3-1831 ne citait que la fin non filmée alors que le
    tableau lisait déjà le but au début de P2).
    P3-2081 (sonde 648) : côtés du bandeau connus (``a_side`` = côté de l'équipe A, prouvé par les noms lus) et équipes en écart
    connues (``lacking`` : le fichier compte plus de buts que le codage de cette période) : un morceau où seul le score d'une
    AUTRE équipe monte n'explique pas l'écart (but de Lille du morceau, alors que c'est un but de Granville qui manque) : non cité."""
    import re
    quarters = {2 * p - 1, 2 * p} if halves else {p}
    out = []
    for piece in pieces or []:
        try:
            if not quarters & {int(q) for q in piece.get('periods') or []}:
                continue
            before, after = [int(x) for x in piece['before']], [int(x) for x in piece['after']]
            # P2-2583 (sonde 698 `--trois --lille-goal-unfilmed`) : « fichier 2 « Q2.mp4 » » devenait « « P2.mp4 » » :
            # le nom d'un fichier importé (entre « ») n'est jamais réécrit.
            label = ''.join(part if part.startswith('«') else re.sub(r'\bQ(\d)', r'P\1', part)
                            for part in re.split(r'(«[^»]*»)', str(piece['label'])))
        except (TypeError, ValueError, KeyError, AttributeError):
            continue
        n = (after[0] - before[0]) + (after[1] - before[1])
        if n <= 0:
            continue
        if lacking is not None and a_side in ('left', 'right'):
            idx = {'A': 0 if a_side == 'left' else 1, 'B': 1 if a_side == 'left' else 0}
            if not any(after[idx[T]] > before[idx[T]] for T in lacking):
                continue
            # P3-2111 (sonde 651 `sonde_un_fichier_pause.py --pause 30 --pause-board blank --q1-coupe 30 --tm-vide 10
            # --tableaux ecart`) : chaque but du morceau (équipe dont le score lu y monte) est déjà codé DANS le morceau
            # (but de Granville codé P1 1:00 dans « P1 1:03 → fin de P1 ») : « sans pouvoir être codé » est faux, et ce
            # but n'explique pas l'écart : non cité.
            span = piece.get('span')
            if span and events:
                inside = {T: sum(1 for e in events if e.get('type') == 'tir' and e.get('issue') == 'but'
                                 and e.get('equipe') == T and _goal_in_piece(span, e.get('periode'), e.get('chrono')))
                          for T in ('A', 'B')}
                # P3-2121 (sonde 652) : il suffit que les buts du morceau des équipes EN ÉCART y soient déjà codés (but de
                # Granville codé P1 1:00 dans « P1 1:02 → P2 1:30 », où le tableau passe de 0–0 à 1–1 : le but de Lille du
                # morceau n'explique pas l'écart de Granville).
                if all(inside[T] >= after[idx[T]] - before[idx[T]] for T in lacking):
                    continue
        out.append(f" ; morceau absent de la vidéo ({label}) où le tableau de score lu passe de {before[0]}–{before[1]} à {after[0]}–{after[1]} : "
                   + ("un but a pu y être marqué" if n == 1 else f"{n} buts ont pu y être marqués") + (", sans pouvoir être codé" if n == 1 else ", sans pouvoir être codés"))
    return ''.join(out)


def _other_file_agrees(other, p, T, coded, label, team, duplicate=False):
    """P3-1950 : « (le tableau d'équipes de MT1 en compte 2, comme le codage) » quand l'autre fichier importé compte, pour cette
    équipe et cette période, autant de buts que le codage ; '' sinon (ou valeur absente).

    P3-2703 (lacune 708) : ``duplicate`` = le codage de cette période contient des buts de l'équipe codés au même instant
    (doublon probable, P2-2672, dit juste après) : l'accord de l'autre fichier n'est plus présenté comme une confirmation."""
    try:
        value = (other or {}).get(p, {}).get(T)
    except AttributeError:
        return ''
    if not isinstance(value, int) or isinstance(value, bool) or value != coded:
        return ''
    what = f"la feuille par joueuse de {label}" if team else f"le tableau d'équipes de {label}"
    if duplicate:
        return (f" ({what} en compte {value}, comme le codage — mais deux buts de la même équipe au même chrono sont très "
                "improbables : ce fichier est aussi à vérifier)")
    return f" ({what} en compte {value}, comme le codage)"


def _board_shows_goal(e, observations, a_side, unit_label):
    """P3-2301 : but codé ``e`` que le tableau de score lu par la vidéo montre à son instant vidéo codé, dans sa période
    codée (changement +1 filmé, ``board_change_at_video`` ; période lue de part et d'autre = période codée ; côté du bandeau
    de l'équipe codée quand les noms lus le prouvent, ``a_side``) → « le tableau de score lu par la vidéo montre ce but en P3
    (2–1 → 3–1 entre 233,2 s et 236,4 s de la vidéo) », sinon ''. Rien n'est corrigé."""
    if not observations or e.get('video_s') in (None, ''):
        return ''
    try:
        from analytics.scoreboard_clock import board_change_at_video, usable_readings
        seen = board_change_at_video(e.get('video_s'), observations)
        if not seen:
            return ''
        start, end, before, after = seen
        prev = [r for r in usable_readings(observations) if r[0] <= start + 0.05]
        if not prev or prev[-1][1] != int(e.get('periode')):
            return ''
        up = [i for i in (0, 1) if after[i] > before[i]]
        if a_side not in ('left', 'right') or len(up) != 1:  # côté du bandeau non prouvé : rien n'est affirmé
            return ''
        if (up[0] == (0 if a_side == 'left' else 1)) != (e.get('equipe') == 'A'):
            return ''
    except (TypeError, ValueError, ImportError, IndexError):
        return ''
    sec = lambda x: f"{x:.1f}".replace('.', ',')  # noqa: E731
    return (f"le tableau de score lu par la vidéo montre ce but en {unit_label} ({before[0]}–{before[1]} → "
            f"{after[0]}–{after[1]} entre {sec(start)} s et {sec(end)} s de la vidéo)")


def _coded_goals_on_board(play, period_of, p, T, observations, a_side):
    """P3-2301 : « (le tableau de score lu par la vidéo montre ce but codé en P3 (…)) » pour le premier but codé de l'équipe
    ``T`` dans la période ``p`` (découpage de ``period_of``) que le tableau lu montre à son instant vidéo ; '' sinon."""
    if not observations:
        return ''
    seen, total = [], 0
    for e in play:
        if (period_of(e) == p and e.get('type') == 'tir' and e.get('issue') == 'but' and e.get('equipe') == T):
            total += 1
            try:
                gp = _PERIOD_NAMES.get(int(e.get('periode')), f"P{e.get('periode')}")
            except (TypeError, ValueError):
                continue
            shown = _board_shows_goal(e, observations, a_side, gp)
            if shown:
                seen.append(shown)
    if not seen:
        return ''
    if len(seen) == 1:
        # P3-2675 (sonde 707) : un seul but codé de l'équipe dans la période : « montre ce but codé », pas « un de ces buts »
        return f" ({seen[0].replace('montre ce but', 'montre ce but codé' if total == 1 else 'montre un de ces buts codés', 1)})"
    # P3-2620 (sonde 702) : plusieurs buts codés de la période vus au tableau — les dire tous (« montre 2 de ces buts
    # codés : en P1 (…), en P2 (…) »), pas « un de ces buts » quand le tableau en montre davantage.
    head = "le tableau de score lu par la vidéo montre ce but "
    parts = [s[len(head):] if s.startswith(head) else s for s in seen]
    what = f"ces {len(seen)} buts codés" if len(seen) == total else f"{len(seen)} de ces {total} buts codés"
    return f" (le tableau de score lu par la vidéo montre {what} : {', '.join(parts)})"


def board_confirms_team_sheet_period_gap(checks, events, names, observations, a_side):
    """P3-2840 (sonde 724 `sonde_deux_fichiers.py --trois --feuilles juste --tableaux ecart --dater --duree 8:00`) : avis
    d'import « equipes_q3.csv : tableau de totaux par équipe déclaré P3 — buts du tableau Granville 0 – 0 Lille, buts codés
    en P3 Granville 0 – 1 Lille : écart pour Lille (but manquant, en trop ou mal attribué ?) — à vérifier » laissait croire à
    un but codé en trop, alors que le tableau de score lu par la vidéo montre ce but (la page Statistiques le dit, P3-2301).
    Pour chaque équipe en écart dont le tableau de période compte MOINS de buts que le codage de cette période et dont le
    tableau lu montre des buts codés : « — pour Lille, le tableau de score lu par la vidéo montre ce but codé en P3 (…) » et,
    quand il les montre tous, « : le tableau d'équipes est plutôt à vérifier ». Côté du bandeau non prouvé, aucune lecture,
    tableau au-dessus du codage, mi-temps déclarée : inchangé. Rien n'est corrigé."""
    if not checks or not observations or a_side not in ('left', 'right'):
        return checks
    na, nb_ = (names or {}).get('A', 'A'), (names or {}).get('B', 'B')
    pat = re.compile(rf"^(.+ : tableau de totaux par équipe déclaré P(\d) — buts du tableau {re.escape(na)} (\d+) – (\d+) "
                     rf"{re.escape(nb_)}, buts codés en P\d {re.escape(na)} (\d+) – (\d+) {re.escape(nb_)} : écart pour "
                     rf".+? \(but manquant, en trop ou mal attribué \?\))(.*) — à vérifier$")

    def _p(e):
        try:
            return int(e.get('periode'))
        except (TypeError, ValueError):
            return None

    out = []
    for c in checks:
        text = str(c)
        m = pat.match(text)
        if not m:
            out.append(c)
            continue
        p = int(m.group(2))
        sheet = {'A': int(m.group(3)), 'B': int(m.group(4))}
        coded = {'A': int(m.group(5)), 'B': int(m.group(6))}
        adds = []
        for T, name in (('A', na), ('B', nb_)):
            if sheet[T] >= coded[T]:
                continue
            seen = _coded_goals_on_board(events or [], _p, p, T, observations, a_side).strip()
            if not seen:
                continue
            seen = seen[1:-1] if seen.startswith('(') and seen.endswith(')') else seen
            every = 'montre ce but codé' in seen or re.search(r'montre ces \d+ buts codés', seen)
            adds.append(f"pour {name}, {seen}" + (" : le tableau d'équipes est plutôt à vérifier" if every else ""))
        if not adds:
            out.append(c)
            continue
        out.append(f"{m.group(1)} — {' ; '.join(adds)}{m.group(7)} — à vérifier")
    return out


def board_confirms_goal_gaps(gaps, events, names, observations, a_side):
    """P2-2690 (sonde 709 `sonde_deux_fichiers.py --chevauchement --dater-fin --q1-sans-bandeau --feuilles q12 --tableaux ecart
    --xlsx classeur-equipes --duree 7:00`) : « Lille : 0 but sur la feuille importée, 1 dans le codage. » (feuille SOUS le
    codage) taisait que le tableau de score lu par la vidéo montre ce but codé (le contrôle par période du tableau d'équipes
    le disait, P3-2301). Ajoute « — le tableau de score lu par la vidéo montre ce but codé en P1 (…) » et, quand il montre
    TOUS les buts codés de l'équipe, « : la feuille est plutôt à vérifier ». Côté du bandeau non prouvé, aucune lecture,
    feuille au-dessus du codage : inchangé. Rien n'est corrigé."""
    if not gaps or not observations or a_side not in ('left', 'right'):
        return gaps
    out = []
    for g in gaps:
        text = str(g)
        for T in ('A', 'B'):
            name = (names or {}).get(T, T)
            m = re.match(rf"^{re.escape(name)} : (\d+) buts? sur la feuille importée, (\d+) dans le codage\.$", text)
            if not m or int(m.group(1)) >= int(m.group(2)):
                continue
            goals = [e for e in events or [] if e.get('equipe') == T and e.get('type') == 'tir' and e.get('issue') == 'but']
            seen = []
            for e in goals:
                try:
                    gp = _PERIOD_NAMES.get(int(e.get('periode')), f"P{e.get('periode')}")
                except (TypeError, ValueError):
                    continue
                shown = _board_shows_goal(e, observations, a_side, gp)
                if shown:
                    seen.append(shown)
            if not seen:
                break
            head = "le tableau de score lu par la vidéo montre ce but "
            if len(seen) == 1:
                what = seen[0].replace('montre ce but', 'montre ce but codé' if len(goals) == 1
                                       else 'montre un de ces buts codés', 1)
            else:
                parts = [s[len(head):] if s.startswith(head) else s for s in seen]
                what = (f"le tableau de score lu par la vidéo montre "
                        + (f"ces {len(seen)} buts codés" if len(seen) == len(goals) else f"{len(seen)} de ces {len(goals)} buts codés")
                        + f" : {', '.join(parts)}")
            text = text[:-1] + f" — {what}" + (" : la feuille est plutôt à vérifier." if len(seen) == len(goals) else ".")
            break
        out.append(text)
    return out


def _board_period_end_agrees(gaps, play, period_of, p, T, observations, a_side):
    """P3-2320 (sonde 672, `sonde_deux_fichiers.py --sup-trou --q2-start 300 --sans-chrono --dater --feuilles ecart`) : écarts
    de période qui se compensent (feuille de P1 « 2 buts, 1 codé », de P2 « 1 but, 2 codés ») dont le but codé le plus proche
    du changement de période n'est pas vu changer au tableau (marqué pendant le début de P2 non filmé, codé au début du
    fichier 2) : « à vérifier » taisait que le tableau de score lu EN FIN DE P1 compte, pour cette équipe, autant de buts que
    le codage jusqu'à P1 (et moins que la feuille) — preuve que le codage de P1 est juste. → « le tableau de score lu en fin
    de P1 (1–0 à 89,9 s de la vidéo) compte 1 but de Granville, comme le codage jusqu'à P1 ». Seulement avec le côté du
    bandeau prouvé par les noms (``a_side``), un score de fin de période retenu (``_period_end_scores``) et toutes les
    périodes 1…p codées ; '' sinon. Rien n'est corrigé."""
    if not observations or a_side not in ('left', 'right') or any(r not in gaps or T not in gaps[r] for r in range(1, p + 1)):
        return ''
    try:
        from analytics.scoreboard_clock import _period_end_scores
        end = _period_end_scores(observations).get(p)
        if not end:
            return ''
        score, second = end[0], float(end[1])
        board = score[0] if (T == 'A') == (a_side == 'left') else score[1]
        coded = sum(1 for e in play if (period_of(e) or 0) <= p and period_of(e) is not None and e.get('type') == 'tir'
                    and e.get('issue') == 'but' and e.get('equipe') == T)
        sheet = coded + sum(gaps[r][T] for r in range(1, p + 1))
    except (TypeError, ValueError, ImportError, IndexError):
        return ''
    if board != coded or board == sheet:
        return ''
    label = _PERIOD_NAMES.get(p, f'P{p}')
    where = (f"au début de {_PERIOD_NAMES.get(end[3], 'P' + str(end[3]))}, avant la reprise du jeu" if len(end) > 3
             else f"en fin de {label}")
    sec = f"{second:.1f}".replace('.', ',')
    return (f"le tableau de score lu par la vidéo {where} ({score[0]}–{score[1]} à {sec} s de la vidéo) compte "
            f"{board} but{'s' if board > 1 else ''} de cette équipe jusqu'à {label}, comme le codage")


def _board_end_confirms_coding(gaps, play, period_of, p, T, observations, a_side, halves, team):
    """P3-2705 (lacune 708) : feuille (ou tableau d'équipes) de période au-dessus du codage (« Granville 2 buts sur la feuille de
    P1, 1 codé ») alors que le tableau de score lu par la vidéo en fin de P1 compte, pour cette équipe, autant de buts que le
    codage jusqu'à P1 (``_board_period_end_agrees``, mêmes conditions : côté du bandeau prouvé, score de fin de période retenu,
    périodes 1…p codées) : dit dans la même ligne (avant : seulement au contrôle suivant). Quarts seulement ; '' sinon."""
    if halves:
        return ''
    agree = _board_period_end_agrees(gaps, play, period_of, p, T, observations, a_side)
    if not agree:
        return ''
    # P3-2801 (sonde 720) : « le tableau est plutôt à vérifier » juste après « le tableau de score lu par la vidéo … » se
    # lisait comme le tableau de score : c'est le tableau d'équipes importé qui est en cause.
    doc = "le tableau d'équipes" if team else 'la feuille'
    return f" — {agree} : {doc} est plutôt à vérifier"


def _shorten_repeated_board_end(lines, comp, gaps, play, period_of, observations, a_side, halves):
    """P3-2731 (lacune 710–712) : écarts de période qui se compensent — la ligne de la période (P3-2705) et celle des écarts qui se
    compensent (P3-2320) répétaient mot pour mot « le tableau de score lu par la vidéo en fin de P1 (1–0 à 89,9 s de la vidéo)
    compte 1 but de cette équipe jusqu'à P1, comme le codage ». La ligne de la période garde le constat en bref et renvoie au
    détail ; rien d'autre ne change."""
    if halves or not comp or not observations:
        return lines
    out = list(lines)
    for p in sorted(gaps):
        for T in ('A', 'B'):
            agree = _board_period_end_agrees(gaps, play, period_of, p, T, observations, a_side)
            if not agree or not any(agree in c for c in comp):
                continue
            label = _PERIOD_NAMES.get(p, f'P{p}')
            short = (f"le tableau de score lu par la vidéo compte comme le codage jusqu'à {label} (détail avec les écarts "
                     f"qui se compensent, ci-dessous)")
            out = [line.replace(f" — {agree} : ", f" — {short} : ", 1) if line.startswith(f"{label} : ") else line
                   for line in out]
    return out


def _compensating_period_gaps(gaps, play, period_of, names, halves, team, observations=None, a_side=None):
    """P3-1961 (sonde 636, `sonde_deux_fichiers.py --doublon xml2 --feuilles ecart --sup-trou`) : feuille de P1 « Granville 2 buts,
    1 codé » et feuille de P2 « Granville 1 but, 2 codés » étaient dites comme deux écarts sans lien, alors qu'ils se compensent
    (même total) : un but compté dans la période voisine par l'un des deux. Dit, avec le but codé de la période en trop le plus
    proche du changement de période (chrono à vérifier). ``gaps`` : {période : {équipe : buts du fichier − buts codés}} des
    périodes codées ; rien n'est corrigé."""
    unit = 'mi-temps' if halves else 'période'
    where = "au tableau d'équipes" if team else 'sur la feuille'
    out = []
    for p in sorted(gaps):
        q = p + 1
        if q not in gaps:
            continue
        for T in ('A', 'B'):
            d1, d2 = gaps[p].get(T), gaps[q].get(T)
            if not d1 or d2 is None or d1 + d2 != 0:
                continue
            lp, lq = (f'MT{p}', f'MT{q}') if halves else (_PERIOD_NAMES.get(p, f'P{p}'), _PERIOD_NAMES.get(q, f'P{q}'))
            k = abs(d1)
            more, less = (lp, lq) if d1 > 0 else (lq, lp)
            extra_p = q if d1 > 0 else p  # période où le codage compte le(s) but(s) en trop
            goals = [e for e in play if period_of(e) == extra_p and e.get('type') == 'tir' and e.get('issue') == 'but'
                     and e.get('equipe') == T and isinstance(e.get('chrono'), (int, float))]
            near = ''
            if goals:
                key = lambda e: (int(e.get('periode') or 0), -e['chrono'])  # noqa: E731 : ordre du match
                g = min(goals, key=key) if extra_p == q else max(goals, key=key)
                c = int(g['chrono'])
                gp = _PERIOD_NAMES.get(int(g['periode']), 'P' + str(g['periode']))
                shown = _board_shows_goal(g, observations, a_side, gp)  # P3-2301
                if not shown and not halves:
                    shown = _board_period_end_agrees(gaps, play, period_of, p, T, observations, a_side)  # P3-2320
                who = "le tableau d'équipes" if team else 'la feuille'
                near = (f" ; but de {names[T]} codé {gp} {c // 60}:{c % 60:02d}, le plus proche du changement de {unit}, "
                        + ("à vérifier" if not shown else
                           f"et {shown} : c'est plutôt {who} "
                           f"qui le compte dans l'autre {unit}"))
            plural = 's' if k > 1 else ''
            out.append(f"{lp} et {lq} : écarts de {names[T]} qui se compensent ({k} but{plural} de plus {where} en {more}, "
                       f"{k} de moins en {less}, même total) : but{plural} compté{plural} dans l'autre {unit} {where} ou au "
                       f"codage ?{near}.")
    return out


def _duplicate_goals_in_period(play, period_of, p, team, extra):
    """P2-2672 (sonde 707 `sonde_deux_fichiers.py --doublon xml2 --chevauchement --chevauchement-variante joueur`) : la feuille
    (ou le tableau d'équipes) de la période compte moins de buts de ``team`` que le codage, qui contient des buts de cette
    équipe codés au même instant (doublon probable, contrôles de cohérence) : « — dont 2 buts codés au même instant (P1 1:45) :
    doublon probable, qui explique cet écart ». "" sinon. Rien n'est retiré."""
    from collections import Counter
    seen = Counter((e.get('periode'), e.get('chrono')) for e in play
                   if period_of(e) == p and e.get('type') == 'tir' and e.get('issue') == 'but' and e.get('equipe') == team
                   and e.get('chrono') is not None)
    groups = [(q, c, n) for (q, c), n in sorted(seen.items(), key=lambda kv: (str(kv[0][0]), -float(kv[0][1]))) if n > 1]
    if not groups:
        return ''
    try:
        items = ', '.join(f"{n} buts codés au même instant (P{int(q)} {int(float(c)) // 60}:{int(float(c)) % 60:02d})"
                          for q, c, n in groups)
    except (TypeError, ValueError):
        return ''
    excess = sum(n - 1 for _, _, n in groups)
    return f" — dont {items} : doublon probable" + (', qui explique cet écart' if excess == extra else '')


def _rejected_goals_in_period(rejected, p, halves, team, gap, names):
    """P2-2670 (sonde 707 `sonde_un_fichier_pause.py --sans-bandeau --q3-codage --feuilles q3 --tableaux ecart --duree 7`) :
    buts de ``team`` rejetés au dernier import dont la période (ou la mi-temps) est ``p``, quand il y en a au plus ``gap``
    (buts manquants au codage) : « — le but de Lille codé P2 7:20, rejeté au dernier import (chrono invalide (période de
    7:00) ; non compté), explique cet écart » ; "" sinon (rien n'est compté ni deviné)."""
    rows = []
    for r in rejected or []:
        if not isinstance(r, dict) or r.get('equipe') != team:
            continue
        try:
            q = int(str(r.get('periode')).strip().lstrip('PpQq'))
        except (TypeError, ValueError):
            continue
        if (((1 if q <= 2 else 2) if q <= 4 else None) if halves else q) == p:
            rows.append((q, str(r.get('chrono') or '').strip(), str(r.get('error') or '').partition(' : ')[2].strip()[:120]))
    if not rows or gap <= 0 or len(rows) > gap:
        return ''
    n = len(rows)
    what = ', '.join(f"P{q}{' ' + c if c else ''}" for q, c, _ in rows)
    whys = sorted({w for _, _, w in rows if w})
    reason = ' ; '.join(whys) + ' ; ' if whys else ''
    who = names.get(team, team)
    head = (f"le but de {who} codé {what}, rejeté au dernier import ({reason}non compté)" if n == 1 else
            f"les {n} buts de {who} codés {what}, rejetés au dernier import ({reason}non comptés)")
    tail = ((' explique cet écart' if n == 1 else ' expliquent cet écart') if n == gap else
            f" {'en explique' if n == 1 else 'en expliquent'} {n} sur {gap}")
    return f" — {head},{tail} (corriger la cause du rejet, ou le recoder)"


def shorten_repeated_end_verdict(period_lines, end_lines):
    """P3-2810 (lacune 720 (1)) : la ligne de la période (P3-2705, « P1 : Granville 2 buts au tableau d'équipes de P1, 1 codé — le
    tableau de score lu par la vidéo en fin de P1 … compte … comme le codage : le tableau d'équipes est plutôt à vérifier ») puis
    la ligne « Fin de P1 : … — le codage compte aussi … jusqu'à P1, comme le tableau lu : le tableau d'équipes est plutôt à
    vérifier (rien n'est corrigé) » (P3-2780) disaient deux fois la même conclusion. Quand la ligne de la période le dit déjà
    (même période, même fichier mis en cause, même raison : le codage), la ligne « Fin de P1 » garde le constat et renvoie à la
    conclusion de la période au lieu de répéter le verdict. Rien d'autre ne change."""
    if not period_lines or not end_lines:
        return list(end_lines or [])
    out = []
    for line in end_lines:
        m = re.match(r"Fin de P(\d) : .* — le codage compte aussi .* jusqu'à P\1, comme le tableau lu : "
                     r"(le tableau d'équipes|la feuille) est plutôt à vérifier \(rien n'est corrigé\)\.$", line or '')
        if m:
            p, doc = m.group(1), m.group(2)
            said = any(str(pl or '').startswith(f'P{p} : ') and f"jusqu'à P{p}" in pl and 'comme le codage' in pl
                       and f'{doc} est plutôt à vérifier' in pl for pl in period_lines)
            if said:
                line = line[:line.rindex(', comme le tableau lu : ')] + (
                    f", comme le tableau lu (même conclusion que pour P{p} ci-dessus ; rien n'est corrigé).")
        out.append(line)
    return out


def period_goal_checks(period_goals, events, names=None, halves=False, doc='feuille', video_end=None, unfilmed_pieces=None,
                       other=None, observations=None, board_side=None, rejected=None):
    """P2-1562 : buts des feuilles par joueuse de CHAQUE période (``period_goal_totals``) comparés aux buts codés de la même période
    (hors tirs au but). Messages : écart d'une période codée (« P1 : Granville 2 buts sur la feuille de P1, 1 codé ») ; périodes
    réglementaires sans aucune action codée : buts de leurs feuilles (« aucun but sur leurs feuilles : les écarts de buts ne viennent
    pas de ces périodes », dit seulement à côté d'un écart d'une période codée, ou « Granville 1 but sur la feuille de P3, non codé »). Rien quand le codage ne contient aucun tir (buts non
    codés : comparaison sans objet), ni quand une période n'a pas de buts lisibles. Rien n'est corrigé.

    P3-1563 : ``halves`` = feuilles de mi-temps (clés 1 / 2 = MT1 / MT2, comparées aux buts codés en P1–P2 / P3–P4).

    P2-1567 : ``doc`` = « tableau » pour le score par période d'un tableau de totaux par équipe importé (mêmes contrôles).

    P3-1642 : ``video_end`` (``video_end_unfilmed`` du diagnostic : période de l'arrêt, ``later_periods``) : une période sans
    action codée qui n'est pas filmée le dit (« P3 non filmée : vidéo arrêtée en P2 ») — ses buts ne peuvent être codés depuis
    la vidéo. Quarts seulement.

    P3-1840 : ``unfilmed_pieces`` (``unfilmed_goal_pieces`` du diagnostic) : une période codée dont la feuille compte plus de buts
    que le codage nomme le morceau absent de la vidéo de cette période où le tableau lu a changé.

    P3-2301 : ``observations`` (lectures du tableau de score) et ``board_side`` (côté du bandeau de l'équipe A, prouvé par les
    noms lus) : un but codé en trop par rapport au fichier que le tableau lu montre à son instant vidéo, dans sa période, le
    dit (le fichier est alors plutôt celui à vérifier).

    P3-1950 : ``other`` = buts par période (ou mi-temps, même découpage) de L'AUTRE fichier importé (tableau d'équipes pour
    les feuilles par joueuse, feuilles par joueuse pour le tableau d'équipes) : une équipe en écart dont l'autre fichier
    compte autant de buts que le codage pour la même période le dit (« le tableau d'équipes de MT1 en compte 2, comme le
    codage ») — l'écart vient alors plutôt du fichier contrôlé. Valeur absente : rien n'est dit. Rien n'est corrigé.

    P2-2670 : ``rejected`` (champs bruts période / chrono / équipe / erreur des buts rejetés au dernier import,
    ``match_stats_routes._rejected_goal_rows``) : une équipe à qui il manque des buts dans une période codée où elle a des buts
    rejetés (au plus autant que l'écart) le dit (« le but de Lille codé P2 7:20, rejeté au dernier import (…), explique cet
    écart »). Rien n'est compté."""
    from analytics.events import SHOOTOUT
    names = names or {'A': 'Équipe A', 'B': 'Équipe B'}
    if not period_goals or not events:
        return []
    play = [e for e in events if e.get('situation') != SHOOTOUT]
    if not any(e.get('type') == 'tir' for e in play):
        return []
    def _p(e):
        try:
            p = int(e.get('periode'))
        except (TypeError, ValueError):
            return None
        return ((1 if p <= 2 else 2) if p <= 4 else None) if halves else p
    coded_periods = {_p(e) for e in play}
    team = doc == 'tableau'
    unit = 'mi-temps' if halves else 'période'  # P3-1571 : « feuille de la mi-temps », pas « de la période »
    on = "au tableau d'équipes de" if team else 'sur la feuille de'
    nb = lambda n: f"{n} but{'s' if n > 1 else ''}"  # noqa: E731
    out, silent, uncoded, gaps = [], [], [], {}
    for p in sorted(period_goals):
        label = f'MT{p}' if halves else _PERIOD_NAMES.get(p, f'P{p}')
        sheet = period_goals[p]
        if p in coded_periods:
            coded = {T: sum(1 for e in play if _p(e) == p and e.get('type') == 'tir' and e.get('issue') == 'but'
                            and e.get('equipe') == T) for T in ('A', 'B')}
            gaps[p] = {T: sheet[T] - coded[T] for T in ('A', 'B') if isinstance(sheet.get(T), int)}
            diffs = [f"{names[T]} {nb(sheet[T])} {on} {label}, {coded[T]} codé{'s' if coded[T] > 1 else ''}"
                     + _other_file_agrees(other, p, T, coded[T], label, team,
                                          duplicate=bool(isinstance(sheet.get(T), int) and sheet[T] < coded[T]
                                                         and _duplicate_goals_in_period(play, _p, p, T, coded[T] - sheet[T])))
                     + ((_rejected_goals_in_period(rejected, p, halves, T, sheet[T] - coded[T], names)  # P2-2670
                         or _board_end_confirms_coding(gaps, play, _p, p, T, observations,
                                                       board_side or (video_end or {}).get('a_side'), halves, team))
                        if isinstance(sheet.get(T), int) and sheet[T] > coded[T] else '')
                     + (_coded_goals_on_board(play, _p, p, T, observations, board_side or (video_end or {}).get('a_side'))
                        + _duplicate_goals_in_period(play, _p, p, T, coded[T] - sheet[T])  # P2-2672
                        if isinstance(sheet.get(T), int) and sheet[T] < coded[T] else '')  # P3-2301
                     for T in ('A', 'B') if sheet.get(T) is not None and sheet[T] != coded[T]]
            if diffs:
                more = any(sheet.get(T) is not None and sheet[T] > coded[T] for T in ('A', 'B'))
                end_txt = ((_coded_period_unfilmed_pieces(unfilmed_pieces, p, halves,  # P3-1840 ; P3-2081
                                                          {T for T in ('A', 'B') if isinstance(sheet.get(T), int)
                                                           and sheet[T] > coded[T]}, (video_end or {}).get('a_side'),
                                                          play)  # P3-2111
                            + _coded_period_end_unfilmed(video_end, p, halves, label, _sheet_upto(period_goals, p),
                                                         {T for T in ('A', 'B') if isinstance(sheet.get(T), int)
                                                          and sheet[T] > coded[T]}))  # P3-2000
                           if more else '')
                out.append(f"{label} : " + ' ; '.join(diffs) + ((f' (tableau de la {unit} comparé aux buts codés de cette {unit}' if team else
                                                    f' (feuille de la {unit} comparée aux buts codés de cette {unit}') + end_txt + ').'))
        elif p <= (2 if halves else 4):
            if all(sheet.get(T) == 0 for T in ('A', 'B')):
                silent.append(label)
            elif any(sheet.get(T) for T in ('A', 'B')):
                why = f'aucune action codée dans cette {unit}'
                try:
                    if not halves and video_end and p in {int(q) for q in video_end.get('later_periods') or []}:
                        waiting = _waiting_parts_txt(video_end)
                        why += (f" : {label} non filmée (dans aucun lien du match), captures arrêtées en "
                                f"P{int(video_end['period'])}, {waiting}"
                                if waiting and _later_beyond_links(video_end) else  # P3-2274
                                f" : {label} pas encore mesurée, captures arrêtées en P{int(video_end['period'])}, {waiting}"
                                if waiting else  # P3-1661 : captures du lien YouTube en attente
                                f" : {label} non filmée, vidéo arrêtée en P{int(video_end['period'])}")  # P3-1642
                except (TypeError, ValueError, KeyError, AttributeError):
                    pass
                uncoded.append(f"{label} : " + ' ; '.join(f"{names[T]} {nb(sheet[T])} {on} {label}"
                                                          + (_rejected_goals_in_period(rejected, p, halves, T, sheet[T], names)
                                                             if isinstance(sheet.get(T), int) else '')  # P2-2670
                                                          for T in ('A', 'B') if sheet.get(T)) + f', non codé(s) ({why}).')
    comp = _compensating_period_gaps(gaps, play, _p, names, halves, team, observations,  # P3-1961
                                     board_side or (video_end or {}).get('a_side'))  # P3-2301
    out = _shorten_repeated_board_end(out, comp, gaps, play, _p, observations,
                                      board_side or (video_end or {}).get('a_side'), halves) + comp  # P3-2731
    if silent and out:  # seulement pour situer un écart (sinon rien à expliquer)
        out.append(f"{', '.join(silent)} sans action codée : aucun but "
                   + (('à son tableau' if len(silent) < 2 else 'à leurs tableaux') if team else ('sur sa feuille' if len(silent) < 2 else 'sur leurs feuilles'))
                   + f" de {unit} (les écarts de buts ne viennent pas de "
                   + (f'cette {unit}' if len(silent) < 2 else ('ces mi-temps' if halves else 'ces périodes')) + ').')
    return out + uncoded


def to_csv(rows):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=['equipe', 'joueur', 'nom'] + ROW_STATS, extrasaction='ignore', lineterminator='\n')
    w.writeheader()
    for r in rows:
        w.writerow({k: (f"{r[k]:+d}" if k in SIGNED and k in r else r.get(k, '')) for k in ['equipe', 'joueur', 'nom'] + ROW_STATS})
    return buf.getvalue()


def from_csv(text):
    rows, _ = parse_files([('feuille', text or '')])
    return rows


def team_totals(rows):
    """{équipe: {stat: total}} pour les seules colonnes renseignées (absent ≠ zéro)."""
    out = {}
    for T in ('A', 'B'):
        mine = [r for r in rows if r['equipe'] == T]
        out[T] = {s: sum(r[s] for r in mine if s in r) for s in STATS if any(s in r for r in mine)}
    return out


def compare_with_coding(rows, events, names=None):
    """Écarts par joueuse entre la feuille de totaux et le codage (hors tirs au but) : buts, exclusions, et — quand le
    codage les attribue dans l'équipe — tirs, passes décisives, arrêts, exclusions provoquées, penalties concédés."""
    names = names or {'A': 'Équipe A', 'B': 'Équipe B'}
    if not rows or not events:
        return []
    compared = ('buts', 'tirs', 'exclusions', 'passes_dec', 'arrets', 'excl_provoquees', 'penalties_concedes',
                'penalties_obtenus', 'tirs_cadres', 'buts_encaisses', 'fautes_ord', 'duels', 'duels_gagnes', 'relances',
                'relances_reussies', 'passes_tot', 'passes_reussies')
    other = {'A': 'B', 'B': 'A'}
    coded = {}
    # P1-247 : une équipe sans AUCUNE action codée (codage de sa seule équipe, P1-245) n'est pas comparée sur ses propres
    # actions : « 9 buts sur la feuille, 0 dans le codage » pour chacune de ses joueuses désignait un codage absent, pas
    # des erreurs (restent comparés : exclusions / penalties provoqués et arrêts, lus sur les actions adverses). De même,
    # buts / exclusions (comparés « toujours ») ne le sont que si le codage contient ce type d'action (feuille de
    # fautes seule : aucun tir -> buts non codés, P1-244 ; buts seuls : exclusions non codées).
    coded_teams = {e['equipe'] for e in events}
    coded_types = {e['type'] for e in events}
    always_types = {'buts': 'tir', 'exclusions': 'exclusion'}
    always = tuple(st for st in ('buts', 'exclusions') if always_types[st] in coded_types)

    def slot(team, player):
        return coded.setdefault((team, player), dict.fromkeys(compared, 0))

    # P2-58 : une statistique n'est comparée pour une équipe que si le codage l'attribue à des joueuses de cette
    # équipe au moins une fois (sinon « non codé », jamais « 0 dans le codage »).
    attributed = {s: set() for s in compared}
    for e in events:
        T = e['equipe']
        if e['type'] == 'tir':
            if e.get('joueur'):
                attributed['tirs'].add(T)
                attributed['tirs_cadres'].add(T)  # P2-494 : cadré = but ou arrêt (même définition que le rapport)
            if e['issue'] == 'but' and e.get('joueur2') and e.get('situation') != 'penalty':  # P1-130
                slot(T, e['joueur2'])['passes_dec'] += 1
                attributed['passes_dec'].add(T)
            if e.get('gardienne') and e['issue'] in ('but', 'arret'):
                attributed['arrets'].add(other[T])
                if e['issue'] == 'arret':
                    slot(other[T], e['gardienne'])['arrets'] += 1
                else:
                    slot(other[T], e['gardienne'])['buts_encaisses'] += 1
        elif e['type'] in ('exclusion', 'penalty_concede'):
            if e.get('joueur2'):
                # P1-78 : penalty provoqué compté à part ; ajouté aux exclusions provoquées seulement pour une feuille
                # sans colonne « penalties obtenus » (feuille qui les regroupe), voir plus bas.
                key = 'penalties_obtenus' if e['type'] == 'penalty_concede' else 'excl_provoquees'
                slot(other[T], e['joueur2'])[key] += 1
                attributed[key].add(other[T])
                attributed['excl_provoquees'].add(other[T])
            if e['type'] == 'penalty_concede' and e.get('joueur'):
                attributed['penalties_concedes'].add(T)
        elif e['type'] == 'faute' and e.get('joueur'):
            attributed['fautes_ord'].add(T)  # P2-498 : fautes ordinaires comparées seulement si le codage nomme la fautive
        elif e['type'] == 'duel' and e.get('joueur'):
            attributed['duels'].add(T)  # P2-501 : duels comparés seulement si le codage nomme la joueuse du duel
            attributed['duels_gagnes'].add(T)
        elif e['type'] == 'relance' and e.get('joueur'):
            attributed['relances'].add(T)  # P2-502
            attributed['relances_reussies'].add(T)
        elif e['type'] == 'passe' and e.get('joueur'):
            attributed['passes_tot'].add(T)  # P2-503 : passes comparées seulement si le codage nomme la passeuse
            attributed['passes_reussies'].add(T)  # passes reçues non comparées : receveuse rarement codée à chaque passe
        if not e.get('joueur'):
            continue
        c = slot(T, e['joueur'])
        if e['type'] == 'tir':
            c['tirs'] += 1
            c['buts'] += e['issue'] == 'but'
            c['tirs_cadres'] += e['issue'] in ('but', 'arret')
        elif e['type'] == 'exclusion':
            c['exclusions'] += 1
        elif e['type'] == 'penalty_concede':
            c['penalties_concedes'] += 1
        elif e['type'] == 'faute':
            c['fautes_ord'] += 1
        elif e['type'] == 'duel':
            c['duels'] += 1
            c['duels_gagnes'] += e['issue'] == 'gagne'
        elif e['type'] == 'relance':
            c['relances'] += 1
            c['relances_reussies'] += e['issue'] == 'reussie'
        elif e['type'] == 'passe':
            c['passes_tot'] += 1
            c['passes_reussies'] += e['issue'] == 'reussie'
    # P1-252 : équipe sans AUCUN tir manqué codé (feuille de buteuses, P1-243 / P1-251) : ses tirs et les arrêts de la
    # gardienne adverse ne sont pas codés -> pas de comparaison (avant : « 5 tirs sur la feuille, 2 dans le codage » et
    # « 6 arrêts sur la feuille, 0 dans le codage » pour chaque joueuse, des écarts inventés par un codage partiel).
    # Seuil GOALS_ONLY_TEAM_MIN (même que P1-251) : un ou deux buts seuls restent comparés (codage de quelques actions).
    from analytics.events import GOALS_ONLY_TEAM_MIN, _goals_only_team
    coded_shots = [e for e in events if e['type'] == 'tir']
    misses = {T: (any(e['equipe'] == T and e['issue'] != 'but' for e in coded_shots)
                  or sum(e['equipe'] == T for e in coded_shots) < GOALS_ONLY_TEAM_MIN)
              and not _goals_only_team(coded_shots, T) for T in ('A', 'B')}  # P1-276 : même règle que le rapport
    for T in ('A', 'B'):
        if not misses[T]:
            attributed['tirs'].discard(T)
            attributed['tirs_cadres'].discard(T)
            attributed['arrets'].discard(other[T])
    # P2-494 : buts encaissés par gardienne comparés seulement si TOUS les buts adverses codés nomment la gardienne
    # (sinon un but sans gardienne notée ferait signaler « 3 buts encaissés sur la feuille, 2 dans le codage »).
    for T in ('A', 'B'):
        if T not in attributed['arrets'] or any(e['equipe'] == other[T] and e['issue'] == 'but' and not e.get('gardienne')
                                                for e in coded_shots):
            continue
        attributed['buts_encaisses'].add(T)
    out = []
    for T in ('A', 'B'):
        mine = [r for r in rows if r['equipe'] == T]
        if not any('buts' in r for r in mine) or 'buts' not in always or T not in coded_teams:
            continue  # colonne « buts » absente pour cette équipe (ou aucun tir codé) : non mesuré, pas zéro
        box_goals = sum(r.get('buts', 0) for r in mine)
        coded_goals = sum(1 for e in events if e['equipe'] == T and e['type'] == 'tir' and e['issue'] == 'but')
        if box_goals != coded_goals:
            out.append(f"{names[T]} : {_nb(box_goals, 'buts')} sur la feuille importée, {coded_goals} dans le codage.")
    # Buts et exclusions : toujours comparés (comportement historique, sauf type jamais codé : P1-247). Les autres colonnes : seulement si le
    # codage les attribue dans cette équipe (tirs avec tireuse, buts avec passeuse, tirs cadrés avec gardienne…).
    # P1-59 : événements codés SANS joueuse (but sans tireuse, exclusion sans fautive) — l'écart par joueuse peut en
    # venir ; on le dit au lieu de laisser croire que l'action manque au codage.
    unattributed = {}
    for e in events:
        if not e.get('joueur'):
            stat = {'tir': 'tirs', 'exclusion': 'exclusions', 'penalty_concede': 'penalties_concedes'}.get(e['type'])
            if stat:
                unattributed[(e['equipe'], stat)] = unattributed.get((e['equipe'], stat), 0) + 1
                if e['type'] == 'tir' and e['issue'] == 'but':
                    unattributed[(e['equipe'], 'buts')] = unattributed.get((e['equipe'], 'buts'), 0) + 1
    # P2-59 : totaux d'équipe tirs / exclusions quand l'équipe a de telles actions codées SANS joueuse (l'écart par
    # joueuse ne suffit plus) ; seulement si la colonne est renseignée pour TOUTES ses joueuses (sinon total partiel).
    for T in ('A', 'B'):
        mine = [r for r in rows if r['equipe'] == T]
        for stat, etype in (('tirs', 'tir'), ('exclusions', 'exclusion')):
            if not unattributed.get((T, stat)) or not mine or not all(stat in r for r in mine) or (stat == 'tirs' and not misses[T]):
                continue
            box_total = sum(r[stat] for r in mine)
            coded_total = sum(1 for e in events if e['equipe'] == T and e['type'] == etype)
            if box_total != coded_total:
                out.append(f"{names[T]} : {_nb(box_total, stat)} sur la feuille importée, {coded_total} dans le codage.")
    # P2-112 : buts par situation (supériorité, penalty, contre-attaque) de la feuille comparés au codage, au total
    # d'équipe. Seulement si le codage saisit des situations pour cette équipe (au moins une action hors « jeu placé » ;
    # sinon tout tombe en « jeu placé » par défaut et l'écart serait inventé). Case vide = non lue : un total de feuille INFÉRIEUR au codage n'est signalé que si la
    # colonne est renseignée pour toutes les joueuses de l'équipe (sinon total partiel).
    coded_sit = {'sup': 'superiorite', 'pen': 'penalty', 'ca': 'contre_attaque'}
    for T in ('A', 'B'):
        mine = [r for r in rows if r['equipe'] == T]
        if not any(e['equipe'] == T and e.get('situation', 'jeu_place') not in ('jeu_place', 'non_codee') for e in events):
            continue
        # Tirs par situation : seulement si le codage contient aussi des tirs non marqués pour l'équipe (sinon il ne
        # code que les buts et tout écart de tirs serait inventé).
        shots_coded = any(e['equipe'] == T and e['type'] == 'tir' and e['issue'] != 'but' for e in events)
        for sit, coded_name in coded_sit.items():
            for stat, goals_only in (('buts', True), ('tirs', False)):
                if not goals_only and not shots_coded:
                    continue
                key = f'{stat}_{sit}'
                filled = [r for r in mine if key in r]
                if not filled:
                    continue
                box_total = sum(r[key] for r in filled)
                coded_total = sum(1 for e in events if e['equipe'] == T and e['type'] == 'tir'
                                  and (e['issue'] == 'but' or not goals_only) and e.get('situation') == coded_name)
                if goals_only and sit in ('sup', 'ca'):
                    # P1-158 : même règle que le rapport (P1-76 / P1-154) — buts de la situation comptés aussi sur les
                    # possessions de cette situation terminées par un but, période par période, plafonnés par les buts
                    # marqués ; avant, un codage portant la situation sur la seule possession signalait un faux écart.
                    from analytics.advanced import per_period_max
                    team_goals = [e for e in events if e['equipe'] == T and e['type'] == 'tir' and e['issue'] == 'but']
                    coded_total = per_period_max(
                        [e for e in team_goals if e.get('situation') == coded_name],
                        [e for e in events if e['equipe'] == T and e['type'] == 'possession' and e['issue'] == 'but'
                         and e.get('situation') == coded_name],
                        cap=Counter(e['periode'] for e in team_goals))
                if box_total > coded_total or (box_total < coded_total and len(filled) == len(mine)):
                    out.append(f"{names[T]} : {_nb(box_total, stat)} en {_SITUATION_NAMES[sit]} sur la feuille importée, "
                               f"{coded_total} dans le codage.")
    has_pen_col = {T: any('penalties_obtenus' in r for r in rows if r['equipe'] == T) for T in ('A', 'B')}
    by_name = _coded_keys_by_name(events, coded)
    for r in rows:
        keys = _coded_keys_for_row(r, coded, by_name)
        if keys is None:
            continue  # nom porté par plusieurs bonnets codés : rien n'est deviné
        c = dict.fromkeys(compared, 0)
        for k in keys:
            for stat in compared:
                c[stat] += coded[k][stat]
        if not has_pen_col[r['equipe']]:
            # Feuille sans colonne « penalties obtenus » : ses exclusions provoquées regroupent exclusions ET penalties
            # provoqués (convention historique du codage) ; avec la colonne, chacun est comparé séparément (P1-78 : un
            # penalty provoqué faisait signaler un faux écart d'exclusions provoquées sur une feuille officielle).
            c['excl_provoquees'] += c['penalties_obtenus']
        for stat in compared:
            if (stat not in always or r['equipe'] not in coded_teams) and r['equipe'] not in attributed[stat]:
                continue
            if stat in r and r[stat] != c[stat]:
                label = stat if stat in ('buts', 'tirs', 'exclusions') else LABELS[stat].lower()
                n = unattributed.get((r['equipe'], stat), 0)
                coded_word = 'codé' + ('e' if stat == 'exclusions' else '') + ('s' if n > 1 else '')
                note = f" ({_nb(n, label)} de l'équipe {coded_word} sans joueuse)" if n and r[stat] > c[stat] else ''
                out.append(f"{names[r['equipe']]} {cap_ref(r['joueur'])} : {_nb(r[stat], label)} sur la feuille, {c[stat]} dans le codage{note}.")
    # P2-1216 : un ou deux buts seuls d'une équipe (sous le seuil P1-252) restent comparés en tirs, mais le rapport dit ses tirs
    # « non mesurés » (aucun tir manqué codé) : l'écart de tirs en vient probablement — dit une fois, après les écarts.
    if not any(e['issue'] != 'but' for e in coded_shots):
        teams = [T for T in ('A', 'B') if T in attributed['tirs'] and any(m.startswith(f"{names[T]} ") and ' tirs sur la feuille' in m
                                                                          for m in out)]
        if teams:
            out = out[:29] + ["Tirs : seuls des buts sont codés (" + ", ".join(names[T] for T in teams)
                              + ") — tirs manqués non codés, d'où probablement les écarts de tirs ci-dessus."]
    return out[:30]


def _is_cap(player):
    return any(ch.isdecimal() for ch in str(player or ''))


def _coded_keys_by_name(events, coded):
    """P2-467 : (équipe, nom normalisé) -> joueuses du codage (clés de ``coded``) : une joueuse codée par son NOM seul
    (journal sans bonnet, P1-153 / P2-464) et une joueuse codée par bonnet + nom (colonnes nom / nom_gardienne /
    nom_joueur2)."""
    from analytics.app_bridge import person_key
    other = {'A': 'B', 'B': 'A'}
    out = {}
    for (T, player) in coded:
        if not _is_cap(player):
            out.setdefault((T, person_key(player)), set()).add((T, player))
    for e in events:
        T = e.get('equipe')
        for field, name_field, team in (('joueur', 'nom', T), ('joueur2', 'nom_joueur2', other.get(T)),
                                        ('gardienne', 'nom_gardienne', other.get(T))):
            player, name = e.get(field), (e.get(name_field) or '').strip()
            if field == 'joueur2' and e.get('type') in ('tir', 'passe'):
                team = T  # passeuse : même équipe que la tireuse ; receveuse d'une passe aussi (P2-1080)
            if player and name and _is_cap(player) and (team, player) in coded:
                out.setdefault((team, person_key(name)), set()).add((team, player))
    return out


def _coded_keys_for_row(r, coded, by_name):
    """Joueuses du codage correspondant à une ligne de feuille : même bonnet (ou même nom écrit à la place du bonnet),
    plus la même joueuse codée par son nom. Avant (P2-467), une feuille bonnet + nom comparée à un journal codé par
    noms seuls (ou l'inverse) signalait « 1 but sur la feuille, 0 dans le codage » pour chaque joueuse. Nom porté par
    plusieurs bonnets codés différents de celui de la ligne : None (comparaison sautée, jamais devinée)."""
    from analytics.app_bridge import person_key
    T = r['equipe']
    keys = {(T, r['joueur'])} & set(coded)
    if r.get('nom'):
        found = by_name.get((T, person_key(r['nom'])), set())
        caps = {k for k in found if _is_cap(k[1])}
        if _is_cap(r['joueur']):
            if caps - {(T, r['joueur'])}:
                return None if not keys else keys  # le codage donne ce nom à un AUTRE bonnet : pas de rapprochement
            keys |= found
        else:
            if len(caps) > 1:
                return None
            keys |= found
    return keys


def minutes_checks(rows, names=None, period_s=480, overtime_s=None):
    """Temps de jeu impossibles sur la feuille (P2-84) : plus que la durée maximale du match pour une joueuse (4 périodes
    + 2 prolongations, 3 min par défaut), ou total d'équipe au-delà de 7 joueuses en jeu sur cette durée (secondes
    saisies comme des minutes, colonne décalée…). Signalé « à vérifier », jamais corrigé."""
    names = names or {'A': 'Équipe A', 'B': 'Équipe B'}
    cap = (4 * (period_s or 480) + 2 * (overtime_s or 180)) / 60
    fmt = lambda v: f'{v:g}' if float(v) == int(v) else fmt_minutes(v)  # entier ou mm:ss : jamais de point
    out = [f"{names[r['equipe']]} {cap_ref(r['joueur'])} : {fmt(r['minutes'])} min de jeu sur la feuille, plus que la durée "
           f"maximale du match ({fmt(cap)} min, prolongations comprises) — à vérifier."
           for r in rows if r.get('minutes') is not None and r['minutes'] > cap + 0.01]
    for T in ('A', 'B'):
        total = sum(r['minutes'] for r in rows if r['equipe'] == T and r.get('minutes') is not None)
        if total > 7 * cap + 0.01:
            out.append(f"{names[T]} : {fmt(round(total, 2))} min de jeu au total sur la feuille, plus que 7 joueuses en jeu "
                       f"pendant tout le match ({fmt(7 * cap)} min) — à vérifier.")
    return out

def foul_checks(rows, names):
    """P1-1415 : plus de 3 fautes personnelles pour une joueuse sur la feuille (la 3e l'exclut pour le reste du match) :
    impossible, signalé « à vérifier », jamais corrigé. Fautes = colonne « fautes personnelles » si donnée, sinon exclusions
    commises + penalties concédés (colonnes données). Avant : « 4 exclusions » affiché sans un mot (colonne d'exclusions
    PROVOQUÉES lue comme commises ? colonne décalée ?), « 5 » fautes perso. seulement marqué ⛔ comme une 3e faute."""
    out = []
    for r in rows:
        if 'fautes_perso' in r:
            n, what = r['fautes_perso'], 'fautes personnelles'
        else:
            parts = [(r[k], lab) for k, lab in (('exclusions', 'exclusions commises'), ('penalties_concedes', 'penalties concédés'))
                     if k in r]
            if not parts:
                continue
            n = sum(v for v, _ in parts)
            what = ' + '.join(lab for _, lab in parts)
        if isinstance(n, (int, float)) and n > 3:
            out.append(f"{names[r['equipe']]} {cap_ref(r['joueur'])} : {n:g} {what} sur la feuille, plus que les 3 fautes "
                       f"personnelles possibles (la 3e exclut pour le reste du match) — à vérifier (exclusions provoquées ? "
                       f"colonne décalée ?).")
    return out


def situation_sum_checks(rows, names):
    """P2-1421 : buts (ou tirs) en supériorité + sur penalty + en contre-attaque d'une joueuse > ses buts (tirs) au total :
    chaque but n'a qu'une situation (catégories World Aquatics exclusives), signalé « à vérifier », jamais corrigé. Avant :
    seule une situation SEULE plus grande que le total était refusée ; « 1 + 1 + 1 pour 2 buts » passait sans un mot."""
    out = []
    for r in rows:
        for kind, total, what in (('buts', 'buts', 'buts'), ('tirs', 'tirs', 'tirs')):
            parts = [(r[f'{kind}_{k}'], _SITUATION_NAMES[k]) for k in ('sup', 'pen', 'ca') if f'{kind}_{k}' in r]
            if len(parts) < 2 or total not in r:
                continue
            n = sum(v for v, _ in parts)
            if n > r[total]:
                detail = ' + '.join(f"{v:g} en {lab}" for v, lab in parts)
                out.append(f"{names[r['equipe']]} {cap_ref(r['joueur'])} : {what} {detail} = {n:g}, plus que ses {r[total]:g} {what} "
                           f"au total (une seule situation par {what[:-1]}) — à vérifier (colonnes décalées ?).")
    return out


def cap_checks(rows, names):
    """P2-1416 : bonnet hors 1–14 sur une ligne de la feuille de totaux (« 0 », « 21 », « 15 ») : signalé « à vérifier »
    comme pour le codage (consistency, contrôle 2), jamais corrigé ni retiré. Avant : accepté sans un mot (chiffres d'une
    autre colonne lus comme bonnet, ligne de staff…). 15 : 3e gardienne de certains tournois à 15 joueuses, dit tel quel."""
    bad = {}
    for r in rows:
        cap = str(r.get('joueur') or '').strip()
        if cap.isdecimal() and not 1 <= int(cap) <= 14:
            bad.setdefault(r['equipe'], []).append(int(cap))
    out = []
    for T in ('A', 'B'):
        caps = sorted(set(bad.get(T, [])))
        if caps:
            out.append(f"{names[T]} : {_nb_caps(caps)} sur la feuille, hors 1–14 — à vérifier (numéro mal saisi ? autre colonne ?)"
                       + (" ; le 15 n'existe que pour une 3e gardienne, dans certains tournois" if 15 in caps else '') + '.')
    return out


KEEPER_CAPS = ('1', '13', '15')  # bonnets réglementaires des gardiennes (World Aquatics : 1 et 13 ; 15 en 15 joueuses)


def keeper_checks(rows, names):
    """P2-1430 : arrêts / buts encaissés (colonnes de gardienne) sur une joueuse de CHAMP (bonnet 2–12 ou 14) : signalé
    « à vérifier », jamais corrigé ni retiré. Avant : la joueuse apparaissait sans un mot dans le tableau des gardiennes et
    ses arrêts comptaient dans le % d'arrêts de l'équipe (colonne décalée ? contres saisis en « arrêts » ?). Seulement si
    c'est sûr : l'équipe a aussi une gardienne au bonnet réglementaire (1 / 13 / 15) avec des arrêts ou buts encaissés,
    ou au moins 3 joueuses de champ en ont (plus que les gardiennes d'une feuille). Sinon (1 ou 2 bonnets non
    réglementaires, aucune gardienne 1 / 13) : numérotation propre à la compétition possible, rien n'est dit."""
    out = []
    for T in ('A', 'B'):
        mine = [r for r in rows if r.get('equipe') == T]
        def _keeps(r):
            return any(isinstance(r.get(k), (int, float)) and r[k] > 0 for k in ('arrets', 'buts_encaisses'))
        caps = lambda r: str(r.get('joueur') or '').strip()
        field = [r for r in mine if _keeps(r) and caps(r).isdecimal() and 1 <= int(caps(r)) <= 14 and caps(r) not in KEEPER_CAPS]
        regular = any(_keeps(r) and caps(r) in KEEPER_CAPS for r in mine)
        if field and (regular or len(field) >= 3):
            detail = ', '.join(f"{cap_ref(caps(r))} ({' / '.join(_nb(int(r[k]) if float(r[k]).is_integer() else r[k], lab) for k, lab in (('arrets', 'arrêts'), ('buts_encaisses', 'buts encaissés')) if isinstance(r.get(k), (int, float)) and r[k] > 0)})"
                               for r in field)
            out.append(f"{names[T]} : arrêts / buts encaissés de gardienne sur {_pl_word(len(field), 'une joueuse', 'des joueuses')} de champ "
                       f"({detail}) — les gardiennes portent les bonnets 1 et 13 : à vérifier (colonne décalée ? contres saisis en "
                       f"« arrêts » ?) ; comptés dans le % d'arrêts de l'équipe.")
    return out


def _pl_word(n, one, many):
    return one if n < 2 else many


def team_cross_checks(rows, names, goals=None, periods=4):
    """P1-1418 : contrôles croisés d'ÉQUIPE d'une feuille de totaux, signalés « à vérifier », jamais corrigés. Avant : acceptés
    sans un mot (« aucune incohérence ») :
    - passes décisives d'une équipe > ses buts (chaque passe décisive mène à un but de l'équipe) — buts complets requis
      (toutes ses lignes, ou ``goals`` complétés par un tableau d'équipes) ;
    - exclusions provoquées par une équipe > exclusions commises par l'adversaire (toutes ses lignes les donnent) ;
    - penalties obtenus par une équipe > penalties concédés par l'adversaire (toutes ses lignes les donnent) ;
    - sprints gagnés des deux équipes > un par période (``periods`` : 4, ou plus si des prolongations sont codées).
    Le côté gauche peut être partiel (une somme partielle déjà trop grande reste impossible) ; le côté droit doit être complet.
    Le sens inverse (moins d'exclusions provoquées que commises) n'est jamais signalé : exclusion non attribuée à une joueuse."""
    out = []
    tot = team_totals(rows)
    complete = lambda T, k: any(r['equipe'] == T for r in rows) and all(k in r for r in rows if r['equipe'] == T)
    for T, O in (('A', 'B'), ('B', 'A')):
        own = goals.get(T) if goals and goals.get(T) is not None else (tot[T]['buts'] if complete(T, 'buts') else None)
        if 'passes_dec' in tot[T] and own is not None and tot[T]['passes_dec'] > own:
            out.append(f"{names[T]} : {tot[T]['passes_dec']} passes décisives pour {_nb(own, 'buts')} de l'équipe sur la feuille "
                       f"(chaque passe décisive mène à un but) — à vérifier (colonne de passes décalée ? passes réussies ?).")
        for left, right, what_l, what_r in (('excl_provoquees', 'exclusions', 'exclusions provoquées', 'exclusions commises'),
                                            ('penalties_obtenus', 'penalties_concedes', 'penalties obtenus', 'penalties concédés')):
            if left in tot[T] and complete(O, right) and tot[T][left] > tot[O][right]:
                n = tot[O][right]
                what_r = what_r if n >= 2 else what_r.replace('penalties', 'penalty').replace('exclusions', 'exclusion').rstrip('s')
                out.append(f"{names[T]} : {tot[T][left]} {what_l} pour {n} {what_r} par {names[O]} "
                           f"sur la feuille — à vérifier (colonnes inversées ? lignes adverses incomplètes ?).")
        out.extend(_situation_cross_checks(T, O, tot, names, lambda k: complete(O, k)))
    sprints = sum(tot[T].get('sprints', 0) for T in ('A', 'B'))
    if sprints > periods:
        out.append(f"{_nb(sprints, 'sprints')} gagnés au total sur la feuille, plus que les {periods} périodes "
                   f"(un sprint par période) — à vérifier"
                   + (" (prolongations : un sprint par période de prolongation)" if periods == 4 else '') + '.')
    return out


def _situation_cross_checks(T, O, tot, names, complete):
    """P1-1420 : penalties tirés (sinon buts sur penalty) par ``T`` > penalties concédés par ``O`` (chaque penalty tiré suit une
    faute de penalty adverse ; hors séance de tirs au but), et buts en supériorité de ``T`` > exclusions commises par ``O``
    (un but met fin à l'exclusion, sauf brutalité : 4 min). Côté droit complet requis ; signalé « à vérifier », jamais corrigé."""
    out = []
    pen = 'tirs_pen' if 'tirs_pen' in tot[T] else ('buts_pen' if 'buts_pen' in tot[T] else None)
    if pen and complete('penalties_concedes') and tot[T][pen] > tot[O]['penalties_concedes']:
        n = tot[O]['penalties_concedes']
        what = 'penalties tirés' if pen == 'tirs_pen' else 'buts sur penalty'
        out.append(f"{names[T]} : {tot[T][pen]} {what} pour {n} {'penalties concédés' if n >= 2 else 'penalty concédé'} par "
                   f"{names[O]} sur la feuille (chaque penalty suit une faute adverse) — à vérifier (séance de tirs au but "
                   f"comptée ? colonnes décalées ?).")
    if 'buts_sup' in tot[T] and complete('exclusions') and tot[T]['buts_sup'] > tot[O]['exclusions']:
        n = tot[O]['exclusions']
        out.append(f"{names[T]} : {tot[T]['buts_sup']} buts en supériorité pour {n} {'exclusions commises' if n >= 2 else 'exclusion commise'} "
                   f"par {names[O]} sur la feuille (un but met fin à l'exclusion, sauf brutalité) — à vérifier.")
    return out


def _nb_caps(caps):
    refs = ', '.join(cap_ref(str(c)) for c in caps)
    return f"bonnet{'s' if len(caps) > 1 else ''} {refs}"


def conceded_checks(rows, names):
    """P2-494 : buts encaissés des gardiennes d'une équipe (somme de ses lignes) comparés aux buts de l'adversaire, seulement
    si TOUTES les lignes adverses donnent les buts. Écart = « à vérifier » (but dans le but vide, gardienne non notée,
    erreur de saisie) ; rien n'est corrigé. Tirs cadrés de l'adversaire < arrêts + buts encaissés : signalé aussi."""
    out = []
    tot = team_totals(rows)
    for T, O in (('A', 'B'), ('B', 'A')):
        theirs = [r for r in rows if r['equipe'] == O]
        out.extend(_saves_over_shots(T, O, tot, theirs, names))
        if 'buts_encaisses' not in tot[T]:
            continue
        if theirs and all('buts' in r for r in theirs) and tot[T]['buts_encaisses'] != tot[O]['buts']:
            # P3-2422 : piste selon le sens de l'écart — plus de buts encaissés que de buts adverses est impossible (chaque but
            # encaissé est un but de l'adversaire) ; « but dans le but vide ? » n'explique que l'écart inverse.
            hint = ("but dans le but vide ? gardienne non notée ?" if tot[T]['buts_encaisses'] < tot[O]['buts']
                    else f"impossible : chaque but encaissé est un but de {names[O]} — buteuse non notée ? buts encaissés mal reportés ?")
            out.append(f"{names[T]} : buts encaissés par les gardiennes {tot[T]['buts_encaisses']}, buts de {names[O]} "
                       f"{tot[O]['buts']} sur la feuille — à vérifier ({hint}).")
        if 'arrets' in tot[T] and theirs and all('tirs_cadres' in r for r in theirs) \
                and tot[T]['arrets'] + tot[T]['buts_encaisses'] > tot[O]['tirs_cadres']:
            out.append(f"{names[T]} : {tot[T]['arrets']} arrêts + {tot[T]['buts_encaisses']} buts encaissés pour "
                       f"{tot[O]['tirs_cadres']} tirs cadrés de {names[O]} sur la feuille — à vérifier.")
    return out


def _saves_over_shots(T, O, tot, theirs, names):
    """P1-1414 : arrêts des gardiennes de ``T`` + buts subis > TOUS les tirs de ``O`` sur la feuille (chaque arrêt et chaque but
    est un tir) : impossible, signalé « à vérifier », jamais corrigé. Avant : contrôlé seulement avec les colonnes « tirs
    cadrés » ET « buts encaissés » ; une feuille buts / tirs / arrêts (la plus courante) donnait « aucune incohérence » et un
    % d'arrêts sur un dénominateur supérieur aux tirs adverses. Buts subis = buts encaissés des gardiennes s'ils sont donnés,
    sinon buts de ``O`` (toutes ses lignes les donnent). Tirs de ``O`` : seulement si toutes ses lignes les donnent (sinon
    total partiel) ; si les tirs cadrés sont complets, le contrôle plus strict existant (P2-494) s'en charge."""
    if 'arrets' not in tot[T] or not theirs or not all('tirs' in r for r in theirs):
        return []
    if 'buts_encaisses' in tot[T]:
        conceded, what = tot[T]['buts_encaisses'], 'buts encaissés'
        if all('tirs_cadres' in r for r in theirs):
            return []  # contrôle sur les tirs cadrés (P2-494), plus strict
    elif all('buts' in r for r in theirs):
        conceded, what = tot[O]['buts'], f"buts de {names[O]}"
    else:
        return []
    shots = tot[O]['tirs']
    if tot[T]['arrets'] + conceded <= shots:
        return []
    return [f"{names[T]} : {tot[T]['arrets']} arrêts + {conceded} {what} = {tot[T]['arrets'] + conceded} tirs subis, plus que les "
            f"{shots} tirs de {names[O]} sur la feuille (chaque arrêt et chaque but est un tir) — à vérifier "
            f"(arrêts mal reportés ? tirs incomplets ?) ; % d'arrêts non fiable."]


def save_rate(rows, T):
    """P2-497 : % d'arrêts des gardiennes d'une équipe = arrêts / (arrêts + buts encaissés), seulement si CHAQUE ligne qui
    donne l'un des deux donne aussi l'autre (sinon total partiel) et le dénominateur > 0 ; sinon None (jamais 0)."""
    gks = [r for r in rows if r['equipe'] == T and ('arrets' in r or 'buts_encaisses' in r)]
    if not gks or not all('arrets' in r and 'buts_encaisses' in r for r in gks):
        return None
    saves = sum(r['arrets'] for r in gks)
    faced = saves + sum(r['buts_encaisses'] for r in gks)
    return half_up(100 * saves / faced) if faced else None


def save_rate_vs_goals(rows, T, goals=None):
    """P2-1207 : % d'arrêts d'une équipe quand la feuille donne les arrêts mais PAS les buts encaissés (``save_rate`` = None) :
    arrêts / (arrêts + buts de l'adversaire), comme le tableau d'équipes (P2-1199). Seulement si une ligne de l'équipe donne
    les arrêts, aucune ne donne les buts encaissés, et TOUTES les lignes adverses donnent les buts (sinon total partiel).
    ``goals`` ({'A', 'B'}) : buts par équipe complétés par un tableau d'équipes du même match (``team_sheet.complete_goals`` :
    buts sans joueuse) ; ils priment sur la somme des lignes adverses.
    Renvoie (pct, arrêts, tirs subis) ou None (jamais 0)."""
    O = 'B' if T == 'A' else 'A'
    mine = [r for r in rows if r['equipe'] == T]
    theirs = [r for r in rows if r['equipe'] == O]
    if not any('arrets' in r for r in mine) or any('buts_encaisses' in r for r in mine):
        return None
    if goals and goals.get(O) is not None:
        conceded = goals[O]
    elif theirs and all('buts' in r for r in theirs):
        conceded = sum(r['buts'] for r in theirs)
    else:
        return None
    saves = sum(r.get('arrets', 0) for r in mine)
    faced = saves + conceded
    return (half_up(100 * saves / faced), saves, faced) if faced else None


def comparison_html(rows, names, goals=None):
    """P2-261 : comparatif d'équipes d'après une feuille de totaux seule (aucun codage action par action) — avant, le
    « Comparatif des équipes » n'affichait que des « – » alors que la feuille donnait buts, tirs, exclusions… par équipe.

    Une ligne par statistique fournie (somme des lignes de joueuses lues, telle qu'importée). Équipe sans la colonne =
    « – » (jamais 0). Réussite au tir = buts / tirs seulement si TOUTES les lignes de l'équipe donnent buts et tirs
    (sinon total partiel) et tirs > 0. Temps de jeu exclu (pas une statistique d'équipe comparable)."""
    if not rows:
        return ''
    from analytics.report import cmp_row
    tot = team_totals(rows)
    stats = [s for s in STATS if s != 'minutes' and any(s in tot[T] for T in ('A', 'B'))]
    if not stats:
        return ''
    out = [cmp_row(FULL_LABELS.get(s, LABELS[s]), tot['A'].get(s), tot['B'].get(s)) for s in stats]

    def rate(T):
        mine = [r for r in rows if r['equipe'] == T]
        if not mine or not all('buts' in r and 'tirs' in r for r in mine):
            return None
        shots = sum(r['tirs'] for r in mine)
        return half_up(100 * sum(r['buts'] for r in mine) / shots) if shots else None  # P2-462
    sa, sb = save_rate(rows, 'A'), save_rate(rows, 'B')
    if (sa is not None or sb is not None) and 'buts_encaisses' in stats:
        out.insert(stats.index('buts_encaisses') + 1, cmp_row('Arrêts %', sa, sb, lambda v: f'{v:g} %'))
    elif 'arrets' in stats and 'buts_encaisses' not in stats:  # P2-1207 : arrêts sans buts encaissés -> buts adverses
        ga, gb = (save_rate_vs_goals(rows, T, goals) for T in ('A', 'B'))
        if ga or gb:
            out.insert(stats.index('arrets') + 1, cmp_row("Arrêts % (arrêts / (arrêts + buts de l'adversaire))",
                                                         ga and ga[0], gb and gb[0], lambda v: f'{v:g} %'))
    ra, rb = rate('A'), rate('B')
    if ra is not None or rb is not None:
        out.insert(stats.index('tirs') + 1 if 'tirs' in stats else len(out),
                   cmp_row('Réussite au tir %', ra, rb, lambda v: f'{v:g} %'.replace('.', ',')))
    return ('<div id="cmpFeuille"><p class="sub">D\'après la feuille de totaux importée (somme des lignes de joueuses, '
            'telle qu\'importée, sans chronologie) — « – » : colonne absente pour cette équipe, jamais remplacée par zéro.</p>' + ''.join(out)
            + '<p class="sub">Indicateurs construits sur le codage action par action (non codé pour ce match) :</p></div>')


def teams_csv(rows, names, goals=None):
    """P2-325 : tableur « comparatif des équipes » d'après la feuille de totaux importée (avant : seul
    statistiques_equipes.csv, construit sur le codage action par action, donc entièrement vide pour un match à feuille
    seule). Mêmes règles que ``comparison_html`` : somme des lignes de joueuses lues ; cellule vide = colonne absente
    pour cette équipe (jamais 0) ; réussite au tir seulement si toutes les lignes de l'équipe donnent buts et tirs."""
    from analytics.stats_export import _csv
    out = [['indicateur', names['A'], names['B']]]
    if not rows:
        return _csv(out)
    tot = team_totals(rows)
    for s in STATS:
        if s == 'minutes' or not any(s in tot[T] for T in ('A', 'B')):
            continue
        out.append([FULL_LABELS.get(s, LABELS[s])] + [str(tot[T][s]) if s in tot[T] else '' for T in ('A', 'B')])
        if s == 'tirs':
            rates = []
            for T in ('A', 'B'):
                mine = [r for r in rows if r['equipe'] == T]
                shots = sum(r['tirs'] for r in mine) if mine and all('buts' in r and 'tirs' in r for r in mine) else 0
                rates.append(str(half_up(100 * sum(r['buts'] for r in mine) / shots)) if shots else '')  # P2-462
            if any(rates):
                out.append(['Réussite au tir %'] + rates)
        if s == 'buts_encaisses':
            saves = [save_rate(rows, T) for T in ('A', 'B')]
            if any(v is not None for v in saves):
                out.append(['Arrêts %'] + ['' if v is None else str(v) for v in saves])
        if s == 'arrets' and not any('buts_encaisses' in tot[T] for T in ('A', 'B')):  # P2-1207
            alt = [save_rate_vs_goals(rows, T, goals) for T in ('A', 'B')]
            if any(alt):
                out.append(["Arrêts % (arrêts / (arrêts + buts de l'adversaire))"] + [str(v[0]) if v else '' for v in alt])
    return _csv(out)


def key_points(rows, names, masculine=False, goals=None):
    """P2-323 : « Points clés » d'un rapport dont la seule donnée est une feuille de totaux (avant : « Pas assez de
    données codées » au-dessus d'un comparatif rempli par cette feuille). Seulement ce que la feuille établit :
    meilleure(s) buteuse(s) d'une équipe si TOUTES ses lignes donnent les buts (une ligne sans buts pourrait la
    dépasser) ; réussite au tir si toutes ses lignes donnent buts et tirs. Rien n'est daté ni déduit."""
    team_goals = goals  # P2-1207 (« goals » est réutilisé plus bas)
    out = []
    for T in ('A', 'B'):
        mine = [r for r in rows if r['equipe'] == T]
        if not mine or not all('buts' in r for r in mine):
            continue
        best = max(r['buts'] for r in mine)
        if best <= 0:
            continue
        top = [r for r in mine if r['buts'] == best]
        who = ', '.join(f'{E(cap_ref(r["joueur"]))}{(" " + E(r["nom"])) if r.get("nom") and r["nom"] != r["joueur"] else ""}' for r in top)
        total = sum(r['buts'] for r in mine)
        label = (('Meilleur buteur', 'Meilleurs buteurs', ' chacun') if masculine else
                 ('Meilleure buteuse', 'Meilleures buteuses', ' chacune'))
        share = (f'{_nb(best, "buts")}{"" if len(top) < 2 else label[2]} sur les {total} de l\'équipe' if total > 1
                 else "le seul but de l'équipe")  # P3-2463 ; P3-2621 : pas « 1 but sur les 1 de l'équipe »
        out.append(f'{label[0] if len(top) < 2 else label[1]} {E(names[T])} : {who} ({share}).')
    rates = []
    for T in ('A', 'B'):
        mine = [r for r in rows if r['equipe'] == T]
        if mine and all('buts' in r and 'tirs' in r for r in mine):
            goals, shots = sum(r['buts'] for r in mine), sum(r['tirs'] for r in mine)
            if shots and goals <= shots:
                rates.append(f'{E(names[T])} {half_up(100 * goals / shots)} % ({goals}/{shots})')  # P2-462
    if rates:
        out.append('Réussite au tir : ' + ', '.join(rates) + '.')
    # P2-1207 : % d'arrêts (avant : absent des points clés d'une feuille seule, même avec arrêts et buts encaissés donnés).
    saves, by_goals = [], []
    for T in ('A', 'B'):
        gks = [r for r in rows if r['equipe'] == T and ('arrets' in r or 'buts_encaisses' in r)]
        pct = save_rate(rows, T)
        if pct is not None:
            done = sum(r['arrets'] for r in gks)
            saves.append(f"{E(names[T])} {pct} % ({done}/{done + sum(r['buts_encaisses'] for r in gks)})")
            continue
        alt = save_rate_vs_goals(rows, T, team_goals)
        if alt:
            by_goals.append(f'{E(names[T])} {alt[0]} % ({alt[1]}/{alt[2]})')
    if saves:
        out.append('Arrêts % (arrêts / (arrêts + buts encaissés par les gardiennes)) : ' + ', '.join(saves) + '.')
    if by_goals:
        out.append("Arrêts % (arrêts / (arrêts + buts de l'adversaire), buts encaissés absents de la feuille) : "
                   + ', '.join(by_goals) + '.')
    if saves or by_goals:  # P1-1414 : % d'arrêts sur plus de tirs subis que de tirs adverses : dit dans les points clés
        tot = team_totals(rows)
        for T, O in (('A', 'B'), ('B', 'A')):
            out.extend(E(m) for m in _saves_over_shots(T, O, tot, [r for r in rows if r['equipe'] == O], names))
    if out:
        out[-1] += ' (Feuille de totaux importée, sans chronologie.)'
    return out


def _unfilmed_missing(missing_periods, video_end):
    """P3-1650 : périodes non codées qui sont aussi après la fin de la vidéo (liste triée, vide si inconnu)."""
    try:
        later = {int(q) for q in (video_end or {}).get('later_periods') or []}
        int((video_end or {})['period'])
        return sorted(int(p) for p in missing_periods if int(p) in later)
    except (TypeError, ValueError, KeyError, AttributeError):
        return []


def _later_beyond_links(video_end):
    """P3-2274 : dernière vidéo du match capturée courte dont la suite ne peut pas contenir la fin de la période en cours
    (``capture_short.later_beyond_links`` du diagnostic) : les périodes suivantes ne sont dans aucun lien (non filmées) ;
    seule la fin de la période en cours reste « pas encore mesurée »."""
    try:
        return bool(((video_end or {}).get('capture_short') or {}).get('later_beyond_links'))
    except AttributeError:
        return False


def _waiting_parts_txt(video_end):
    """P3-1660 : « partie 3 du lien pas encore capturée » si la fin de la vidéo vient de captures YouTube arrêtées avant
    les dernières parties (``uncaptured_parts``, P2-1612), sinon « »."""
    try:
        waiting = [int(n) for n in (video_end or {}).get('uncaptured_parts') or []]
        short = str(((video_end or {}).get('capture_short') or {}).get('txt') or '')
    except (TypeError, ValueError, AttributeError):
        return ''
    if not waiting:
        return short  # P3-1733 : capture courte de la dernière partie / du lien
    many = len(waiting) > 1
    return (f"{'parties' if many else 'partie'} {', '.join(str(n) for n in waiting)} du lien pas encore "
            f"capturée{'s' if many else ''}")


def _goal_free_txt(missing_periods, goal_free, halves=False):
    """P3-1700 : précision ajoutée à l'avis « périodes sans événement codé » quand des feuilles de période importées
    montrent qu'aucun but n'a été marqué dans certaines de ces périodes (``goal_free``) : les écarts de buts n'en viennent pas."""
    try:
        free = sorted({int(p) for p in goal_free or []} & {int(p) for p in missing_periods or []})
    except (TypeError, ValueError):
        return ''
    if not free:
        return ''
    which = ', '.join(f'P{p}' for p in free)
    if halves:  # P3-1811 (sonde 621) : feuilles de MI-TEMPS (MT1.csv / MT2.csv) : nommées comme telles, pas « de période de P3, P4 »
        hs = sorted({1 if p <= 2 else 2 for p in free})
        many = len(free) > 1
        doc = (f"la feuille de mi-temps de MT{hs[0]}" if len(hs) == 1 else "les feuilles de mi-temps de MT1, MT2") + f" ({which})"
        rest = ", seuls ceux des autres statistiques peuvent en venir" if len(free) == len(missing_periods) else ""
        return (f" Aucun but sur {doc} : les écarts de buts ne viennent pas de "
                f"{'ces périodes' if many else 'cette période'}{rest}.")
    if len(free) == len(missing_periods):
        many = len(free) > 1
        return (f" Aucun but sur {'les feuilles' if many else 'la feuille'} de période de {which} : les écarts de buts "
                f"ne viennent pas de {'ces périodes' if many else 'cette période'}, seuls ceux des autres statistiques peuvent en venir.")
    many = len(free) > 1
    return (f" Aucun but sur {'les feuilles' if many else 'la feuille'} de période de {which} : les écarts de buts ne "
            f"viennent pas de {'ces périodes' if many else 'cette période'}.")


def _drop_silent_covered(lines, goal_free):
    """P3-2760 : retire la ligne « P3, P4 sans action codée : aucun but … » (``period_goal_checks``) dont toutes les périodes
    (MT1 = P1–P2, MT2 = P3–P4) sont déjà dites sans but dans l'avis « périodes sans événement codé » (P3-1700)."""
    try:
        free = {int(p) for p in goal_free or []}
    except (TypeError, ValueError):
        return lines
    out = []
    for line in lines or []:
        m = re.match(r"^((?:P|MT)\d(?:, (?:P|MT)\d)*) sans action codée : aucun but ", str(line))
        if m:
            qs = set()
            for lab in m.group(1).split(", "):
                k = int(lab[-1])
                qs |= {2 * k - 1, 2 * k} if lab.startswith("MT") else {k}
            if qs <= free:
                continue
        out.append(line)
    return out


def render_html(rows, names, discrepancies=None, missing_periods=None, minutes_warnings=None, video_end=None,
                goal_free=None, goal_free_halves=False):
    """Section HTML « Feuille de match importée » pour le rapport statistique.

    ``missing_periods`` : périodes réglementaires sans événement codé (P2-83) — la feuille couvre le match entier, le
    codage non : les écarts sont alors dits possiblement dus au codage incomplet (jamais corrigés).
    ``video_end`` (P3-1650) : vidéo arrêtée avant la fin (``later_periods`` = périodes non filmées) : ces périodes sont
    dites non filmées (impossibles à coder depuis la vidéo), pas seulement « sans événement codé ».
    ``goal_free`` (P3-1700) : périodes dont les feuilles de période importées ne comptent aucun but (les deux équipes) :
    l'avis précise que les écarts de buts ne viennent pas de ces périodes."""
    if not rows:
        return ''
    cols = [s for s in ROW_STATS if any(s in r for r in rows)]
    tot = team_totals(rows)
    fmt = lambda v: '–' if v is None else (f'{v:g}'.replace('.', ',') if isinstance(v, float) else str(v))
    cell = lambda s, v: (fmt_minutes(v) if s == 'minutes' else ('–' if v is None else f'{v:+d}'.replace('+0', '0'))
                         if s in SIGNED else fmt(v))
    # P2-968 : « 12:45 » et « 0,5 » triés sur leur valeur exacte (le tri lisait 12 et 0).
    sort_key = lambda s, v: f' data-v="{v:g}"' if v is not None and (s == 'minutes' or isinstance(v, float)) else ''
    body = ''.join(
        f'<tr><td><span class="chip" style="background:var(--{r["equipe"]})"></span>{E(names[r["equipe"]])} {E(cap_ref(r["joueur"]))}'
        f'{(" " + E(r["nom"])) if r.get("nom") and r["nom"] != r["joueur"] else ""}</td>'  + ''.join(f'<td{sort_key(s, r.get(s))}>{cell(s, r.get(s))}{" ⛔" if s == "fautes_perso" and (r.get(s) or 0) >= 3 else ""}</td>' for s in cols) + '</tr>'
        for r in sorted(rows, key=lambda r: (r['equipe'], -r.get('buts', 0))))
    foot = ''.join(f'<tr><td><b>Total {E(names[T])}</b></td>' + ''.join(f'<td><b>{"" if s in SIGNED or s in FOUL_PERIODS else cell(s, tot[T].get(s))}</b></td>' for s in cols) + '</tr>'
                   for T in ('A', 'B') if tot[T])
    disc = ''
    if discrepancies:
        disc = ('<p class="warn">Écarts avec le codage, à vérifier (rien n\'est corrigé automatiquement) :</p><ul class="warn">'
                + ''.join(f'<li>{E(m)}</li>' for m in discrepancies) + '</ul>')
        if missing_periods:
            periods = ', '.join(str(p) for p in missing_periods)
            unfilmed = _unfilmed_missing(missing_periods, video_end)
            waiting = _waiting_parts_txt(video_end) if unfilmed else ''
            if waiting and _later_beyond_links(video_end):
                # P3-2274 (lacune 667) : dernière vidéo du match arrêtée avant la fin de la période en cours, sans assez de
                # lien restant pour la finir : les périodes suivantes ne sont dans aucun lien (avant : « pas encore
                # mesurées … à coder une fois capturées »). La fin de la période en cours reste « pas encore mesurée ».
                many = len(unfilmed) > 1
                which = ', '.join(f'P{p}' for p in unfilmed)
                stop = int(video_end['period'])
                rest = (f', fin de P{stop} pas encore mesurée' if video_end.get('clock') not in (None, 0) else '')
                state = f'non {"filmées" if many else "filmée"} (dans aucun lien du match'
                where = f'captures arrêtées en P{stop}, {E(waiting)}{rest}'
                if len(unfilmed) == len(missing_periods):
                    disc += (f'<p class="warn" id="boxPartialCoding">{"Période" if not many else "Périodes"} {E(periods)} sans événement codé, '
                             f'{state} : {where}) : la feuille couvre le match entier, la vidéo et le codage non — une partie '
                             f'de ces écarts peut venir de {"ces périodes, impossibles" if many else "cette période, impossible"} '
                             'à coder depuis les liens du match.</p>')
                else:
                    disc += (f'<p class="warn" id="boxPartialCoding">Périodes {E(periods)} sans événement codé ({E(which)} '
                             f'{state} : {where})) : la feuille couvre le match entier, le codage non — une partie de ces '
                             'écarts peut venir du codage incomplet ou des moments non filmés.</p>')
            elif waiting:  # P3-1660 : captures du lien YouTube en attente : périodes pas encore mesurées, pas « non filmées »
                many = len(unfilmed) > 1
                which = ', '.join(f'P{p}' for p in unfilmed)
                head = ('' if len(unfilmed) == len(missing_periods)
                        else f'{which} ')
                state = f'pas encore {"mesurées" if many else "mesurée"}'
                if len(unfilmed) == len(missing_periods):
                    disc += (f'<p class="warn" id="boxPartialCoding">{"Période" if not many else "Périodes"} {E(periods)} sans événement codé, '
                             f'{state} (captures arrêtées en P{int(video_end["period"])}, {E(waiting)}) : la feuille couvre le '
                             f'match entier, les captures et le codage pas encore — une partie de ces écarts peut venir de '
                             f'{"ces périodes, à coder" if many else "cette période, à coder"} une fois capturée{"s" if many else ""} '
                             f'(ou sur le lecteur du lien).</p>')
                else:
                    disc += (f'<p class="warn" id="boxPartialCoding">Périodes {E(periods)} sans événement codé ({E(head)}{state}, '
                             f'captures arrêtées en P{int(video_end["period"])}, {E(waiting)}) : la feuille couvre le match entier, '
                             'le codage non — une partie de ces écarts peut venir du codage incomplet ou des parties pas encore '
                             'capturées.</p>')
            elif unfilmed and len(unfilmed) == len(missing_periods):
                many = len(unfilmed) > 1
                disc += (f'<p class="warn" id="boxPartialCoding">{"Période" if not many else "Périodes"} {E(periods)} sans événement codé, '
                         f'non {"filmées" if many else "filmée"} (vidéo arrêtée en P{int(video_end["period"])}) : la feuille couvre le '
                         f'match entier, la vidéo et le codage non — une partie de ces écarts peut venir de '
                         f'{"ces périodes, impossibles" if many else "cette période, impossible"} à coder depuis la vidéo.</p>')
            elif unfilmed:
                which = ', '.join(f'P{p}' for p in unfilmed)
                disc += (f'<p class="warn" id="boxPartialCoding">Périodes {E(periods)} sans événement codé ({E(which)} non '
                         f'{"filmées" if len(unfilmed) > 1 else "filmée"}, vidéo arrêtée en P{int(video_end["period"])}) : la feuille couvre '
                         'le match entier, le codage non — une partie de ces écarts peut venir du codage incomplet ou des '
                         'moments non filmés.</p>')
            else:
                disc += (f'<p class="warn" id="boxPartialCoding">{"Période" if len(missing_periods) < 2 else "Périodes"} {E(periods)} sans événement codé : la feuille '
                         'couvre le match entier, le codage non — une partie de ces écarts peut venir du codage incomplet.</p>')
            extra = _goal_free_txt(missing_periods, goal_free, goal_free_halves)
            if extra and disc.endswith('</p>'):
                disc = disc[:-4] + E(extra) + '</p>'
                # P3-2760 (sonde 716) : la même précision était redite plus bas par le contrôle période par période
                # (« P3, P4 sans action codée : aucun but sur leurs feuilles de période (…) ») : ligne retirée quand
                # l'avis ci-dessus couvre déjà toutes ses périodes.
                minutes_warnings = _drop_silent_covered(minutes_warnings, goal_free)
    if minutes_warnings:
        disc += ('<ul class="warn" id="boxMinutesCheck">' + ''.join(f'<li>{E(m)}</li>' for m in minutes_warnings) + '</ul>')
    return ('<section id="feuilleTotaux"><h2>Feuille de match importée (totaux)</h2>'
            '<p class="sub">Totaux par joueuse tels qu\'importés (sans chronologie : ils ne sont pas transformés en événements datés). '
            'Colonne vide = non fournie, jamais remplacée par zéro.'
            + (' +/- : écart de buts pendant la présence de la joueuse dans l\'eau, tel qu\'importé (propre à chaque '
               'joueuse : pas de total d\'équipe, non comparé au codage).' if 'plus_moins' in cols else '')
            + (' Fautes perso. : fautes personnelles telles qu\'importées (non comparées au codage) ; ⛔ = 3 ou plus '
               '(exclue pour le reste du match).' if 'fautes_perso' in cols else '')
            + '</p>' + disc +
            '<div style="overflow-x:auto"><table class="sortable"><thead><tr><th>Joueuse</th>'
            + ''.join(f'<th>{LABELS[s]}{" (min:s)" if s == "minutes" else ""}</th>' for s in cols) + f'</tr></thead><tbody>{body}</tbody><tfoot>{foot}</tfoot></table></div></section>')  # totaux hors du tri


def excess_in_uncoded_periods(sheet_goals: dict, halves: bool, coded: dict, team: str, excess: int) -> str:
    """P2-2851 (sonde 725 `sonde_un_fichier_pause.py --pause 20 --pause-board blank --q3-codage --sans-chrono --dater --feuilles q3
    --tableaux mt-juste --duree 8`) : « Lille : 2 buts sur la feuille importée, 1 dans le codage — le tableau d'équipes importé en
    compte 1, comme le codage : la feuille est plutôt à vérifier », alors que le but en trop de la feuille est en P3, période sans
    aucune action codée (non filmée) : le codage ne peut rien y départager. Renvoie les périodes non codées qui portent
    exactement l'excès de la feuille (« P3 », « P3, P4 », « MT2 ») quand, dans chaque période codée, la feuille compte autant de
    buts de cette équipe que le codage ; '' sinon (valeur absente, mi-temps à moitié codée, écart ailleurs)."""
    if not sheet_goals or excess <= 0:
        return ""
    try:
        coded_p = {int(p): v for p, v in (coded or {}).items()}
        groups = {1: (1, 2), 2: (3, 4)} if halves else {p: (p,) for p in (1, 2, 3, 4)}
        uncoded, extra = [], 0
        for key, quarters in groups.items():
            row = sheet_goals.get(key) or sheet_goals.get(str(key)) or {}
            val = row.get(team)
            if not isinstance(val, int):
                return ""
            done = [q for q in quarters if q in coded_p]
            if not done:
                if val:
                    uncoded.append(f"MT{key}" if halves else f"P{key}")
                    extra += val
                continue
            if len(done) != len(quarters):
                return ""
            if val != sum(int((coded_p[q] or {}).get(team) or 0) for q in quarters):
                return ""
    except (TypeError, ValueError, AttributeError):
        return ""
    return ", ".join(uncoded) if uncoded and extra == excess else ""
