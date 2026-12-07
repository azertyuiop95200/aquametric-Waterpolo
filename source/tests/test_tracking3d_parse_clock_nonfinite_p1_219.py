"""P1-219 : heures YouTube / décalage — « nan », « inf », « 1e400 » refusés comme format invalide."""
import pytest

from tracking3d.youtube import parse_clock


@pytest.mark.parametrize("raw", ["nan", "NaN", "inf", "-inf", "infinity", "1e400", "1:nan", "inf:00", "0:00:nan"])
def test_non_finite_clock_rejected(raw):
    with pytest.raises(ValueError):
        parse_clock(raw)


def test_valid_clocks_unchanged():
    assert parse_clock("1:02:03") == 3723 and parse_clock("62:03") == 3723 and parse_clock("3723,5") == 3723.5
    assert parse_clock("") is None and parse_clock(None) is None
