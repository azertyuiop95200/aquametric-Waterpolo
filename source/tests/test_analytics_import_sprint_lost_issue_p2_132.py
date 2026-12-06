"""P2-132 : « Sprint » / « Swim off » + issue « Lost » / « Perdu » = sprint GAGNÉ par l'autre équipe (avant : ligne rejetée
« coder l'équipe qui GAGNE le sprint »). Même lecture que le type « Sprint lost » (P1-143), dédoublonnage compris."""
from analytics.app_bridge import merge_csv_files
from analytics.events import compute


def test_sprint_with_lost_issue_is_won_by_the_other_team():
    text = "Period,Clock,Team,Cap,Event,Result\n1,8:00,A,3,Swim off,Lost\n2,8:00,B,6,Sprint,Perdu\n3,8:00,A,4,Sprint,Won\n"
    _, parsed, errors, _ = merge_csv_files([("x.csv", text)])
    assert errors == []
    assert [(e['periode'], e['equipe'], e['joueur'], e['issue'], e['note']) for e in parsed] == [
        (1, 'B', '', '', 'sprint perdu par 3'), (2, 'A', '', '', 'sprint perdu par 6'), (3, 'A', '4', 'gagne', '')]
    teams = compute(parsed)['equipes']
    assert teams['A']['sprints'] == 2 and teams['B']['sprints'] == 1


def test_lost_sprint_and_won_sprint_of_the_other_team_count_once():
    a = "periode,chrono,equipe,joueur,type,issue\n1,8:00,A,3,Sprint,Perdu\n"
    b = "periode,chrono,equipe,joueur,type,issue\n1,8:00,B,5,Sprint,\n"
    _, parsed, errors, _ = merge_csv_files([("a.csv", a), ("b.csv", b)])
    assert errors == [] and len(parsed) == 1 and parsed[0]['equipe'] == 'B'
    assert compute(parsed)['equipes']['B']['sprints'] == 1
