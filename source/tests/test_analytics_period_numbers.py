"""P1-336 : vidéo d'une partie du match (ex. 2e mi-temps, P3–P4 lues au tableau) : périodes gardées, pas renumérotées P1–P2."""
from types import SimpleNamespace

from analytics.app_bridge import app_events_to_rows, complete_period_bounds, usable_period_bounds


def goal(second):
    return SimpleNamespace(event_type='goal', second=second, context_meta=None, player=None, note='')


def test_detected_period_numbers_are_kept():
    bounds = usable_period_bounds([{'start': 0, 'end': 500, 'number': 3}, {'start': 600, 'end': 1100, 'number': 4}])
    assert list(bounds) == [(0.0, 500.0), (600.0, 1100.0)] and bounds.numbers == [3, 4]
    rows = app_events_to_rows([goal(100), goal(700)], period_bounds=bounds)
    assert [r['periode'] for r in rows] == [3, 4]


def test_labels_are_parsed_and_unnumbered_windows_stay_sequential():
    assert usable_period_bounds([{'start': 0, 'end': 5, 'label': 'Q2'}, {'start': 6, 'end': 9, 'label': 'Période 3'}]).numbers == [2, 3]
    unnumbered = usable_period_bounds([{'start': 0, 'end': 500}, {'start': 600, 'end': 1100}])
    assert unnumbered.numbers is None
    assert [r['periode'] for r in app_events_to_rows([goal(100), goal(700)], period_bounds=unnumbered)] == [1, 2]
    # numéros incohérents (non croissants) : ignorés, comportement historique
    assert usable_period_bounds([{'start': 0, 'end': 5, 'number': 3}, {'start': 6, 'end': 9, 'number': 2}]).numbers is None


def test_completion_only_adds_periods_after_the_last_read_one():
    q3q4 = usable_period_bounds([{'start': 0, 'end': 500, 'number': 3}, {'start': 600, 'end': 1100, 'number': 4}])
    assert complete_period_bounds(q3q4, [goal(2000)]) == (q3q4, 0)   # P4 lue : rien à ajouter
    q2q3 = usable_period_bounds([{'start': 0, 'end': 500, 'number': 2}, {'start': 600, 'end': 1100, 'number': 3}])
    bounds, added = complete_period_bounds(q2q3, [goal(1600)])
    assert added == 1 and bounds.numbers == [2, 3, 4] and bounds[-1] == (1100.0, 1600.0)
    assert [r['periode'] for r in app_events_to_rows([goal(1500)], period_bounds=bounds)] == [4]
