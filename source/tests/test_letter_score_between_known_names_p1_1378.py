"""P1-1378 : chiffres du score lus comme des lettres entre les deux noms connus (« GRA Z- I LIL Q2 6:00 » pour
« GRA 2 - 1 LIL », Tesseract, bandeau en ligne 13 px, 360p, CRF 44) : aucun score sur 2 images sur 8. Rendus en
chiffres seulement avec les noms du match et quand rien d'autre que deux caractères séparés par un tiret / deux-points
ne se trouve entre les deux noms."""
import pytest

import services.scoreboard_ocr as so

TEAMS = (["GRANVILLE", "Granville"], ["LILLE", "Lille"])


def _parse(text, names=True):
    if names:
        with so.known_team_names(*TEAMS):
            p = so.parse_scoreboard_text(text)
    else:
        p = so.parse_scoreboard_text(text)
    return p["home_score"], p["away_score"], p["period"], p["clock_seconds"]


@pytest.mark.parametrize("text, expected", [
    ("GRA Z- I LIL Q2 6:00", (2, 1, 2, 360)),
    ("GRA Z-I LIL Q2 6:00", (2, 1, 2, 360)),
    ("LILLE O - S GRANVILLE Q2 5:00", (0, 5, 2, 300)),
    ("GRA 3 : l LIL Q2 4:10", (3, 1, 2, 250)),
])
def test_letters_read_for_digits_between_known_names(text, expected):
    assert _parse(text) == expected


@pytest.mark.parametrize("text", [
    "GRA Z- I LIL Q2 6:00",          # sans les noms : rien deviné
])
def test_nothing_guessed_without_names(text):
    assert _parse(text, names=False)[:2] == (None, None)


@pytest.mark.parametrize("text", [
    "GRA A - I LIL Q2 6:00",   # « A » ne ressemble à aucun chiffre
    "GRA Z I LIL Q2 6:00",     # pas de séparateur
    "GRA 2- LT LIL Q2 5:47",   # deux lettres
    "GRA Z - I X LIL Q2 6:00",  # autre chose entre les noms
])
def test_other_shapes_unchanged(text):
    assert _parse(text)[:2] == (None, None)


def test_real_digits_untouched():
    assert _parse("GRA 2 - 1 LIL Q2 5:00") == (2, 1, 2, 300)
