"""P1-1365 : bandeau sans tiret « 2 GRA  1 LIL  2nd » à petites lettres (11 px, 360p, CRF 44) lu par RapidOCR
« 2G8AILT2md5:34 » : le sigle connu « GRA » lu avec un chiffre à la place du R → le 8 devenait le score de la seconde
équipe (faux 2–8 à 75 %). Un chiffre ENTOURÉ de lettres à l'intérieur d'un nom ou sigle connu du match, toutes les
autres lettres identiques, est rendu à la lettre du nom ; jamais sans les noms du match, jamais au bord d'un nom."""
import pytest

import services.scoreboard_ocr as so

TEAMS = (["GRANVILLE", "Granville"], ["LILLE", "Lille"])


def _parse(text, teams=True):
    if teams:
        with so.known_team_names(*TEAMS):
            return so.parse_scoreboard_text(text)
    return so.parse_scoreboard_text(text)


def _pair(p):
    return p["home_score"], p["away_score"]


def test_bench_misread_is_never_a_false_score():
    p = _parse("2G8AILT2md5:34")
    assert p["clock_seconds"] == 334
    assert p["home_score"] is None  # avant : 2–8


@pytest.mark.parametrize("text, pair", [
    ("3G8A1LIL2nd5:34", (3, 1)),          # avant : 3–8
    ("2 G8A 1 LIL 2nd 5:34", (2, 1)),     # avant : 2–8
    ("GRA 3 L1L 2 Q2 5:00", (3, 2)),      # « I » de LIL lu « 1 »
    ("L1LLE 4 GRA 2 Q2 5:00", (4, 2)),    # nom complet connu
])
def test_digit_inside_known_name_is_given_back_to_the_name(text, pair):
    assert _pair(_parse(text)) == pair


@pytest.mark.parametrize("text, pair", [
    ("GRA3LIL2 Q2 5:00", (3, 2)),         # score collé ENTRE deux noms : au bord d'un nom, intact
    ("G8A3-1LIL Q2 5:20", (3, 1)),
    ("GRA3-1LIL Q2 5:20", (3, 1)),
])
def test_score_glued_at_a_name_boundary_is_kept(text, pair):
    assert _pair(_parse(text)) == pair


def test_nothing_changes_without_the_match_names():
    assert _pair(_parse("2G8AILT2md5:34", teams=False)) == (2, 8)
    assert so._repair_digit_in_known_name("2G8AILT2md5:34") == "2G8AILT2md5:34"


def test_other_words_and_two_differences_are_untouched():
    with so.known_team_names(*TEAMS):
        assert so._repair_digit_in_known_name("X8Y GRA") == "X8Y GRA"     # aucun nom connu autour du chiffre
        assert so._repair_digit_in_known_name("G8B 3") == "G8B 3"         # deux lettres différentes de « GRA »
        assert so._repair_digit_in_known_name("8RA 3") == "8RA 3"         # première lettre : jamais touchée
        assert so._repair_digit_in_known_name("GR8 3") == "GR8 3"         # dernière lettre : jamais touchée
