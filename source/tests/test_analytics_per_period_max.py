"""P1-86 : action codée d'une façon en P1 et d'une autre en P2 -> total d'équipe = somme des périodes, jamais moins."""
from analytics.events import compute, load_events

CSV = """periode,chrono,equipe,joueur,type,issue,situation,joueur2,gardienne
1,7:30,A,5,tir,arret,jeu_place,,
1,7:00,A,3,perte,,,,
1,6:00,A,4,perte,,,,
1,5:00,A,2,contre,,,,
1,4:00,B,7,penalty_concede,,,,
1,3:00,A,6,tir,but,superiorite,,
1,2:00,A,6,tir,but,contre_attaque,,
2,7:50,A,,possession,perte,jeu_place,,
2,7:00,A,,possession,perte,jeu_place,,
2,6:00,A,,possession,perte,jeu_place,,
2,5:00,B,6,tir,contre,jeu_place,,
2,4:00,A,8,tir,but,penalty,,
2,3:00,A,,possession,but,superiorite,,
2,2:00,A,,possession,but,contre_attaque,,
"""


def test_team_totals_add_up_period_by_period():
    rows, err = load_events(CSV)
    assert not err
    A = compute(rows)['equipes']['A']
    assert A['pertes'] == 5 == sum(r['pertes'] for r in A['par_periode'].values())
    assert A['contres'] == 2
    assert A['penalties_obtenus'] == 2
    assert A['sup_buts'] == 2 == sum(r['sup_buts'] for r in A['par_periode'].values())
    assert A['contre_attaques_buts'] == 2
    assert A['transitions']['contre_attaques_buts'] == 2
    B = compute(rows)['equipes']['B']
    assert B['penalties_concedes'] == 2
    assert B['inf_buts_encaisses'] == 2


def test_same_action_coded_twice_in_one_period_is_counted_once():
    csv = """periode,chrono,equipe,joueur,type,issue,situation,joueur2,gardienne
1,7:50,A,,possession,perte,jeu_place,,
1,7:40,A,3,perte,,,,
2,7:50,A,,possession,perte,jeu_place,,
2,7:40,A,3,perte,,,,
"""
    rows, _ = load_events(csv)
    assert compute(rows)['equipes']['A']['pertes'] == 2


def test_ratios_per_possession_only_over_periods_with_coded_possessions():
    """P1-88 : pertes d'une période sans possession codée ne gonflent plus le % de pertes (avant : 200 %)."""
    from analytics.report import build
    csv = """periode,chrono,equipe,joueur,type,issue,situation,joueur2,gardienne
1,7:00,A,3,perte,,,,
1,6:00,A,4,perte,,,,
1,5:00,A,4,perte,,,,
1,4:00,A,5,tir,but,jeu_place,,
2,7:50,A,,possession,perte,jeu_place,,
2,7:00,A,,possession,but,jeu_place,,
2,6:50,A,6,tir,but,jeu_place,,
"""
    rows, err = load_events(csv)
    assert not err
    S = compute(rows, team_names={'A': 'Nice', 'B': 'Lille'})
    A = S['equipes']['A']
    assert A['pertes'] == 4
    assert A['pertes_perimetre_possessions'] == 1
    assert A['pct_pertes'] == 50.0
    assert A['buts_par_possession'] == 0.5
    assert A['tirs_par_possession'] == 0.5
    # P2-212 : les 3 pertes de P1 (sans possession codée) sont signalées hors du %.
    assert ('50 % de ses possessions codées (1 perte sur 2 possessions ; 3 autres pertes codées dans des périodes sans '
            'possession codée, hors de ce %)') in build(S)


def test_more_losses_than_possessions_hides_the_rate():
    csv = """periode,chrono,equipe,joueur,type,issue,situation,joueur2,gardienne
1,7:50,A,,possession,tir_rate,jeu_place,,
1,7:00,A,3,perte,,,,
1,6:00,A,4,perte,,,,
"""
    rows, _ = load_events(csv)
    assert compute(rows)['equipes']['A']['pct_pertes'] is None
