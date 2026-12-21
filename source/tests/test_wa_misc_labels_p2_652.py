"""P2-652 : « Goal - Drive » / « Shot - Drive - Saved » / situation « Drive » (= jeu placé), « Timeout (Team) »,
« Ball under (water) » / « Ballon sous l'eau » (= perte), « Violent Action Exclusion » (= brutalité)."""
from analytics.app_bridge import merge_csv_files

HEADER = "periode,chrono,equipe,joueur,type,issue,situation\n"


def _merge(body):
    _, rows, errors, _ = merge_csv_files([("pbp.csv", (HEADER + body).encode())], conflicts=[])
    return rows, errors


def test_drive_after_shot_or_in_situation_column_is_placed_play():
    rows, errors = _merge("1,7:00,A,5,Goal - Drive,,\n1,6:00,B,4,Shot - Drive - Saved,,\n1,5:00,A,6,Shot,Goal,Drive\n")
    assert errors == []
    assert [(r['type'], r['issue'], r['situation']) for r in rows] == [
        ('tir', 'but', 'jeu_place'), ('tir', 'arret', 'jeu_place'), ('tir', 'but', 'jeu_place')]


def test_drive_contradicting_situation_column_is_refused():
    rows, errors = _merge("1,7:00,A,5,Goal - Drive,,superiorite\n")
    assert rows == [] and len(errors) == 1


def test_team_timeout_ball_under_and_violent_action_exclusion():
    rows, errors = _merge("1,7:00,A,,Timeout (Team),,\n1,6:00,B,4,Ball Under Water,,\n1,5:00,A,6,Ballon sous l'eau,,\n"
                          "1,4:00,B,8,Violent Action Exclusion,,\n")
    assert errors == []
    assert [(r['equipe'], r['type']) for r in rows] == [
        ('A', 'temps_mort'), ('B', 'perte'), ('A', 'perte'), ('B', 'exclusion'), ('B', 'penalty_concede')]
    assert rows[3]['note'].startswith('brutalité')
