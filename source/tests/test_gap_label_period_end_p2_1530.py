"""P2-1530 : morceau non filmé à cheval sur deux périodes dont la dernière lecture est « P1 0:00 » (durée réglée,
morceau prouvé) : écrit « début de P2 → P2 5:56 » (comme sans durée réglée), plus « P1 0:00 → P2 5:56 » ni
« score codé faux à partir de P1 0:00 »."""
from analytics.report import _gap_from, _gap_span


def test_end_of_period_reading_names_next_period_start():
    g = {'periode': 1, 'periode_apres': 2, 'chrono_avant': 0.0, 'chrono_apres': 356.0, 'buts': 1}
    assert _gap_from(g) == 'début de P2'
    assert _gap_span(g) == 'début de P2 → P2 5:56'


def test_reading_before_end_of_period_kept():
    g = {'periode': 1, 'periode_apres': 2, 'chrono_avant': 30.0, 'chrono_apres': 356.0, 'buts': 1}
    assert _gap_span(g) == 'P1 0:30 → P2 5:56'
    same = {'periode': 2, 'chrono_avant': 300.0, 'chrono_apres': 200.0, 'buts': 1}
    assert _gap_span(same) == 'P2 5:00 → 3:20'
    # même période, dernière lecture à 0:00 impossible à confondre : inchangé
    assert _gap_from({'periode': 2, 'chrono_avant': 0.0, 'chrono_apres': 0.0}) == 'P2 0:00'


def test_preposition_before_period_start_p2_1532():
    """P2-1532 : « score codé faux à partir du début de P2 », « mesuré jusqu'au début de P2 » (plus « à partir de début »)."""
    from analytics.report import _gap_at, _FROM, _UNTIL
    g = {'periode': 1, 'periode_apres': 2, 'chrono_avant': 0.0, 'chrono_apres': 356.0, 'buts': 1}
    assert _gap_at(_FROM, g) == 'à partir du début de P2'
    assert _gap_at(_UNTIL, g) == "jusqu'au début de P2"
    g2 = {'periode': 2, 'chrono_avant': 300.0, 'chrono_apres': 200.0, 'buts': 1}
    assert _gap_at(_UNTIL, g2) == "jusqu'à P2 5:00"
