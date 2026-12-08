"""P1-242 : exclusions codées, colonne situation jamais utilisée pour les surnombres, but juste après une exclusion
adverse -> buts en supériorité (et encaissés en infériorité par l'adversaire) non mesurés, jamais « 0/2 · 0 % »."""
from analytics.cli import generate_report
from analytics import events as ev
from analytics.pool import Pool
from analytics.stats_export import periods_csv, players_csv, teams_csv

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation\n'
# A marque 10 s après une exclusion de B (situation non saisie) ; B tire sans marquer après une exclusion de A.
CSV = HEAD + ('1,7:00,B,5,exclusion,,\n1,6:50,A,7,tir,but,\n1,5:00,A,3,exclusion,,\n1,4:45,B,2,tir,arret,\n'
              '2,6:00,B,4,exclusion,,\n2,3:00,A,8,tir,but,\n')


def _stats(text):
    rows, errors = ev.load_events(text)
    assert not errors
    return ev.compute(rows, Pool.for_category('femmes'), {'A': 'Lyon', 'B': 'Nice'})


def test_goal_right_after_opponent_exclusion_makes_superiority_goals_unknown():
    S = _stats(CSV)
    assert S['equipes']['A']['sup_buts_inconnus'] is True
    assert S['equipes']['B']['sup_buts_inconnus'] is False  # aucun but de B après une exclusion de A : 0 exact
    html, _ = generate_report(CSV)
    assert 'supériorité</div><div class="v">–/2 · buts non codés' in html
    assert 'supériorité</div><div class="v">0/2' not in html
    assert 'supériorité</div><div class="v">0/1 · 0 %' in html  # B : mesuré
    # Infériorité de B = supériorité de A : buts encaissés inconnus ; celle de A reste mesurée.
    assert 'infériorité défendue</div><div class="v">–/2 · buts encaissés non codés' in html
    assert 'infériorité défendue</div><div class="v">1/1 · 100 %' in html
    assert 'id="butsSurnombreNonCodes"' in html
    assert 'convertit 0/2' not in html and 'obtient 2 occasions de supériorité' in html


def test_exports_leave_unknown_surplus_goals_empty():
    S = _stats(CSV)
    team = {r.split(',')[0]: r.split(',')[1:] for r in teams_csv(S).strip().split('\n')}
    assert team['Supériorités (occasions)'] == ['2', '1']
    assert team['Buts en supériorité'] == ['', '0']
    assert team['Supériorité %'] == ['', '0']
    assert team['Buts encaissés en infériorité'] == ['0', '']
    header, *lines = players_csv(S).strip().split('\n')
    col = header.split(',').index('buts_superiorite')
    assert all(line.split(',')[col] == '' for line in lines)
    per_header, *per = periods_csv(S).strip().split('\n')
    sup = per_header.split(',').index('sup_buts')
    assert {line.split(',')[sup] for line in per if line.startswith('Lyon')} == {''}


def test_coded_superiority_situation_keeps_goals_measured():
    text = CSV.replace('1,6:50,A,7,tir,but,', '1,6:50,A,7,tir,but,superiorite')
    S = _stats(text)
    assert not S['equipes']['A']['sup_buts_inconnus'] and not S['equipes']['B']['sup_buts_inconnus']
    assert S['equipes']['A']['sup_buts'] == 1
    html, _ = generate_report(text)
    assert 'butsSurnombreNonCodes' not in html


def test_goal_outside_the_20_s_window_keeps_zero():
    S = _stats(HEAD + '1,7:00,B,5,exclusion,,\n1,6:30,A,7,tir,but,\n')
    assert S['equipes']['A']['sup_buts_inconnus'] is False
    assert S['equipes']['A']['sup_buts'] == 0 and S['equipes']['A']['sup_occasions'] == 1
