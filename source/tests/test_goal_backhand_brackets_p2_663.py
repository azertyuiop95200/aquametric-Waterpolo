"""P2-663 : « But (revers) » et « But de revers » refusés « type inconnu » alors que « But (lob) », « But revers » et
« Goal (Backhand) » étaient lus : but de la ligne, technique « revers » en note."""
from analytics.app_bridge import merge_csv_files

HEADER = "periode,chrono,equipe,joueur,type,issue,situation\n"


def test_goal_backhand_spellings():
    body = "1,7:00,A,5,But (revers),,\n1,6:00,A,6,But de revers,,\n1,5:00,A,7,Goal (Backhand),,\n"
    _, rows, errors, _ = merge_csv_files([("pbp.csv", (HEADER + body).encode())], conflicts=[])
    assert errors == []
    assert [(r['type'], r['issue'], r['note']) for r in rows] == [('tir', 'but', 'revers')] * 3


def test_backhand_shot_without_outcome_still_refused():
    _, rows, errors, _ = merge_csv_files([("pbp.csv", (HEADER + "1,7:00,A,5,Tir de revers,,\n").encode())],
                                         conflicts=[])
    assert rows == [] and len(errors) == 1 and 'sans issue' in errors[0]
