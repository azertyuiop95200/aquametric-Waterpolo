"""P1-1360 : bandeau sans tiret « 2 GRA  1 LIL  2nd 6:00 » à petites lettres (11 px, 360p, CRF 44), zone détectée
automatiquement, lu par RapidOCR « 2GRA2d6:00 » / « 2GRATUF2d5:47 » (« 2nd » mal lu « 2d » / « 2md », collé au nom) :
le « 2 » devenait le score de la seconde équipe → faux 2–2 à 69–71 %."""
import pytest

import services.scoreboard_ocr as so

TEAMS = (["GRANVILLE", "Granville"], ["LILLE", "Lille"])


def _parse(text, teams=True):
    if teams:
        with so.known_team_names(*TEAMS):
            return so.parse_scoreboard_text(text)
    return so.parse_scoreboard_text(text)


@pytest.mark.parametrize("teams", [True, False])
@pytest.mark.parametrize("text, clock", [("2GRA2d6:00", 360), ("2GRATUF2d5:47", 347), ("3GRAIT2md5:09", 309)])
def test_misread_glued_ordinal_is_never_a_score(text, clock, teams):
    p = _parse(text, teams)
    assert p["clock_seconds"] == clock
    assert p["home_score"] is None
    assert p["period"] is None  # mal lu : aucune période affirmée


@pytest.mark.parametrize("text, pair", [("3GRA1LIL2d5:25", (3, 1)), ("GRA3-1LIL2n5:20", (3, 1))])
def test_real_score_is_kept(text, pair):
    p = _parse(text)
    assert (p["home_score"], p["away_score"]) == pair


@pytest.mark.parametrize("text, pair", [("GRA 3 LIL 2 5:20", (3, 2)), ("3 GRA 2ITL 2nd 4:56", (3, 2))])
def test_separate_digits_are_untouched(text, pair):
    p = _parse(text, teams=False)
    assert (p["home_score"], p["away_score"]) == pair
