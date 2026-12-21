"""P2-785 : « 7 O'Neil » / « 7 D’Amico » (nom à apostrophe après la 1re lettre) = bonnet 7 nommé, comme « 7 Dupont »."""
from analytics import app_bridge


def test_apostrophe_names_split_from_cap():
    assert app_bridge.split_cap_name("7 O'Neil") == ("7", "O'Neil")
    assert app_bridge.split_cap_name("#7 - D’Amico") == ("7", "D’Amico")
    assert app_bridge.split_cap_name("7 O'") == ("7 O'", "")  # pas de nom réel : inchangé


def test_apostrophe_name_merges_with_plain_cap():
    text = "periode,chrono,equipe,bonnet,type,issue\n1,7:00,A,7 O'Neil,tir,but\n1,6:00,A,7,tir,arrete\n"
    _, rows, errors, _ = app_bridge.merge_csv_files([("m.csv", text.encode())])
    assert not errors
    assert [r["joueur"] for r in rows] == ["7", "7"]
    assert rows[0]["nom"] == "O'Neil"
