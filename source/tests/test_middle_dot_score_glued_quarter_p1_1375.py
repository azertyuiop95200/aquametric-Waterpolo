"""P1-1375 : bandeau en ligne « GRA 2 - 1 LIL  Q2 5:47 » à petites lettres (11 px, 360p, CRF 44) lu par RapidOCR
« GRA 2·1LIL025:47 » : le tiret lu « · » n'était pas compté comme séparateur de score, donc « 02 » collé au chrono
n'était pas séparé (P1-1350) : ni chrono, ni période, ni score — image perdue."""
import pytest

import services.scoreboard_ocr as so

TEAMS = (["GRANVILLE", "Granville"], ["LILLE", "Lille"])


@pytest.mark.parametrize("text, pair, clock", [
    ("GRA 2·1LIL025:47", (2, 1), 347),
    ("GRA 2· 1LIL025:47", (2, 1), 347),
    ("GRA2 · 1.LIL 025:47", (2, 1), 347),
    ("GRA 3•2LIL024:43", (3, 2), 283),
])
def test_middle_dot_separator_lets_glued_quarter_be_split(text, pair, clock):
    for names in (TEAMS, None):
        if names:
            with so.known_team_names(*names):
                parsed = so.parse_scoreboard_text(text)
        else:
            parsed = so.parse_scoreboard_text(text)
        assert (parsed["home_score"], parsed["away_score"]) == pair
        assert parsed["period"] == 2 and parsed["clock_seconds"] == clock


def test_plain_point_is_still_not_a_score_separator():
    # « 2.1 » peut être un chrono à dixièmes : rien n'est décollé sur cette seule base (comportement d'avant).
    parsed = so.parse_scoreboard_text("GRA 2.1LIL025:47")
    assert parsed["clock_seconds"] is None and parsed["period"] is None


def test_without_any_pair_nothing_is_split():
    parsed = so.parse_scoreboard_text("GRA LIL025:47")
    assert parsed["period"] is None
