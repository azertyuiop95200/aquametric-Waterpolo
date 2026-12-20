"""P2-782 : sprint codé « W / L » ou « G / P » : gagné / perdu (sprint perdu = gagné par l'autre équipe)."""
from analytics import app_bridge


def test_sprint_letters():
    csv = ("periode,chrono,equipe,bonnet,type,issue\n1,8:00,A,5,sprint,W\n2,8:00,A,5,sprint,L\n"
           "3,8:00,B,9,sprint,G\n4,8:00,B,9,sprint,P\n")
    _, rows, errors, _ = app_bridge.merge_csv_files([("m.csv", csv.encode())])
    assert errors == []
    assert [(r['periode'], r['equipe'], r['joueur']) for r in rows] == [(1, 'A', '5'), (2, 'B', ''), (3, 'B', '9'),
                                                                        (4, 'A', '')]
    assert "sprint perdu par 5" in rows[1]['note'] and "sprint perdu par 9" in rows[3]['note']


def test_letters_only_on_sprint():
    csv = "periode,chrono,equipe,bonnet,type,issue\n1,7:00,A,5,sprint,X\n1,6:00,A,5,tir,W\n"
    _, rows, errors, _ = app_bridge.merge_csv_files([("m.csv", csv.encode())])
    assert rows == [] and len(errors) == 2
