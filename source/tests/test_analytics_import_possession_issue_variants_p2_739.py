"""P2-739 : fins de possession écrites comme sur une feuille de match (« Exclusion provoquée », « Tir arrêté »,
« Temps écoulé », « Fin de période », « Interception », « Mauvaise passe ») : avant « issue de possession inconnue ».
« Exclusion », « Penalty », « Tir » seuls (sens ou issue inconnus) restent refusés AVEC leur raison."""
import pytest

from analytics import app_bridge


def _merge(issue):
    text = f"periode,chrono,equipe,bonnet,type,issue\n1,7:00,A,5,possession,{issue}\n"
    out, rows, errors, _ = app_bridge.merge_csv_files([("f.csv", text.encode())])
    return [r.split(",") for r in out.splitlines()[1:]], errors


@pytest.mark.parametrize("issue,expected", [
    ("Exclusion provoquée", "exclusion_obtenue"), ("Penalty provoqué", "penalty_obtenu"),
    ("Tir manqué", "tir_rate"), ("Tir arrêté", "tir_rate"), ("Arrêt", "tir_rate"), ("Hors cadre", "tir_rate"),
    ("Contrée", "tir_rate"), ("Temps écoulé", "fin_30s"), ("30 s", "fin_30s"), ("Fin de période", "fin_periode"),
    ("Fin du quart", "fin_periode"), ("Interception", "perte"), ("Mauvaise passe", "perte"),
    ("Faute offensive", "perte"), ("But", "but"), ("Tir raté", "tir_rate"),
])
def test_possession_end_variants_read(issue, expected):
    rows, errors = _merge(issue)
    assert errors == [] and rows[0][4] == "possession" and rows[0][5] == expected


@pytest.mark.parametrize("issue,reason", [
    ("Exclusion", "exclusion offensive"), ("Penalty", "penalty obtenu"), ("Tir", "tir marqué ou raté ?"),
])
def test_ambiguous_possession_end_refused_with_reason(issue, reason):
    rows, errors = _merge(issue)
    assert rows == [] and reason in errors[0] and "inconnue" not in errors[0]


def test_unknown_possession_end_still_unknown():
    rows, errors = _merge("Contre-attaque")
    assert rows == [] and "issue de possession inconnue" in errors[0]


def test_possession_rates_use_read_variants():
    text = ("periode,chrono,equipe,bonnet,type,issue\n1,7:00,A,5,possession,Interception\n"
            "1,6:30,A,5,possession,Tir arrêté\n1,6:00,A,5,possession,But\n1,5:30,A,5,tir,but\n")
    out, rows, errors, _ = app_bridge.merge_csv_files([("f.csv", text.encode())])
    assert errors == []
    assert [r["issue"] for r in rows if r["type"] == "possession"] == ["perte", "tir_rate", "but"]
