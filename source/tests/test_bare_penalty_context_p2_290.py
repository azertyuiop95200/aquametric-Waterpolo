"""P2-290 : ligne « penalty » sans issue tranchée par le tir de penalty codé au même instant (avant : toujours rejetée)."""
from analytics.app_bridge import merge_csv_files

HEAD = "periode,chrono,equipe,joueur,type,issue,situation\n"


def _merge(*files):
    conflicts = []
    text, parsed, errors, _ = merge_csv_files([(f"f{i}.csv", (HEAD + body).encode()) for i, body in enumerate(files)],
                                              conflicts=conflicts)
    return parsed, errors, conflicts


def _fouls(parsed):
    return [e for e in parsed if e['type'] == 'penalty_concede']


def test_penalty_then_opponent_penalty_shot_is_conceded():
    parsed, errors, conflicts = _merge("1,2:10,A,8,penalty,,\n1,2:10,B,6,tir,but,penalty\n")
    assert errors == []
    (foul,) = _fouls(parsed)
    assert foul['equipe'] == 'A' and foul['joueur'] == '8' and not foul['joueur2']
    assert any('penalty concédé' in c and '#8' in c and 'à vérifier' in c for c in conflicts)


def test_penalty_then_same_team_penalty_shot_is_drawn():
    parsed, errors, conflicts = _merge("2,4:00,A,3,penalty,,\n2,4:00,A,5,tir,arret,penalty\n")
    assert errors == []
    (foul,) = _fouls(parsed)
    assert foul['equipe'] == 'B' and foul['joueur2'] == '3' and not foul['joueur']
    assert any('penalty obtenu' in c and 'provoqué par #3' in c for c in conflicts)


def test_penalty_shot_in_another_file_also_resolves():
    parsed, errors, _ = _merge("1,2:10,A,8,penalty,,\n", "1,2:10,B,6,tir,but,penalty\n")
    assert errors == [] and len(_fouls(parsed)) == 1


def test_without_penalty_shot_still_rejected_with_reason():
    parsed, errors, _ = _merge("1,2:10,A,8,penalty,,\n1,1:00,B,6,tir,but,penalty\n")
    assert _fouls(parsed) == []
    assert len(errors) == 1 and 'concédé ou obtenu' in errors[0] and 'aucun tir de penalty au même instant' in errors[0]


def test_two_penalty_shots_same_instant_stays_rejected():
    parsed, errors, _ = _merge("1,2:10,A,8,penalty,,\n1,2:10,B,6,tir,but,penalty\n1,2:10,A,4,tir,but,penalty\n")
    assert _fouls(parsed) == [] and 'plusieurs tirs de penalty' in errors[0]


def test_already_coded_foul_is_not_doubled_and_gets_completed():
    parsed, errors, conflicts = _merge("1,2:10,A,,penalty_concede,,\n1,2:10,A,8,penalty,,\n1,2:10,B,6,tir,but,penalty\n")
    assert errors == []
    (foul,) = _fouls(parsed)
    assert foul['joueur'] == '8'
    assert any('comptée une seule fois' in c for c in conflicts)


def test_penalty_with_shot_issue_unchanged():
    parsed, errors, _ = _merge("1,2:10,B,6,penalty,but,\n")
    assert errors == [] and parsed[0]['type'] == 'tir' and parsed[0]['situation'] == 'penalty'
