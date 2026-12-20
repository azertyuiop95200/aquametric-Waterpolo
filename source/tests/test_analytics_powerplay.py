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
    assert B['sup_occasions'] == 2 and B['sup_buts'] == 2 and B['sup_pct'] == 100.0
    assert A['inf_occasions'] == 2 and A['inf_buts_encaisses'] == 2 and A['inf_pct_defendu'] == 0.0
    # Côté A : une exclusion de B, aucun but : 1 occasion, 0 %.
    assert A['sup_occasions'] == 1 and A['sup_pct'] == 0.0
    assert B['inf_pct_defendu'] == 100.0


def test_missing_exclusion_is_flagged_in_coherence_checks():
    events, _ = load_events(CSV)
    S = compute(events)
    assert any("2 but(s) en supériorité pour 1 supériorité(s) codée(s)" in i for i in S['coherence'])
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
    # R105 : lignes non codées retirées du tableau, nommées dans la note « non mesurés » (jamais 0)
    assert '<tr><td>Contres</td>' not in html and 'Non mesurés dans ce match' in html and 'Contres' in html
    assert '<tr><td>Arrêts (tirs cadrés adverses)</td><td>1</td><td>0</td></tr>' in html
    assert 'Aucune ligne « possession » codée' in html
    full, _ = generate_report('periode,chrono,equipe,joueur,type,issue,situation\n1,7:10,A,,possession,but,\n1,7:00,A,5,tir,but,\n')
    assert 'Aucune ligne « possession » codée' not in full and '— possessions</div><div class="v">1<' in full


def test_player_table_marks_uncoded_columns():
    from analytics.cli import generate_report
    html, _ = generate_report('periode,chrono,equipe,joueur,type,issue,situation\n1,7:00,A,5,tir,but,\n1,6:00,A,5,interception,,\n')
    row = html[html.find('id="joueuses"'):]
    row = row[row.find('#5</b>'):]
    row = row[:row.find('</tr>')]
    # Interception codée -> 1 ; contres jamais codés -> « – » (data-v=-999), pas 0.
    assert '<td data-v="1" class="z">1</td>' in row and row.count('data-v="-999"') >= 4
