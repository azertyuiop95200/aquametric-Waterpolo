"""P2-1174 : « Mutual exclusion » (double exclusion : refus expliqué), « 5m foul » / « 5 m foul » / « Faute de penalty » (faute de
penalty concédée, comme « Penalty foul »), « Enters » / « Leaves » (entrée / sortie) : avant, « type inconnu » sans explication."""
import pytest

from analytics.app_bridge import merge_csv_files


def _rows(kind, issue=""):
    csv = f"periode,chrono,equipe,joueur,type,issue\n1,5:00,A,5,{kind},{issue}\n"
    _, parsed, errors, _ = merge_csv_files([("p.csv", csv)])
    return [(r["equipe"], r["type"], r["joueur"], r["joueur2"]) for r in parsed], errors


@pytest.mark.parametrize("kind", ["5m foul", "5 m foul", "Five meter foul", "Faute de penalty"])
def test_five_metre_foul_is_a_conceded_penalty(kind):
    assert _rows(kind) == ([("A", "penalty_concede", "5", "")], [])


def test_five_metre_foul_drawn_goes_to_the_other_team():
    assert _rows("5m foul", "Drawn") == ([("B", "penalty_concede", "", "5")], [])


def test_enters_leaves():
    assert _rows("Enters")[0] == [("A", "entree", "5", "")]
    assert _rows("Leaves")[0] == [("A", "sortie", "5", "")]


def test_mutual_exclusion_is_refused_like_a_double_exclusion():
    rows, errors = _rows("Mutual exclusion")
    assert rows == [] and "double exclusion" in errors[0].lower()


@pytest.mark.parametrize("kind", ["Change", "In", "Out", "Drive"])
def test_ambiguous_words_stay_unknown(kind):
    rows, errors = _rows(kind)
    assert rows == [] and errors
