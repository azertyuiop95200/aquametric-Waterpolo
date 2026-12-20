"""P1-744 : penalty concédé dont l'issue nomme une exclusion. « Brutalité » / « Violent action » = brutalité (exclusion
pour le reste du match + penalty) ; « Avec exclusion » / « + exclusion » = les deux fautes ; avant, penalty seul compté
(exclusion perdue). « Exclusion » seule : les deux, ou exclusion à la place ? refus expliqué."""
import pytest

from analytics import app_bridge


def _merge(issue):
    text = f"periode,chrono,equipe,bonnet,type,issue\n1,7:00,A,5,penalty_concede,{issue}\n"
    _, rows, errors, _ = app_bridge.merge_csv_files([("f.csv", text.encode())])
    return rows, errors


@pytest.mark.parametrize("issue", ["Brutalité", "Brutality", "Violent action"])
def test_brutality_issue(issue):
    rows, errors = _merge(issue)
    assert errors == [] and sorted(r["type"] for r in rows) == ["exclusion", "penalty_concede"]
    assert all(r["equipe"] == "A" and r["joueur"] == "5" for r in rows)
    assert next(r for r in rows if r["type"] == "exclusion")["note"].startswith("brutalité")


@pytest.mark.parametrize("issue", ["Avec exclusion", "+ exclusion", "Et exclusion"])
def test_penalty_plus_exclusion_counts_both(issue):
    rows, errors = _merge(issue)
    assert errors == [] and sorted((r["type"], r["equipe"]) for r in rows) == [("exclusion", "A"),
                                                                              ("penalty_concede", "A")]
    assert not any(r["note"].startswith("brutalité") for r in rows)


@pytest.mark.parametrize("issue", ["Exclusion", "Exclu", "Ejection"])
def test_exclusion_alone_refused(issue):
    rows, errors = _merge(issue)
    assert rows == [] and "exclusion à la place du penalty" in errors[0]


@pytest.mark.parametrize("issue,team", [("", "A"), ("Obtenu", "B"), ("Commis", "A")])
def test_plain_penalty_unchanged(issue, team):
    rows, errors = _merge(issue)
    assert errors == [] and [(r["type"], r["equipe"]) for r in rows] == [("penalty_concede", team)]
