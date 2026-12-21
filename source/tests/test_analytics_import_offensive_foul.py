"""P2-98 : faute offensive = perte de balle de l'équipe de la ligne ; exclusion offensive = exclusion."""
from analytics.app_bridge import merge_csv_files
from analytics.events import compute


def test_offensive_foul_is_a_turnover_of_the_coded_team():
    text = ("periode,chrono,equipe,joueur,type,issue,joueur2\n"
            "1,6:10,A,7,Offensive foul,,\n2,3:00,B,4,Faute offensive,,9\n1,5:00,A,2,Turnover foul,,\n")
    _, parsed, errors, dup = merge_csv_files([("m.csv", text)])
    assert not errors and dup == 0, errors
    got = sorted((e['periode'], e['equipe'], e['type'], e['joueur'], e['joueur2']) for e in parsed)
    assert got == [(1, 'A', 'perte', '2', ''), (1, 'A', 'perte', '7', ''), (2, 'B', 'perte', '4', '')]
    assert all('faute offensive' in e['note'] for e in parsed)
    assert any('provoquée par 9' in e['note'] for e in parsed)
    S = compute(parsed)
    assert S['equipes']['A']['pertes'] == 2 and S['equipes']['B']['pertes'] == 1
    # Jamais une faute ordinaire comptée en plus (minimum sûr).
    assert S['equipes']['A']['discipline']['fautes'] == 0


def test_offensive_exclusion_is_an_exclusion_of_the_coded_team():
    text = "periode,chrono,equipe,joueur,type,issue\n3,2:10,B,6,Offensive exclusion,\n"
    _, parsed, errors, _ = merge_csv_files([("m.csv", text)])
    assert not errors, errors
    assert [(e['equipe'], e['type'], e['joueur']) for e in parsed] == [('B', 'exclusion', '6')]
    assert 'exclusion offensive' in parsed[0]['note']
    assert compute(parsed)['equipes']['A']['exclusions_obtenues'] == 1


def test_offensive_foul_with_an_issue_is_rejected():
    text = "periode,chrono,equipe,joueur,type,issue\n1,6:10,A,7,Offensive foul,but\n"
    _, parsed, errors, _ = merge_csv_files([("m.csv", text)])
    assert parsed == [] and len(errors) == 1
