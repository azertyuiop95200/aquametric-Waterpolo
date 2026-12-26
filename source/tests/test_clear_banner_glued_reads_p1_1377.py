"""P1-1377 : bandeau clair « GRA 2 : 1 LIL  2Q 5:42 » à petites lettres (11 px, 360p, CRF 44) lu par RapidOCR :
(a) « GRA2:1LIL:205:42 » (deux-points parasite collé au nom) : le chrono à trois chiffres de minutes n'était pas séparé
(P1-1355) → image perdue ; (b) « GR42:1LIL205:00 » (« A » lu « 4 », score collé) : la paire « 42:1 » justifiait la
séparation de « 20 » → FAUX 1–20 ; (c) avec les noms connus, « GR4 » suivi d'un score est rendu au sigle « GRA »."""
import pytest

import services.scoreboard_ocr as so

TEAMS = (["GRANVILLE", "Granville"], ["LILLE", "Lille"])


def _parse(text, names=True):
    if names:
        with so.known_team_names(*TEAMS):
            p = so.parse_scoreboard_text(text)
    else:
        p = so.parse_scoreboard_text(text)
    return p["home_score"], p["away_score"], p["clock_seconds"]


@pytest.mark.parametrize("names", [True, False])
def test_colon_glued_to_name_no_longer_blocks_the_split(names):
    assert _parse("GRA2:1LIL:205:42", names) == (2, 1, 342)


def test_colon_after_a_digit_still_blocks_the_split():
    assert _parse("1:205:42", False) == (None, None, None)


def test_implausible_pair_never_justifies_the_split():
    # Sans les noms : aucun score (avant : faux 1–20).
    assert _parse("GR42:1LIL205:00", False)[:2] == (None, None)
    assert _parse("GR42:1LIL:205:00", False)[:2] == (None, None)


@pytest.mark.parametrize("text, expected", [
    ("GR42:1LIL205:00", (2, 1, 300)),
    ("GR42:1LIL:205:00", (2, 1, 300)),
    ("GR43-1 LIL Q2 5:00", (3, 1, 300)),
])
def test_known_name_last_letter_read_as_digit_before_glued_score(text, expected):
    assert _parse(text) == expected


def test_last_letter_repair_needs_a_score_pair_right_after():
    assert so._last_letter_digit_before_score("GR42", ["GRA", "LIL"]) is None
    assert so._last_letter_digit_before_score("GR42:1", ["GRA", "LIL"]) == "GRA2:1"
    assert so._last_letter_digit_before_score("GR62:1", ["GRA", "LIL"]) is None  # 6 ne ressemble pas à A
    assert so._last_letter_digit_before_score("XGR42:1", ["GRA", "LIL"]) is None


def test_unchanged_without_dash_or_colon_score():
    assert _parse("GRA 2 LIL 205:53")[:2] == (None, None)
