"""P1-102 : mi-temps du suivi vidéo déduite des 4 périodes lues au tableau quand elle n'est ni saisie ni codée."""
from services.tracking_setup import halftime_from_periods


def test_halftime_is_middle_of_break_between_p2_and_p3():
    assert halftime_from_periods([(60, 600), (700, 1240), (1700, 2240), (2340, 2880)]) == (1240 + 1700) / 2


def test_incomplete_or_inconsistent_periods_give_nothing():
    assert halftime_from_periods([]) is None and halftime_from_periods(None) is None
    assert halftime_from_periods([(0, 10), (20, 30), (40, 50)]) is None          # 3 fenêtres : P3 non prouvée
    assert halftime_from_periods([(0, 10), (20, 30), (25, 50), (60, 70)]) is None  # chevauchement
    assert halftime_from_periods([(0, 10), (20, 15), (40, 50), (60, 70)]) is None  # fin avant début
    assert halftime_from_periods([("a", 1), (2, 3), (4, 5), (6, 7)]) is None
