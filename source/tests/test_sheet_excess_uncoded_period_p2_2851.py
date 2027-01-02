"""P2-2851 : « … le tableau d'équipes importé en compte 1, comme le codage : la feuille est plutôt à vérifier » ne conclut plus
contre la feuille quand son but en trop est dans une période sans aucune action codée (le codage n'y départage rien)."""
from analytics.box_score import excess_in_uncoded_periods

SHEETS = {1: {"A": 1, "B": 0}, 2: {"A": 1, "B": 1}, 3: {"A": 0, "B": 1}, 4: {"A": 0, "B": 0}}
CODED = {1: {"A": 1, "B": 0}, 2: {"A": 1, "B": 1}}


def test_excess_in_uncoded_quarter():
    assert excess_in_uncoded_periods(SHEETS, False, CODED, "B", 1) == "P3"
    assert excess_in_uncoded_periods(SHEETS, False, {str(k): v for k, v in CODED.items()}, "B", 1) == "P3"


def test_excess_in_uncoded_half():
    halves = {1: {"A": 2, "B": 1}, 2: {"A": 1, "B": 0}}
    assert excess_in_uncoded_periods(halves, True, CODED, "A", 1) == "MT2"
    # mi-temps à moitié codée : rien n'est dit
    assert excess_in_uncoded_periods(halves, True, {1: {"A": 2, "B": 1}}, "A", 1) == ""


def test_gap_in_coded_period_keeps_old_conclusion():
    sheets = {1: {"A": 0, "B": 1}, 2: {"A": 1, "B": 1}, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}}
    assert excess_in_uncoded_periods(sheets, False, CODED, "B", 1) == ""   # but en trop en P1, codée
    assert excess_in_uncoded_periods(SHEETS, False, CODED, "B", 2) == ""   # excès différent
    assert excess_in_uncoded_periods({}, False, CODED, "B", 1) == ""
    missing = {**SHEETS, 4: {"A": 0, "B": None}}
    assert excess_in_uncoded_periods(missing, False, CODED, "B", 1) == ""  # valeur absente jamais prise pour zéro
