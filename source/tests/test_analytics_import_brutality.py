"""Import : « Brutality » = exclusion + penalty concédé de la même équipe au même instant (P2-92)."""
from analytics.app_bridge import merge_csv_files


def test_brutality_gives_exclusion_and_penalty_conceded():
    text = "periode,chrono,equipe,joueur,type,issue,joueur2\n3,2:10,B,6,Brutality,,4\n"
    _, parsed, errors, dup = merge_csv_files([("m.csv", text)])
    assert not errors and dup == 0, errors
    got = sorted((e['equipe'], e['type'], e.get('joueur'), e.get('joueur2'), e['periode']) for e in parsed)
    assert got == [('B', 'exclusion', '6', '4', 3), ('B', 'penalty_concede', '6', '4', 3)]
    assert all('brutalité' in (e.get('note') or '') for e in parsed)


def test_brutality_with_issue_is_rejected():
    text = "periode,chrono,equipe,joueur,type,issue\n3,2:10,B,6,Brutalité,but\n"
    _, parsed, errors, _ = merge_csv_files([("m.csv", text)])
    assert parsed == [] and len(errors) == 1
