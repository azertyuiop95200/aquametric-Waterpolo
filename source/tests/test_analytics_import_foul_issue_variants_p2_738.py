"""P2-738 : issues de faute « Grave » (= faute grave, exclusion), « Sifflée » / « Défensive » (faute ordinaire de la
joueuse de la ligne) et issues qui disent le sens ET la nature (« Commise (exclusion) », « Obtenue - penalty »,
« Ordinaire obtenue ») : avant « nature de la faute inconnue ». Rien n'est deviné : deux sens, nature inconnue ou
« Personnelle » (exclusion ou penalty ?) restent refusés."""
import pytest

from analytics import app_bridge


def _merge(issue, type_="faute"):
    text = f"periode,chrono,equipe,bonnet,type,issue\n1,7:00,A,5,{type_},{issue}\n"
    out, rows, errors, _ = app_bridge.merge_csv_files([("f.csv", text.encode())])
    return [r.split(",") for r in out.splitlines()[1:]], errors


@pytest.mark.parametrize("issue,team,type_,cap,provoker", [
    ("Grave", "A", "exclusion", "5", ""), ("Sifflée", "A", "faute", "5", ""), ("Défensive", "A", "faute", "5", ""),
    ("Commise (exclusion)", "A", "exclusion", "5", ""), ("Exclusion commise", "A", "exclusion", "5", ""),
    ("Ordinaire commise", "A", "faute", "5", ""), ("Penalty commis", "A", "penalty_concede", "5", ""),
    ("Obtenue (exclusion)", "B", "exclusion", "", "5"), ("Obtenue - penalty", "B", "penalty_concede", "", "5"),
    ("Ordinaire obtenue", "B", "faute", "", "5"),
])
def test_foul_issue_variants_read(issue, team, type_, cap, provoker):
    rows, errors = _merge(issue)
    assert errors == []
    row = rows[0]
    assert (row[2], row[3], row[4], row[5], row[9]) == (team, cap, type_, "", provoker)


@pytest.mark.parametrize("issue", ["Personnelle", "Commise obtenue", "Obtenue (inconnue)", "Technique"])
def test_unclear_foul_issue_still_refused(issue):
    rows, errors = _merge(issue)
    assert rows == [] and "nature de la faute inconnue" in errors[0]


def test_drawn_composite_with_provoker_refused():
    text = "periode,chrono,equipe,bonnet,type,issue,joueur2\n1,7:00,A,5,faute,Obtenue (exclusion),8\n"
    _, rows, errors, _ = app_bridge.merge_csv_files([("f.csv", text.encode())])
    assert rows == [] and "impossible de savoir quelle équipe est fautive" in errors[0]
