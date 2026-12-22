"""P2-1173 : issues de tir sans ambiguïté encore rejetées « issue de tir inconnue » (tir perdu, réussite au tir faussée) :
« Netted » / « Into the net » = but ; « Parried », « Saved (GK) », « Saved & held », « Saved for corner » = arrêt ; « Shot blocked »
= contré ; « Missed high », « Over the top », « Hors cadre (au-dessus) », « Au-dessus » = hors cadre. « High », « Short »,
« Corner » seuls restent refusés (ambigus)."""
import pytest

from analytics.app_bridge import merge_csv_files


def _issue(kind, outcome):
    csv = f"periode,chrono,equipe,joueur,type,issue\n1,5:00,A,5,{kind},{outcome}\n"
    _, parsed, errors, _ = merge_csv_files([("p.csv", csv)])
    return [r["issue"] for r in parsed], errors


@pytest.mark.parametrize("outcome,expected", [
    ("Netted", "but"), ("Into the net", "but"), ("Parried", "arret"), ("Saved (GK)", "arret"), ("Saved & held", "arret"),
    ("Saved for corner", "arret"), ("Shot blocked", "contre"), ("Missed high", "hors_cadre"), ("Over the top", "hors_cadre"),
    ("Hors cadre (au-dessus)", "hors_cadre"), ("Hors cadre (à côté)", "hors_cadre"), ("Au-dessus", "hors_cadre")])
def test_unambiguous_shot_outcomes_are_read(outcome, expected):
    assert _issue("Shot", outcome) == ([expected], [])


@pytest.mark.parametrize("outcome", ["High", "Short", "Corner", "Air ball"])
def test_ambiguous_shot_outcomes_stay_rejected(outcome):
    issues, errors = _issue("Shot", outcome)
    assert issues == [] and errors


def test_pass_with_shot_words_is_not_read():
    assert _issue("Pass", "Netted")[0] == []
