"""Import : faute obtenue codée comme type (« Penalty obtenu », « Exclusion drawn ») -> faute de l'autre équipe (P2-91)."""
from analytics.app_bridge import merge_csv_files


def _rows(body):
    _, parsed, errors, _ = merge_csv_files([("m.csv", "periode,chrono,equipe,joueur,type,issue,joueur2\n" + body)])
    return parsed, errors


def test_earned_penalty_and_exclusion_become_other_team_fouls_drawn_by_player():
    parsed, errors = _rows("1,7:00,A,5,Penalty obtenu,,\n1,6:00,B,9,Exclusion drawn,,\n2,5:00,A,3,Exclusion provoquée,,\n")
    assert not errors, errors
    got = [(e['equipe'], e['type'], e.get('joueur') or '', e.get('joueur2') or '') for e in parsed]
    assert got == [('B', 'penalty_concede', '', '5'), ('A', 'exclusion', '', '9'), ('B', 'exclusion', '', '3')]


def test_earned_foul_with_second_player_or_issue_is_not_rewritten():
    parsed, errors = _rows("1,7:00,A,5,Penalty obtenu,,8\n1,6:00,A,5,Exclusion obtenue,but,\n")
    assert parsed == [] and len(errors) == 2


def test_committed_fouls_unchanged():
    parsed, errors = _rows("1,7:00,A,5,exclusion,,\n1,6:00,B,2,penalty_concede,,\n")
    assert not errors
    assert [(e['equipe'], e['type'], e.get('joueur')) for e in parsed] == [('A', 'exclusion', '5'), ('B', 'penalty_concede', '2')]
