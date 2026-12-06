"""P1-156 : vidéo longue sans fenêtres détectées -> 4 fenêtres égales, plus de pile d'événements en P4 à 0:00."""
from types import SimpleNamespace as N

from analytics import events as ev
from analytics.app_bridge import app_events_to_rows, even_period_bounds, rows_to_csv


def goal(second):
    return N(event_type='goal', second=second, player=N(cap_number=5, name='A'),
             context_meta=N(perspective='for', phase_tag='auto'), note='')


def test_short_video_keeps_fixed_slices():
    assert even_period_bounds([goal(30), goal(1900)], 480) == []
    assert even_period_bounds([], 480) == []


def test_long_video_spread_over_four_equal_windows():
    events = [goal(s) for s in (300, 2400, 2405, 3500, 4790, 4800)]
    bounds = even_period_bounds(events, 480)
    assert bounds == [(0, 1200), (1200, 2400), (2400, 3600), (3600, 4800)]
    rows = app_events_to_rows(events, period_bounds=bounds)
    assert [r['periode'] for r in rows] == [1, 3, 3, 3, 4, 4]
    # Avant : tout ce qui suit 32 min de vidéo tombait en P4 à 0:00 (5 buts au même instant).
    old = app_events_to_rows(events)
    assert sum(r['periode'] == 4 and r['chrono'] == '0:00' for r in old) == 5
    assert sum(r['periode'] == 4 and r['chrono'] == '0:00' for r in rows) == 1
    parsed, errors = ev.load_events(rows_to_csv(rows))
    assert not errors
    ts = [e['t'] for e in parsed]
    assert ts == sorted(ts) and len(set(ts)) >= 5   # ordre conservé, instants distincts


def test_bad_seconds_ignored():
    assert even_period_bounds([N(second='x'), N(second=None), goal(4000)], 480) == [(0, 1000), (1000, 2000), (2000, 3000), (3000, 4000)]


def test_partial_detected_windows_completed_when_events_follow():
    """P1-157 : 2 fenêtres détectées, événements jusqu'à 4 000 s -> P3 / P4 approximées après la dernière fenêtre."""
    from analytics.app_bridge import complete_period_bounds
    detected = [(0.0, 900.0), (1000.0, 1900.0)]
    events = [goal(s) for s in (450, 1500, 2500, 3900, 4000)]
    bounds, added = complete_period_bounds(detected, events)
    assert added == 2 and bounds[2:] == [(1900.0, 2950.0), (2950.0, 4000.0)]
    rows = app_events_to_rows(events, period_bounds=bounds)
    assert [r['periode'] for r in rows] == [1, 2, 3, 4, 4]
    # Avant : les 3 derniers en P2 à 0:00.
    old = app_events_to_rows(events, period_bounds=detected)
    assert [(r['periode'], r['chrono']) for r in old][2:] == [(2, '0:00')] * 3


def test_partial_windows_kept_when_nothing_follows():
    from analytics.app_bridge import complete_period_bounds
    detected = [(0.0, 900.0), (1000.0, 1900.0)]
    assert complete_period_bounds(detected, [goal(450), goal(2100)]) == (detected, 0)   # 200 s < moitié d'une fenêtre
    full = [(0, 1), (2, 3), (4, 5), (6, 7)]
    assert complete_period_bounds(full, [goal(9999)]) == (full, 0)
    assert complete_period_bounds([], [goal(9999)]) == ([], 0)
