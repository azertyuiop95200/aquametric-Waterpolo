"""P2-786 : bonnet LETTRÉ + nom dans la même case (« 1A Dupont », « Dupont (1A) ») ou + marque de gardienne (« 1A GK »)
= bonnet « 1A », comme « 7 Dupont » = bonnet 7 (P1-153). « 1 A Dupont » (espace : équipe A ?) reste tel quel."""
from analytics import app_bridge


def test_lettered_cap_with_name_is_split():
    assert app_bridge.split_cap_name("1A Dupont") == ("1A", "Dupont")
    assert app_bridge.split_cap_name("#1-b - Martin") == ("1B", "Martin")
    assert app_bridge.split_cap_name("Dupont (1A)") == ("1A", "Dupont")
    assert app_bridge.split_cap_name("Dupont #1b") == ("1B", "Dupont")
    assert app_bridge.split_cap_name("1A GK") == ("1A", "")
    assert app_bridge.split_cap_name("1B (GK)") == ("1B", "")
    assert app_bridge._cap_label("1B (GK)") == "1B"


def test_ambiguous_spellings_are_not_guessed():
    assert app_bridge.split_cap_name("1 A Dupont") == ("1 A Dupont", "")
    assert app_bridge.split_cap_name("1Abby") == ("1Abby", "")
    assert app_bridge.split_cap_name("7-Annie") == ("7", "Annie")  # bonnet 7 nommé Annie (inchangé)


def test_lettered_cap_name_merges_with_plain_lettered_cap():
    text = ("periode,chrono,equipe,bonnet,type,issue\n1,7:00,A,1A Dupont,tir,but\n1,6:00,A,1a,tir,arrete\n"
            "1,5:00,A,1A GK,tir,but\n1,4:00,A,1,tir,but\n")
    _, rows, errors, _ = app_bridge.merge_csv_files([("m.csv", text.encode())])
    assert not errors
    assert [r["joueur"] for r in rows] == ["1A", "1A", "1A", "1"]
    assert rows[0]["nom"] == "Dupont"
