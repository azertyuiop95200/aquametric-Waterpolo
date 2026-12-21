"""P2-656 : zone du tir écrite après le tir / le but dans la case type (« Goal - Outside », « Shot - Outside - Saved »,
« Goal - Perimeter », « Shot (Wing) - Missed ») = tir de cette zone + issue ; « Steal - Ball » / « Ball Steal » =
interception. Issue contradictoire = refus (jamais tranché)."""
from analytics.app_bridge import merge_csv_files

HEADER = "periode,chrono,equipe,joueur,type,issue,situation\n"


def _merge(body):
    _, rows, errors, _ = merge_csv_files([("pbp.csv", (HEADER + body).encode())], conflicts=[])
    return rows, errors


def test_zone_after_shot_or_goal():
    rows, errors = _merge("1,7:00,A,5,Goal - Outside,,\n1,6:00,A,5,Shot - Outside - Saved,,\n"
                          "1,5:00,B,3,Goal - Perimeter,,\n1,4:00,B,4,Shot (Wing) - Missed,,\n"
                          "1,3:00,A,6,Shot - Outside,Blocked,\n1,2:00,A,7,Shot - Point - Post,,\n")
    assert errors == []
    assert [(r['type'], r['issue'], r['zone'], r['situation']) for r in rows] == [
        ('tir', 'but', 'extérieur', 'jeu_place'), ('tir', 'arret', 'extérieur', 'jeu_place'),
        ('tir', 'but', 'extérieur', 'jeu_place'), ('tir', 'hors_cadre', 'aile', 'jeu_place'),
        ('tir', 'contre', 'extérieur', 'jeu_place'),
        ('tir', 'poteau', 'extérieur axe', 'jeu_place')]  # P1-895 : « point » anglais = poste 3, pas la « pointe » (2 m)


def test_zone_without_issue_or_contradicted_is_refused():
    rows, errors = _merge("1,7:00,A,5,Shot - Outside,,\n1,6:00,A,5,Goal - Outside,Saved,\n")
    assert rows == [] and len(errors) == 2
    assert 'sans issue' in str(errors[0])


def test_steal_ball_is_interception():
    rows, errors = _merge("1,7:00,A,5,Steal - Ball,,\n1,6:00,B,2,Ball Steal,,\n")
    assert errors == []
    assert [(r['equipe'], r['type']) for r in rows] == [('A', 'interception'), ('B', 'interception')]
