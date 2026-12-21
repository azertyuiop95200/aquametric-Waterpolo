"""P1-826 : ordre de lecture des textes rendus par le moteur du site (boîtes relevées sur des bandeaux en 1080p)."""
import pytest

from services.scoreboard_ocr import _reading_order_text, parse_scoreboard_text


def _row(x1, x2, y1, y2, text):
    return [[[x1, y1], [x2, y1], [x2, y2], [x1, y2]], text, 0.95]


def _score(rows):
    out = parse_scoreboard_text(_reading_order_text(rows))
    return out["period"], out["home_score"], out["away_score"]


def test_score_listed_last_by_the_engine_is_not_inverted():
    rows = [_row(29, 238, 22, 62, "ROUEN"), _row(334, 571, 20, 68, "Q2 6:33"), _row(657, 875, 15, 70, "1 NICE"),
            _row(232, 308, 25, 63, "2")]
    assert _reading_order_text(rows) == "ROUEN 2 Q2 6:33 1 NICE"
    assert _score(rows) == (2, 2, 1)                       # avant : 1–2


@pytest.mark.parametrize("rows,want", [
    ([_row(27, 226, 21, 62, "ROUEN"), _row(206, 273, 24, 61, "11"), _row(342, 530, 19, 67, "Q1 4:11"),
      _row(665, 695, 25, 58, "0"), _row(712, 846, 20, 63, "NICE")], (1, 1, 0)),          # avant : 11–0
    ([_row(28, 319, 18, 65, "ROUEN 2"), _row(291, 572, 21, 67, "2Q2 6:33"), _row(660, 873, 18, 67, "1 NICE")], (2, 2, 1)),
    ([_row(25, 158, 20, 64, "ROU"), _row(137, 201, 25, 61, "10"), _row(239, 454, 52, 103, "Q1 7:59"),
      _row(21, 179, 88, 135, "NIC 0")], (1, 0, 0)),                                      # avant : 10–0
])
def test_overlapping_boxes_read_the_same_pixels_once(rows, want):
    assert _score(rows) == want


def test_real_two_digit_score_and_two_line_banner_are_kept():
    rows = [_row(27, 226, 21, 62, "ROUEN"), _row(240, 300, 24, 61, "11"), _row(342, 530, 19, 67, "Q4 4:11"),
            _row(645, 695, 25, 58, "10"), _row(712, 846, 20, 63, "NICE")]
    assert _score(rows) == (4, 11, 10)
    two = [_row(23, 206, 18, 67, "ROU 1"), _row(239, 453, 52, 103, "Q1 4:11"), _row(23, 180, 88, 135, "NIC 0")]
    assert _reading_order_text(two) == "ROU 1 Q1 4:11 NIC 0"


def test_unexpected_engine_shape_keeps_the_engine_order():
    assert _reading_order_text([[None, "CNM 1", .9], [None, "GWP 2", .9]]) == "CNM 1 GWP 2"


def test_clock_cut_at_the_edge_is_never_a_score():
    for text in ("NICE Q1 7:5", "NICE Q1 6:0!", "NICE Q1 7:"):
        out = parse_scoreboard_text(text)
        assert (out["period"], out["home_score"], out["away_score"]) == (1, None, None), text
    out = parse_scoreboard_text("5:12 CNM GWP Q1 3:2")
    assert (out["home_score"], out["away_score"]) == (3, 2)
