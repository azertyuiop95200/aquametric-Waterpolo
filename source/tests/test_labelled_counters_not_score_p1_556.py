"""P1-556 : compteurs étiquetés (temps morts, fautes, pénalties, « 5M », « (2) ») jamais lus comme un score."""
import pytest

from services.scoreboard_ocr import parse_scoreboard_text


def _score(text):
    r = parse_scoreboard_text(text)
    return r.get("home_score"), r.get("away_score")


@pytest.mark.parametrize(
    "text",
    [
        "TIMEOUT 1 CNM 3 2 GWP Q2 5:31",
        "TO 2 CNM 3 2 GWP Q2 5:31 TO 1",
        "T.O. 1 CNM 3 2 GWP Q2 5:31",
        "TEMPS MORT 1 CNM 3 2 GWP Q2 5:31",
        "FAUTES 4 CNM 3 2 GWP Q2 5:31",
        "FOULS 4 2 CNM 3 2 GWP Q2 5:31",
        "PEN 1 CNM 3 2 GWP Q2 5:31",
        "5M CNM 3 2 GWP Q2 5:31",
        "CNM (2) 3 2 (1) GWP Q2 5:31",
    ],
)
def test_labelled_counter_before_score_is_ignored(text):
    assert _score(text) == (3, 2)
    assert parse_scoreboard_text(text).get("period") == 2


@pytest.mark.parametrize(
    "text,expected",
    [
        ("CNM 3 2 GWP Q2 5:31", (3, 2)),
        ("CNM 3 - 2 GWP Q2 5:31", (3, 2)),
        ("TOULOUSE 3 2 GWP Q2 5:31", (3, 2)),
        ("TOURCOING 5 4 CNM P3 2:11", (5, 4)),
        ("CNM 3 2 PENTA Q2 5:31", (3, 2)),
    ],
)
def test_team_names_resembling_labels_unchanged(text, expected):
    assert _score(text) == expected
