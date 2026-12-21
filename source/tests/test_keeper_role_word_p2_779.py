"""P2-779 : « GK » / « Goalie » / « Gardienne » à la place du bonnet de la gardienne : rôle, jamais une gardienne nommée."""
from analytics import app_bridge


def _import(lines):
    _, rows, errors, _ = app_bridge.merge_csv_files([("m.csv", "\n".join(lines).encode())])
    return rows, errors


def test_role_word_in_keeper_column_not_a_keeper():
    rows, errors = _import(["periode,chrono,equipe,bonnet,type,issue,gardienne",
                            "1,7:00,A,5,tir,arret,GK", "1,6:00,A,6,tir,arret,1", "1,5:00,A,7,tir,but,Goalie"])
    assert errors == []
    assert [r['gardienne'] for r in rows] == ['', '1', '']
    assert "« GK » écrit au lieu du bonnet" in rows[0]['note']
    assert "gardienne non identifiée" in rows[2]['note']


def test_role_word_on_save_line_keeps_the_save():
    rows, errors = _import(["periode,chrono,equipe,bonnet,type,issue", "1,7:00,A,GK,save,"])
    assert errors == []
    assert (rows[0]['equipe'], rows[0]['type'], rows[0]['issue'], rows[0]['gardienne']) == ('B', 'tir', 'arret', '')
    assert "gardienne non identifiée" in rows[0]['note']


def test_real_keeper_names_untouched():
    rows, _ = _import(["periode,chrono,equipe,bonnet,type,issue,gardienne", "1,7:00,A,5,tir,but,1 Martin"])
    assert (rows[0]['gardienne'], rows[0]['nom_gardienne']) == ('1', 'Martin')
    assert not rows[0].get('note')
