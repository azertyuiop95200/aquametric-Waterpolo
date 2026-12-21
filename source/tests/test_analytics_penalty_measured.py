"""P1-81 / P1-82 : penalties et contres codés seulement sur la ligne de tir = mesurés, jamais « – » non codé."""
import csv
import io

from analytics.advanced import coverage
from analytics.events import compute, load_events
from analytics.report import build
from analytics.stats_export import teams_csv

# Penalty tiré sans la faute « penalty_concede » codée, contre codé par l'issue du tir seulement.
CSV = """periode,chrono,equipe,joueur,type,issue,situation,joueur2,gardienne
1,7:00,A,5,tir,but,penalty,,
1,6:00,B,4,tir,contre,jeu_place,,
"""

# Aucun penalty ni contre : restent non mesurés.
CSV_NONE = """periode,chrono,equipe,joueur,type,issue,situation,joueur2,gardienne
1,7:00,A,5,tir,but,jeu_place,,
"""


def _teams(S):
    return {r[0]: r[1:] for r in csv.reader(io.StringIO(teams_csv(S)))}


def test_penalty_shot_alone_makes_penalties_measured_in_export():
    rows, err = load_events(CSV)
    assert not err
    S = compute(rows, team_names={'A': 'Nice', 'B': 'Lille'})
    assert S['penalties_mesures'] is True
    t = _teams(S)
    assert t['Penalties obtenus'] == ['1', '0']
    assert t['Penalties concédés'] == ['0', '1']


def test_no_penalty_coded_stays_blank():
    rows, _ = load_events(CSV_NONE)
    S = compute(rows, team_names={'A': 'Nice', 'B': 'Lille'})
    assert S['penalties_mesures'] is False
    t = _teams(S)
    assert t['Penalties obtenus'] == ['', ''] and t['Penalties concédés'] == ['', '']


def test_report_shows_penalty_values_not_dash():
    rows, _ = load_events(CSV)
    S = compute(rows, team_names={'A': 'Nice', 'B': 'Lille'})
    html = build(S)
    assert '<tr><td>Penalties concédés</td><td>0</td><td>1</td></tr>' in html
    assert '— penalties obtenus</div><div class="v">1</div>' in html


def test_coverage_counts_penalty_shots_and_shot_blocks():
    rows, _ = load_events(CSV)
    fam = {r['famille']: r['statut'] for r in coverage(rows)}
    # P1-82 : jamais « Non mesuré » à côté des penalties affichés ; P1-182 : sans exclusion codée, « Partiel » (comme
    # « Exclusions obtenues (non codé) » du comparatif, règle P1-170).
    assert fam['Fautes, exclusions, penalties'] == 'Partiel'
    # P1-170 : contres lus sur les tirs, interceptions et duels non codés -> « Partiel » (jamais « Non mesuré » à côté
    # des contres affichés, P1-82 ; jamais « Mesuré » à côté de « Interceptions (non codé) »).
    assert fam['Défense, duels, pression'] == 'Partiel'
    rows2, _ = load_events(CSV_NONE)
    fam2 = {r['famille']: r['statut'] for r in coverage(rows2)}
    assert fam2['Fautes, exclusions, penalties'] == 'Non mesuré'
    assert fam2['Défense, duels, pression'] == 'Non mesuré'


def test_coverage_possession_family_partial_with_turnovers_only():
    """P1-85 : pertes codées sans lignes « possession » -> famille « Partiel », pas « Non mesuré » à côté des pertes."""
    rows, _ = load_events('periode,chrono,equipe,joueur,type,issue,situation\n1,7:00,A,5,perte,,\n')
    fam = {r['famille']: r['statut'] for r in coverage(rows)}
    assert fam['Possessions, pertes, durée'] == 'Partiel'
    rows2, _ = load_events(CSV_NONE)
    assert {r['famille']: r['statut'] for r in coverage(rows2)}['Possessions, pertes, durée'] == 'Non mesuré'


# P1-87 : penalty codé seulement par l'issue de la possession.
CSV_POSS = """periode,chrono,equipe,joueur,type,issue,situation,joueur2,gardienne
1,7:50,A,,possession,penalty_obtenu,jeu_place,,
1,7:20,B,,possession,but,jeu_place,,
"""


def test_penalty_won_coded_on_possession_only_is_measured():
    rows, err = load_events(CSV_POSS)
    assert not err
    S = compute(rows, team_names={'A': 'Nice', 'B': 'Lille'})
    assert S['penalties_mesures'] is True
    assert S['equipes']['A']['penalties_obtenus'] == 1
    assert S['equipes']['B']['penalties_concedes'] == 1
    t = _teams(S)
    assert t['Penalties obtenus'] == ['1', '0']
    fam = {r['famille']: r['statut'] for r in coverage(rows)}
    assert fam['Fautes, exclusions, penalties'] == 'Partiel'  # mesurée (P1-87), exclusions non codées (P1-182)
    # Aucune fautive inventée : pas de faute personnelle attribuée.
    assert all('fautes_perso' not in v for v in S['joueuses'].values())


def test_defense_family_measured_only_when_all_components_coded_p1_170():
    head = 'periode,chrono,equipe,joueur,type,issue,situation\n'
    # P1-304 : duel codé pour les deux équipes (d'un seul côté -> « – » chez l'autre, P1-300 -> « Partiel »).
    rows, _ = load_events(head + '1,7:00,A,5,interception,,\n1,6:00,B,3,duel,gagne,\n1,5:00,A,4,tir,contre,\n'
                          '1,4:00,A,2,duel,gagne,\n')
    assert {r['famille']: r['statut'] for r in coverage(rows)}['Défense, duels, pression'] == 'Mesuré'
