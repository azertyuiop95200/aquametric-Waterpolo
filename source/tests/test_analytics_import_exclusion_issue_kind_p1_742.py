"""P1-742 : exclusion d'issue « Brutalité » / « Violent action » = brutalité (exclusion + penalty, comme le type ou une
faute d'issue « Brutalité ») ; avant, simple exclusion (penalty perdu). Exclusion « Double » / « Mutuelle » /
« Simultanée » : une joueuse de chaque équipe, aucune supériorité ; avant, exclusion simple de l'équipe de la ligne
(supériorité adverse inventée) -> même refus expliqué que le type « Double exclusion »."""
import pytest

from analytics import app_bridge


def _merge(issue):
    text = f"periode,chrono,equipe,bonnet,type,issue\n1,7:00,A,5,exclusion,{issue}\n"
    out, rows, errors, _ = app_bridge.merge_csv_files([("f.csv", text.encode())])
    return rows, errors


@pytest.mark.parametrize("issue", ["Brutalité", "Brutality", "Violent action"])
def test_brutality_issue_counts_exclusion_and_penalty(issue):
    rows, errors = _merge(issue)
    assert errors == [] and sorted(r["type"] for r in rows) == ["exclusion", "penalty_concede"]
    assert all(r["equipe"] == "A" for r in rows)


@pytest.mark.parametrize("issue", ["Double", "Mutuelle", "Simultanée", "Double exclusion"])
def test_double_exclusion_issue_refused_like_the_type(issue):
    rows, errors = _merge(issue)
    assert rows == [] and "double exclusion" in errors[0] and "pas de supériorité" in errors[0]


@pytest.mark.parametrize("issue,team", [("", "A"), ("Obtenue", "B"), ("20 s", "A")])
def test_plain_exclusion_unchanged(issue, team):
    rows, errors = _merge(issue)
    assert errors == [] and [r["type"] for r in rows] == ["exclusion"] and rows[0]["equipe"] == team
