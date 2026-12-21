"""Supériorité / infériorité : jamais plus de buts que d'occasions (taux > 100 % ou défense négative)."""
from analytics.events import compute, load_events

CSV = """periode,chrono,equipe,joueur,type,issue,situation
1,7:00,A,5,exclusion,,
1,6:40,B,4,tir,but,superiorite
1,5:00,B,9,tir,but,superiorite
1,4:00,B,2,exclusion,,
1,3:40,A,7,tir,arret,superiorite
"""


def test_goals_in_superiority_imply_at_least_as_many_occasions():
    events, errors = load_events(CSV)
    assert not errors
    S = compute(events)
    B, A = S['equipes']['B'], S['equipes']['A']
    # Une seule exclusion de A codée, mais B marque deux fois en supériorité : 2 occasions au moins.
    # P1-259 : ce compte relevé est un plancher -> % non mesuré (avant : « 100 % » / « 0 % » affirmés), jamais > 100 %.
    assert B['sup_occasions'] == 2 and B['sup_buts'] == 2 and B['sup_pct'] is None and B['sup_occasions_plancher']
    assert A['inf_occasions'] == 2 and A['inf_buts_encaisses'] == 2 and A['inf_pct_defendu'] is None
    assert A['inf_occasions_plancher'] and not A['sup_occasions_plancher'] and not B['inf_occasions_plancher']
    # Côté A : une exclusion de B, aucun but : 1 occasion, 0 %.
    assert A['sup_occasions'] == 1 and A['sup_pct'] == 0.0
    assert B['inf_pct_defendu'] == 100.0


def test_missing_exclusion_is_flagged_in_coherence_checks():
    events, _ = load_events(CSV)
    S = compute(events)
    assert any("2 buts en supériorité pour 1 supériorité codée" in i for i in S['coherence'])
    assert not any(i.startswith("Équipe A : ") and "supériorité codée" in i for i in S['coherence'])


def test_turnovers_coded_only_as_possession_outcome_are_not_zero():
    import pytest
    from analytics.events import compute, load_events
    head = 'periode,chrono,equipe,joueur,type,issue,situation\n'
    # A : 2 pertes codées seulement en issue de possession ; B : 1 perte codée des deux façons (même perte).
    rows, err = load_events(head + '1,7:30,A,,possession,perte,\n1,7:00,B,,possession,perte,\n1,6:59,B,4,perte,,\n'
                            '1,6:30,A,,possession,perte,\n1,6:00,A,,possession,but,\n1,5:50,A,3,tir,but,\n')
    assert not err
    S = compute(rows)
    A, B = S['equipes']['A'], S['equipes']['B']
    assert A['pertes'] == 2 and A['pct_pertes'] == pytest.approx(200 / 3)
    assert B['pertes'] == 1  # jamais la somme des deux codages
    assert A['par_periode'][1]['pertes'] == 2


def test_comparison_marks_never_coded_event_types_instead_of_zero():
    from analytics.cli import generate_report
    html, err = generate_report('periode,chrono,equipe,joueur,type,issue,situation\n1,7:00,A,5,tir,but,\n'
                                '1,6:00,B,4,tir,arret,\n1,5:00,A,3,interception,,\n')
    assert not err
    assert 'Possessions (non codé)' in html and 'Sprints gagnés (non codé)' in html
    assert 'Interceptions (non codé)' not in html and '>Interceptions<' in html


def test_defense_period_and_possession_sections_mark_uncoded_types():
    from analytics.cli import generate_report
    html, _ = generate_report('periode,chrono,equipe,joueur,type,issue,situation\n1,7:00,A,5,tir,but,\n1,6:00,B,4,tir,arret,\n')
    assert '<tr><td>Contres</td><td>–</td><td>–</td></tr>' in html
    assert '<tr><td>Arrêts (tirs cadrés adverses)</td><td>1</td><td>0</td></tr>' in html
    assert 'Aucune ligne « possession » codée' in html
    full, _ = generate_report('periode,chrono,equipe,joueur,type,issue,situation\n1,7:10,A,,possession,but,\n1,7:00,A,5,tir,but,\n')
    assert 'Aucune ligne « possession » codée' not in full and '— possessions</div><div class="v">1<' in full


def test_player_table_marks_uncoded_columns():
    from analytics.cli import generate_report
    html, _ = generate_report('periode,chrono,equipe,joueur,type,issue,situation\n1,7:00,A,5,tir,but,\n1,6:00,A,5,interception,,\n')
    row = html[html.find('id="joueuses"'):]
    row = row[row.find('#5</td>'):]
    row = row[:row.find('</tr>')]
    # Interception codée -> 1 ; contres jamais codés -> « – » (data-v=-999), pas 0.
    assert '<td data-v="1">1</td>' in row and row.count('data-v="-999">–') >= 6


def test_powerplay_per_period_matches_team_rule():
    """P2-37 : supériorité par période (buts / occasions), même règle que le total d'équipe."""
    from analytics import events as ev2
    rows, errors = ev2.load_events('periode,chrono,equipe,joueur,type,issue,situation\n'
                                   '1,7:00,B,5,exclusion,,\n1,6:50,A,4,tir,but,superiorite\n1,5:00,B,6,exclusion,,\n'
                                   '2,6:00,A,4,tir,but,superiorite\n')
    assert not errors, errors
    S = ev2.compute(rows)
    pp = S['equipes']['A']['par_periode']
    assert (pp[1]['sup_buts'], pp[1]['sup_occasions']) == (1, 2)
    assert (pp[2]['sup_buts'], pp[2]['sup_occasions']) == (1, 1)  # but sans exclusion codée : au moins 1 occasion
    assert sum(r['sup_buts'] for r in pp.values()) == S['equipes']['A']['sup_buts']


def test_saves_per_period():
    # P2-42 : arrêts de la gardienne / tirs cadrés adverses, par période.
    from analytics.cli import generate_report
    body = ('periode,chrono,equipe,joueur,type,issue\n1,7:00,B,4,tir,arret\n1,6:00,B,4,tir,but\n1,5:00,B,4,tir,hors_cadre\n'
            '2,7:00,B,5,tir,arret\n')
    rows, errors = load_events(body)
    assert not errors
    pp = compute(rows)['equipes']['A']['par_periode']
    assert (pp[1]['arrets'], pp[1]['cadres_adverses']) == (1, 2)
    assert (pp[2]['arrets'], pp[2]['cadres_adverses']) == (1, 1)
    html, _ = generate_report(body)
    assert '>Arrêts</th>' in html and '<td>1/2</td>' in html


def test_occasions_counted_period_by_period_like_period_table():
    """P1-127 : possessions 6c5 codées en Q1 seulement, exclusions seules en Q2 -> total = somme des périodes."""
    csv = ("periode,chrono,equipe,joueur,type,issue,situation\n"
           "1,7:00,A,,possession,tir_rate,superiorite\n"
           "1,6:00,A,,possession,perte,superiorite\n"
           "2,7:00,B,3,exclusion,,\n"
           "2,6:30,A,4,tir,but,superiorite\n"
           "2,5:00,B,5,exclusion,,\n"
           "2,4:00,B,6,exclusion,,\n")
    events, errors = load_events(csv)
    assert not errors
    S = compute(events)
    A, B = S['equipes']['A'], S['equipes']['B']
    per = A['par_periode']
    assert (per[1]['sup_buts'], per[1]['sup_occasions']) == (0, 2)
    assert (per[2]['sup_buts'], per[2]['sup_occasions']) == (1, 3)
    # Avant : 1/2 (possessions 6c5 du match entier, exclusions de Q2 ignorées).
    assert (A['sup_buts'], A['sup_occasions']) == (1, 5) and A['sup_pct'] == 20.0
    assert (B['inf_buts_encaisses'], B['inf_occasions']) == (1, 5) and B['inf_pct_defendu'] == 80.0


def test_missing_exclusion_flagged_per_period():
    """P1-127 : buts en supériorité d'une période sans exclusion codée signalés même si une autre période en a plus."""
    csv = ("periode,chrono,equipe,joueur,type,issue,situation\n"
           "1,6:30,A,4,tir,but,superiorite\n"
           "2,7:00,B,3,exclusion,,\n"
           "2,5:00,B,5,exclusion,,\n")
    events, errors = load_events(csv)
    assert not errors
    S = compute(events)
    assert S['equipes']['A']['sup_occasions'] == 3
    assert any("1 but en supériorité" in i for i in S['coherence'])


def test_missing_exclusion_message_names_the_period_not_match_totals():
    """P1-161 : P1 a 3 exclusions adverses et 0 but, P2 2 buts pour 1 exclusion -> le message cite la P2 seule."""
    csv = ("periode,chrono,equipe,joueur,type,issue,situation\n"
           "1,7:00,B,3,exclusion,,\n1,6:00,B,4,exclusion,,\n1,5:00,B,5,exclusion,,\n"
           "2,7:00,B,3,exclusion,,\n2,6:50,A,4,tir,but,superiorite\n2,3:00,A,5,tir,but,superiorite\n")
    events, errors = load_events(csv)
    assert not errors
    msgs = [i for i in compute(events)['coherence'] if 'en supériorité pour' in i]
    assert len(msgs) == 1
    assert 'P2 : 2 buts en supériorité pour 1 supériorité codée' in msgs[0] and 'P1 :' not in msgs[0]
