"""P2-1175 : situations « EM » (extra man), « JP » (jeu placé), « Half court », « Front court », « Égalité numérique » :
avant, « situation inconnue », tir rejeté. « Transition », « SH », « 7v6 », « Set play » (P2-447) restent refusés (ambigus)."""
import pytest

from analytics.app_bridge import merge_csv_files


def _situation(value):
    csv = f"periode,chrono,equipe,joueur,type,issue,situation\n1,5:00,A,5,tir,but,{value}\n"
    _, parsed, errors, _ = merge_csv_files([("p.csv", csv)])
    return [r["situation"] for r in parsed], errors


@pytest.mark.parametrize("value,expected", [
    ("EM", "superiorite"), ("JP", "jeu_place"), ("Half court", "jeu_place"),
    ("Front court", "jeu_place"), ("Frontcourt offense", "jeu_place"), ("Égalité numérique", "jeu_place")])
def test_situations_read(value, expected):
    assert _situation(value) == ([expected], [])


@pytest.mark.parametrize("value", ["Transition", "SH", "7v6", "EX", "PP", "Set play"])
def test_ambiguous_situations_stay_refused(value):
    rows, errors = _situation(value)
    assert rows == [] and errors
