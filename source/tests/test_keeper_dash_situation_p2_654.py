"""P2-654 : arrêt / but encaissé de la gardienne suivi de sa situation après un tiret (« Save - Penalty », « GK Save -
5m », « Goal Against - Penalty ») lu comme « Save (Penalty) » : tir de l'équipe ADVERSE, gardienne de la ligne."""
from analytics.app_bridge import merge_csv_files

HEADER = "periode,chrono,equipe,joueur,type,issue,situation\n"


def _merge(body):
    _, rows, errors, _ = merge_csv_files([("pbp.csv", (HEADER + body).encode())], conflicts=[])
    return rows, errors


def test_keeper_types_with_dash_situation():
    rows, errors = _merge("1,7:00,A,1,Save - Penalty,,\n1,6:00,B,13,GK Save - 5m,,\n"
                          "1,5:00,A,1,Goal Against - Penalty,,\n1,4:00,B,1,Save - Counterattack,,\n")
    assert errors == []
    assert [(r['equipe'], r['gardienne'], r['type'], r['issue'], r['situation']) for r in rows] == [
        ('B', '1', 'tir', 'arret', 'penalty'), ('A', '13', 'tir', 'arret', 'penalty'),
        ('B', '1', 'tir', 'but', 'penalty'), ('A', '1', 'tir', 'arret', 'contre_attaque')]


def test_keeper_dash_numbers_situation_still_refused_and_unknown_tail_unchanged():
    rows, errors = _merge("1,7:00,A,1,Save - Extra Player,,\n1,6:00,A,1,Save - Foo,,\n1,5:00,A,1,Save - Penalty,,centre\n")
    assert rows == [] and len(errors) == 3
    assert 'supériorité' in errors[0]
