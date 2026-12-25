"""Export tableur des statistiques calculées (équipes et joueuses) à partir de ``events.compute``.

Une cellule vide = non mesuré (type d'action jamais codé dans le match, ou indicateur non calculable) ;
jamais un zéro inventé. Séparateur ',' et lignes CSV standard (Excel, LibreOffice, Sheets).
"""
import csv
import io

from analytics.csv_safe import safe_row
from analytics.events import SITUATIONS, SUPERIORITY_SITUATIONS, period_label, player_stat_measured, shots_measured
from analytics.rounding import fixed
from analytics.rules import possession_s

# (colonne, clé dans S['joueuses'][k], types d'événements nécessaires ; None = toujours mesuré si la joueuse apparaît)
PLAYER_COLUMNS = [
    ('buts', 'buts', {'tir'}), ('tirs', 'tirs', {'tir', 'tir_tentative'}), ('tirs_cadres', 'cadres', {'tir', 'tir_tentative'}),
    ('passes_decisives', 'passes_dec', {'passe_dec'}), ('exclusions_provoquees', 'excl_provoquees', {'exclusion'}),
    ('penalties_obtenus', 'penalties_obtenus', {'penalty_concede'}),
    ('exclusions_commises', 'exclusion', {'exclusion'}), ('penalties_concedes', 'penalty_concede', {'penalty_concede'}),
    ('fautes_personnelles', 'fautes_perso', {'exclusion', 'penalty_concede'}),
    ('interceptions', 'interception', {'interception'}), ('pertes', 'perte', {'perte'}), ('contres', 'contre', {'contre'}),
    ('fautes_ordinaires', 'faute', {'faute'}), ('sprints', 'sprint', {'sprint'}),
    ('passes', 'passes', {'passe'}), ('passes_reussies', 'passes_ok', {'passe'}), ('passes_recues', 'passes_recues', {'passe'}),
    ('duels', 'duels', {'duel'}), ('duels_gagnes', 'duels_gagnes', {'duel'}),
    ('relances', 'relances', {'relance'}), ('relances_reussies', 'relances_ok', {'relance'}),
]

TEAM_ROWS = [
    ('Buts', 'buts', {'tir'}), ('Tirs', 'tirs', {'tir', 'tir_tentative'}), ('Réussite au tir %', 'pct_tir', {'tir', 'tir_tentative'}),
    ('Tirs cadrés', 'cadres', {'tir', 'tir_tentative'}), ('Arrêts', 'arrets', {'tir', 'tir_tentative'}), ('Arrêts %', 'pct_arrets', {'tir', 'tir_tentative'}),
    ('Possessions', 'possessions', {'possession'}), ('Buts / possession', 'buts_par_possession', {'possession'}),
    ('Durée moyenne de possession (s)', 'duree_possession_moy', {'possession'}),
    ('Pertes de balle', 'pertes', {'perte', 'possession'}),
    ('dont dépassements des 30 s (lignes perte)', 'pertes_30s', {'perte'}),  # P2-661
    ('Fins des 30 s (hors pertes)', 'fins_30s', {'possession'}),
    ('Interceptions', 'interceptions', {'interception'}),
    ('Contres', 'contres', {'contre', 'contre_tir'}), ('Exclusions obtenues', 'exclusions_obtenues', {'exclusion', 'exclusion_poss'}),
    ('Exclusions commises', 'exclusions_commises', {'exclusion', 'exclusion_poss'}), ('Penalties obtenus', 'penalties_obtenus', {'penalty_concede', 'penalty_tir'}),
    ('Penalties concédés', 'penalties_concedes', {'penalty_concede', 'penalty_tir'}),
    ('Supériorités (occasions)', 'sup_occasions', {'situation'}),
    ('Buts en supériorité', 'sup_buts', {'situation', 'situation_buts'}), ('Supériorité %', 'sup_pct', {'situation', 'situation_buts'}),
    ('Infériorités (occasions)', 'inf_occasions', {'situation'}),
    ('Buts encaissés en infériorité', 'inf_buts_encaisses', {'situation', 'situation_buts'}),
    ('Contre-attaques', 'contre_attaques', {'contre_attaque'}), ('Buts en contre-attaque', 'contre_attaques_buts', {'contre_attaque', 'contre_attaque_but'}),
    ('Sprints gagnés', 'sprints', {'sprint'}), ('Temps morts', 'temps_morts', {'temps_mort'}),
    ('Passes décisives', 'passes_decisives', {'passe_dec'}),
]


# P1-965 : buts par possession (0,15 à 0,35 en pratique) : une seule décimale écrivait « 0.2 » pour 0,15 comme pour 0,24,
# alors que la page affiche « 0,15 » et « 0,24 ».
TWO_DECIMALS = {'buts_par_possession'}


def _fmt(v, nd=1):
    if v is None:
        return ''
    if isinstance(v, float):
        return fixed(v, nd) if abs(v - round(v)) > 1e-9 else str(int(round(v)))
    return str(v)


def _measured(S, types):
    if 'tir_tentative' in types and S.get('tirs_manques_mesures') is False:
        return False  # P1-243 : seuls des buts codés -> tirs, cadrage, arrêts inconnus
    if 'situation' in types:
        # Supériorité / infériorité : mesurées si exclusions ou situations codées (P1-41) ; ancien snapshot sans la clé :
        # repli sur l'ancien critère (exclusion, possession ou tir codé).
        if 'situations_codees' in S:
            return bool(S['situations_codees'])
        types = {'exclusion', 'possession', 'tir'}
    if 'contre_tir' in types and S.get('contres_mesures'):
        return True  # contres d'équipe mesurés aussi par les tirs d'issue « contre » (P1-46)
    if 'passe_dec' in types:
        # Passes décisives : mesurées si un but porte sa passeuse ou si des passes sont codées (P1-83) ; ancien snapshot
        # sans la clé : ancien critère (tir codé).
        if 'passes_dec_mesurees' in S:
            return bool(S['passes_dec_mesurees'])
        types = {'tir'}
    if 'exclusion_poss' in types and S.get('exclusions_mesurees'):
        return True  # exclusions d'équipe mesurées aussi par les possessions « exclusion_obtenue » (P1-181)
    if 'penalty_tir' in types and S.get('penalties_mesures'):
        return True  # penalties d'équipe mesurés aussi par les tirs de penalty codés (P1-72, P1-81)
    if 'contre_attaque_but' in types and S.get('buts_contre_attaque_mesures'):
        return True  # buts en contre-attaque mesurés aussi par les tirs « contre_attaque » (P1-210)
    if 'contre_attaque' in types:
        # Contre-attaques : mesurées si la situation est codée sur au moins une possession (P1-45) ; ancien snapshot sans
        # la clé : ancien critère (possession codée).
        if 'contre_attaques_codees' in S:
            return bool(S['contre_attaques_codees'])
        types = {'possession'}
    coded = S.get('types_codes')
    return coded is None or bool(set(types) & set(coded))


def _surplus_unknown(S, team, key, types):
    """P1-242 : buts en supériorité de l'équipe (ou encaissés en infériorité = supériorité adverse) inconnus."""
    if 'situation_buts' not in types:
        return False
    owner = ('B' if team == 'A' else 'A') if key.startswith('inf_') else team
    return bool(S['equipes'][owner].get('sup_buts_inconnus'))


# P1-245 : indicateurs d'une équipe qui dépendent des actions de l'adversaire (fautes, buts, tirs adverses).
OPPONENT_DEPENDENT = {'exclusions_obtenues', 'sup_occasions', 'sup_buts', 'sup_pct', 'inf_occasions', 'inf_buts_encaisses',
                      'arrets', 'pct_arrets', 'encaisses', 'cadres_adverses'}


OWN_SUP_KEYS = {'exclusions_obtenues', 'sup_occasions', 'sup_buts', 'sup_pct'}


def _depends_on_uncoded(S, team, key):
    uncoded = S.get('equipes_non_codees') or []
    if team in (S.get('equipes_non_codees_fautes') or []) and key in ('exclusions_commises', 'penalties_concedes'):
        return False  # P2-210 : fautes commises codées par l'équipe adverse (codage d'une seule équipe)
    opp = 'B' if team == 'A' else 'A'
    if key in OWN_SUP_KEYS and team not in uncoded and opp in (S.get('equipes_non_codees_fautes') or []):
        return False  # P1-303 / P2-211 : exclusions obtenues = fautes commises adverses, codées ; buts en sup. = ses tirs
    return team in uncoded or (bool(uncoded) and key in OPPONENT_DEPENDENT)


# P1-251 : indicateurs « tirs tentés » qui dépendent des tirs ADVERSES (arrêts de la gardienne).
OPPONENT_SHOT_KEYS = {'arrets', 'pct_arrets', 'cadres_adverses'}


# P1-302 : mêmes règles que le rapport (P1-298) — possessions codées pour une seule équipe -> celles de l'autre (et ce qui en
# dépend) sont non mesurées, pas 0 ; ses pertes aussi quand elle n'a aucune ligne « perte ».
POSSESSION_KEYS = {'possessions', 'buts_par_possession', 'duree_possession_moy', 'fins_30s'}


def _misses_unknown(S, team, key, types):
    """P1-251 : tirs manqués de l'équipe (ou de l'adversaire pour les arrêts) inconnus : feuille de buteuses d'une équipe.
    P1-302 : possessions (et pertes sans ligne « perte ») d'une équipe dont aucune possession n'est codée."""
    if key in POSSESSION_KEYS and team in (S.get('possessions_inconnues') or []):
        return True
    if key == 'pertes' and team in (S.get('pertes_inconnues') or []):
        return True
    if key == 'pertes_30s' and not (S['equipes'][team].get('pertes_lignes') or 0):
        return True  # P2-661 : aucune ligne « perte » de l'équipe : rien de mesuré, cellule vide (pas 0)
    # P1-335 : exclusions d'une seule équipe codées (l'autre : aucune face à 6 ou plus) -> exclusions commises et buts
    # encaissés en infériorité de cette équipe, exclusions obtenues de l'adversaire : non mesurés, pas 0.
    one_side = S.get('exclusions_un_seul_cote') or {}
    if key in ('exclusions_commises', 'inf_buts_encaisses') and team in one_side:
        return True
    if key == 'exclusions_obtenues' and ('B' if team == 'A' else 'A') in one_side:
        return True
    if 'tir_tentative' not in types:
        return False
    owner = ('B' if team == 'A' else 'A') if key in OPPONENT_SHOT_KEYS else team
    return not shots_measured(S, owner)


# P1-261 : occasions relevées au nombre de buts (exclusions non codées) = plancher -> « ≥n » (texte), pas un compte exact.
FLOOR_FLAGS = {'sup_occasions': 'sup_occasions_plancher', 'inf_occasions': 'inf_occasions_plancher'}


def _cell(row, key):
    v = row.get(key)
    flag = FLOOR_FLAGS.get(key)
    if flag and row.get(flag) and v is not None:
        # P1-314 : plancher nul (aucune occasion relevée : exclusions non codées) = non mesuré, cellule vide, pas « ≥0 ».
        return f'≥{_fmt(v)}' if v else ''
    return _fmt(v, 2 if key in TWO_DECIMALS else 1)


def _any_surplus_unknown(S):
    return any(S['equipes'][T].get('sup_buts_inconnus') for T in ('A', 'B'))


def _player_measured(S, team, key, types):
    """P1-103 : colonne individuelle vide quand ces actions de l'équipe sont toutes codées sans joueuse."""
    if key == 'passes_dec':
        return player_stat_measured(S, team, (), assist=True)  # P1-83 global + P1-105 par équipe
    return player_stat_measured(S, team, tuple(types), provoked=key in ('excl_provoquees', 'penalties_obtenus'),
                                received=key == 'passes_recues')  # receveuse = joueur2 de la passe (P1-104)


def _csv(rows):
    buf = io.StringIO()
    csv.writer(buf, lineterminator='\n').writerows(safe_row(r) for r in rows)  # P1-163 : pas de formules
    return buf.getvalue()


def players_csv(S):
    """Une ligne par joueuse (équipe, bonnet/nom) ; minutes et +/- seulement si les entrées/sorties sont codées."""
    header = ['equipe', 'joueuse', 'minutes', 'plus_moins'] + [c for c, _, _ in PLAYER_COLUMNS] + [
        'gardienne_tirs_cadres_subis', 'gardienne_arrets', 'gardienne_buts_encaisses'] + [
        f'{k}_{s}' for s in SITUATIONS for k in ('buts', 'tirs')]
    fouls = S.get('fautes_joueuse_periode') or {}
    foul_periods = sorted({p for v in fouls.values() for p in v['periodes']})
    # P2-518 : fautes nominatives codées dans le match -> une colonne pour CHAQUE période codée (une période codée sans
    # faute vaut 0 mesuré, comme une joueuse sans faute dans une période qui en a) ; aucune faute nominative : aucune
    # colonne (fautes peut-être non codées, jamais 0 supposé).
    if foul_periods:
        foul_periods = sorted(set(foul_periods) | set(S.get('periodes') or []))
    header += ['pertes_30s']  # P2-677 : dont pertes par dépassement des 30 s (avant « nom » et les fautes par période)
    header += ['nom']  # P2-230 : nom lu dans les fichiers importés (vide si seul le bonnet est connu)
    header += [f'fautes_perso_p{p}' for p in foul_periods]  # P2-40, en fin de ligne (compatibilité)
    rows = [header]
    gk_measured = (S.get('tirs_manques_mesures') is not False  # P1-243
                   and any(c.get('gk_cadres') for c in S['joueuses'].values()))
    for (team, player), c in sorted(S['joueuses'].items(), key=lambda kv: (kv[0][0], -kv[1].get('buts', 0), kv[0][1])):
        line = [S['noms'][team], player, _fmt(c.get('minutes')), _fmt(c.get('plus_moins'))]
        line += [_fmt(c.get(key, 0)) if _measured(S, types) and _player_measured(S, team, key, types)
                 and not _misses_unknown(S, team, key, types) else ''
                 for _, key, types in PLAYER_COLUMNS]
        line += ([_fmt(c.get('gk_cadres', 0)), _fmt(c.get('gk_arrets', 0)), _fmt(c.get('gk_buts', 0))]
                 if gk_measured and c.get('gk_cadres') and shots_measured(S, 'B' if team == 'A' else 'A')  # P1-251
                 else ['', '', ''])
        # Buts/tirs par situation (P2-35) : colonnes ajoutées en fin de ligne (compatibilité des imports existants).
        sit = (S.get('tirs_joueuse_situation') or {}).get((team, player), {})
        # P1-242 : supériorité / infériorité jamais codées sur les tirs alors que des exclusions le sont -> vide, pas 0.
        line += [_fmt(sit.get(s, {}).get(k, 0)) if _measured(S, {'tir'}) and player_stat_measured(S, team, ('tir',))
                 and not (s in SUPERIORITY_SITUATIONS and _any_surplus_unknown(S))
                 and (s == 'jeu_place' or S.get('situations_tirs_codees', True)  # P1-315
                      or (s == 'penalty' and S.get('tirs_penalty_codes')))  # P1-376 : penalties toujours mesurés
                 and (k == 'buts' or shots_measured(S, team)) else ''
                 for s in SITUATIONS for k in ('buts', 'tirs')]
        line.append(_fmt(c.get('pertes_30s', 0)) if _measured(S, {'perte'}) and _player_measured(S, team, 'perte', {'perte'})
                    else '')  # P2-677 : vide quand les pertes ne sont pas codées (jamais 0 supposé)
        line.append((S.get('noms_joueuses') or {}).get((team, player), ''))
        # P1-335 : exclusions de l'équipe non codées (l'autre en a 6 ou plus, elle aucune) -> fautes par période inconnues.
        foul_known = team not in (S.get('exclusions_un_seul_cote') or {})
        line += [_fmt((fouls.get((team, player)) or {}).get('periodes', {}).get(p, 0)) if foul_known else ''
                 for p in foul_periods]
        rows.append(line)
    return _csv(rows)


def teams_csv(S):
    """Indicateurs d'équipe : une ligne par indicateur, une colonne par équipe (vide = non mesuré)."""
    rows = [['indicateur', S['noms']['A'], S['noms']['B']]]
    for label, key, types in TEAM_ROWS:
        ok = _measured(S, types)
        # P1-888 : possession de 30 s ou 28 s selon la saison du match.
        rows.append([label.replace('des 30 s', f'des {possession_s(S)} s')] + [_cell(S['equipes'][T], key) if ok and not _surplus_unknown(S, T, key, types)
                               and not _depends_on_uncoded(S, T, key) and not _misses_unknown(S, T, key, types)
                               and not _assists_unknown(S, T, key) else ''
                               for T in ('A', 'B')])
    rows += _shootout_rows(S)
    return _csv(rows)


def _shootout_rows(S):
    """P2-1177 : séance de tirs au but (rapportée sous le score de la page, jamais comptée dans le score) : absente du
    tableur, qui ne disait pas qui avait gagné un match nul. Lignes ajoutées en fin de tableau (compatibilité) seulement
    quand une séance est codée ; tirs tentés vides quand seuls les buts sont codés (P1-258) ; vainqueur « oui » / « non »
    seulement s'il est acquis selon le règlement (P1-1176), sinon vide."""
    from analytics.consistency import shootout_winner_acquired
    so = S.get('tirs_au_but')
    if not so:
        return []
    measured = so.get('tirs_mesures') or {}
    win = so.get('vainqueur')
    acquired = bool(win) and shootout_winner_acquired(so.get('detail') or [])
    eq = S.get('equipes') or {}
    if all(isinstance((eq.get(T) or {}).get('buts'), int) for T in ('A', 'B')) and eq['A']['buts'] != eq['B']['buts']:
        acquired = False  # P1-1405 : séance alors que le score codé du match n'est pas à égalité -> vainqueur non affirmé
    return [['Tirs au but : buts'] + [_fmt(so[T]['buts']) for T in ('A', 'B')],
            ['Tirs au but : tirs'] + [_fmt(so[T]['tirs']) if measured.get(T, True) else '' for T in ('A', 'B')],
            ['Tirs au but : vainqueur'] + [('oui' if win == T else 'non') if acquired else '' for T in ('A', 'B')]]


def _assists_unknown(S, team, key):
    """P1-580 : passes décisives de l'équipe inconnues (aucun de ses buts hors penalty ne porte la passeuse, aucune passe
    codée pour elle, P1-105) -> cellule vide, comme les colonnes joueuses ; avant, la ligne d'équipe écrivait « 0 »."""
    return key == 'passes_decisives' and team in (S.get('passes_dec_inconnues') or [])


PERIOD_COLUMNS = [
    ('buts', 'buts', {'tir'}), ('encaisses', 'encaisses', {'tir'}), ('tirs', 'tirs', {'tir', 'tir_tentative'}), ('pct_tir', 'pct', {'tir', 'tir_tentative'}),
    ('possessions', 'possessions', {'possession'}), ('exclusions_obtenues', 'exclusions_obtenues', {'exclusion', 'exclusion_poss'}),
    ('sup_buts', 'sup_buts', {'situation', 'situation_buts'}), ('sup_occasions', 'sup_occasions', {'situation'}),
    ('pertes', 'pertes', {'perte', 'possession'}), ('arrets', 'arrets', {'tir', 'tir_tentative'}),
    ('tirs_cadres_adverses', 'cadres_adverses', {'tir', 'tir_tentative'}),
]


def periods_csv(S):
    """Dynamique par période (P2-45) : une ligne par équipe et par période ; cellule vide = non mesuré, jamais zéro."""
    # P2-1181 : « periode » garde le numéro (relu par l'import, P2-490 / P2-491) ; « libelle_periode » en DERNIÈRE colonne
    # dit « P1 »… « Prol. 1 » comme le rapport (avant : « 5 » seul pour une prolongation).
    rows = [['equipe', 'periode'] + [c for c, _, _ in PERIOD_COLUMNS] + ['libelle_periode']]
    if S.get('types_codes') is not None and not S['types_codes']:
        return _csv(rows)  # P2-325 : aucun événement -> pas de ligne « période 1 » vide inventée
    for T in ('A', 'B'):
        for p, r in (S['equipes'][T].get('par_periode') or {}).items():
            rows.append([S['noms'][T], p] + [_cell(r, key) if _measured(S, types) and not _surplus_unknown(S, T, key, types)
                                              and not _depends_on_uncoded(S, T, key) and not _misses_unknown(S, T, key, types) else ''
                                              for _, key, types in PERIOD_COLUMNS] + [period_label(p)])
    return _csv(rows)
