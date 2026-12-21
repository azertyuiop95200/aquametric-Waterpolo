"""P1-555 : décompte d'exclusion sans « : » (« EXCL 15 ») jamais lu comme un score."""
import pytest

from services.scoreboard_ocr import parse_scoreboard_text


def _score(text):
    r = parse_scoreboard_text(text)
    return r.get("home_score"), r.get("away_score")


@pytest.mark.parametrize(
    "text,expected",
    [
        ("EXCL 15 CNM 3 2 GWP Q2 5:31", (3, 2)),
        ("EJECTION GWP 12 Q3 4:00 CNM 5 6 GWP", (5, 6)),
        ("EXCLUSION #7 18 CNM 4 1 GWP Q1 2:00", (4, 1)),
        ("EXCL CNM #7 15 CNM 4 1 GWP Q1 2:00", (4, 1)),
        ("KICK OUT 9 CNM 2 2 GWP Q4 1:10", (2, 2)),
    ],
)
def test_exclusion_count_without_colon_is_not_a_score(text, expected):
    assert _score(text) == expected


@pytest.mark.parametrize(
    "text,expected",
    [
        ("CNM 3 2 GWP Q2 5:31", (3, 2)),
        ("CNM 3 GWP 2 Q2 5:31 EXCL 15", (3, 2)),
        ("EXCL Q2 5:31 CNM 3 2 GWP", (3, 2)),
        ("EXCL CNM 0:07 CNM 3 2 GWP Q1 4:00", (3, 2)),
    ],
)
def test_regular_reads_unchanged(text, expected):
    assert _score(text) == expected
    assert parse_scoreboard_text(text).get("period") in {1, 2}


def test_lone_exclusion_count_gives_nothing():
    assert _score("EXCL 15") == (None, None)
    # Libellé + équipe + nombre : le nombre est retiré, l'autre n'est pas deviné (aucun score fabriqué).
    assert _score("EXCL CNM 3 2 GWP") == (None, None)


def test_glued_exclusion_count_from_real_tesseract_read():
    # Lecture Tesseract réelle d'un bandeau « EXCL 15  CNM 4  1 GWP  Q1 2:00 ».
    assert _score("EXCL15 CNM4 1GWP Q1 2:00") == (4, 1)
