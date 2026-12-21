"""P1-235 : colonnes drapeaux de situation en CSV (« PowerPlay », « Counter attack » : 1 / 0, oui / non) : avant,
listées non lues et les buts de supériorité comptés en jeu placé."""
from analytics.app_bridge import merge_csv_files

HEAD = "periode,chrono,equipe,joueur,type,issue,PowerPlay,Counter attack,situation\n"


def _merge(body):
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([("m.csv", (HEAD + body).encode())], conflicts=conflicts)
    return [r["situation"] for r in parsed], errors, conflicts


def test_flag_columns_give_the_situation():
    sits, errors, conflicts = _merge("1,5:00,A,7,tir,but,1,0,\n1,4:00,A,7,tir,but,0,non,\n1,3:00,A,7,tir,but,,oui,\n")
    assert errors == [] and sits == ["superiorite", "jeu_place", "contre_attaque"]
    assert not any("non lues" in c for c in conflicts)


def test_contradictions_rejected():
    sits, errors, _ = _merge("1,3:00,A,7,tir,but,1,1,\n1,2:00,A,7,tir,but,oui,,jeu_place\n")
    assert sits == [] and len(errors) == 2
    assert "contradictoires" in errors[0] and "contredite" in errors[1]


def test_numbered_column_is_not_a_flag():
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([("m.csv", b"periode,chrono,equipe,joueur,type,issue,Counter\n"
                                            b"1,5:00,A,7,tir,but,1\n1,4:00,A,7,tir,but,2\n")], conflicts=conflicts)
    assert errors == [] and [r["situation"] for r in parsed] == ["jeu_place"] * 2
    assert any("Counter" in c for c in conflicts)
