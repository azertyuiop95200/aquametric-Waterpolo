"""P1-835 / P1-836 : période écrite en toutes lettres et collée par le moteur du site, score à deux-points, bandeau plus long
que chaque zone. Textes repris de lectures RapidOCR réelles (scripts/bench_scoreboard_styles.py)."""
import numpy as np
import pytest

import services.scoreboard_ocr as so


def read(text, teams=("Rouen", "Nice")):
    with so.known_team_names(*teams):
        r = so.parse_scoreboard_text(text)
    return r["period"], r["clock_seconds"], r["home_score"], r["away_score"]


@pytest.mark.parametrize("text, expected", [
    ("ROUEN1-0NICE PERIODE14:11", (1, 251, 1, 0)),
    ("ROUEN1-0NICEPERIODE14:11", (1, 251, 1, 0)),
    ("ROUEN1-1NICE PERI0DE12:17", (1, 137, 1, 1)),
    ("ROUENO-ONICE PERIODE17:59", (1, 479, 0, 0)),
    ("ROUEN3-2NICE PÉRIODE24:39", (2, 279, 3, 2)),
    ("ROUEN2-1NICE QUART-TEMPS 2 6:33", (2, 393, 2, 1)),
    ("ROUEN2-1NICE QUARTTEMPS26:33", (2, 393, 2, 1)),
    ("ROUEN1-ONICE 1EREPERIODE4:11", (1, 251, 1, 0)),
    ("ROUEN4-3NICE 3EMEPERIODE5:07", (3, 307, 4, 3)),
    ("ROUEN5-3NICE 3.VIERTEL3:13", (3, 193, 5, 3)),
    ("ROUEN2-1NICE 2ND QUARTER6:33", (2, 393, 2, 1)),
    ("ROUEN 4 PERIODE 2 3:12 3 NICE", (2, 192, 4, 3)),
])
def test_spelled_out_period_glued_to_the_clock(text, expected):
    assert read(text) == expected


@pytest.mark.parametrize("text, expected", [
    ("ROUEN 1-0 NICE PERIODE 10:00", (None, 600, 1, 0)),   # période 1 à 0:00 ou chrono 10:00 : rien deviné
    ("ROUEN 1-0 NICE PERIODE 4:11", (None, 251, 1, 0)),    # numéro perdu
    ("2E PERIODE 12:00 ROUEN 4 3 NICE", (2, 720, 4, 3)),   # numéro déjà donné : chrono entier
    ("OVERTIME PERIOD12:00 ROUEN 10 9 NICE", (None, 720, 10, 9)),  # prolongation : jamais la période 1
    ("2E MI-TEMPS 3:12 ROUEN 4 3 NICE", (None, 192, 4, 3)),
])
def test_ambiguous_labels_are_not_guessed(text, expected):
    assert read(text) == expected


@pytest.mark.parametrize("text", ["ROUEN O:O NICE P1 6:05", "ROUENO:O NICE P16:05", "ROUEN O:ONICE P1 6:05",
                                  "ROUEN O- O NICE P1 6:05", "ROUEN O -O NICE P1 6:05"])
def test_initial_zero_zero_read_with_letters(text):
    assert read(text) == (1, 365, 0, 0)


def test_colon_zero_needs_both_teams():
    assert read("ROUEN O:O AUTRE P1 6:05")[2:] == (None, None)
    assert read("ROUEN 1:O NICE P1 4:11")[2:] == (1, 0)


class _Cap:
    def set(self, *_):
        pass

    def read(self):
        return True, np.zeros((100, 1000, 3), np.uint8)


ZONES = [dict(name="gauche", x=0.0, y=0.1, w=0.3, h=0.2), dict(name="droite", x=0.6, y=0.0, w=0.4, h=0.5)]


def _reader(monkeypatch, joined):
    def ocr(img):
        # P1-1370 : zone de 20 px relue avec une marge (autre largeur) : relecture sans texte.
        return {300: ("ROUEN1-0 NICE", 0.9), 400: ("R4:11", 0.9), 1000: (joined, 0.95)}.get(img.shape[1], ("", 0.0))
    monkeypatch.setattr(so, "ocr_image", ocr)
    return so.read_frame_observation(_Cap(), 3.0, ZONES)


def test_band_longer_than_each_zone_is_read_in_one_piece(monkeypatch):
    obs = _reader(monkeypatch, "ROUEN1-0NICE 1ST QUARTER4:11")
    assert (obs.period, obs.clock_seconds, obs.home_score, obs.away_score) == (1, 251, 1, 0)


@pytest.mark.parametrize("joined", ["ROUEN 7-0 NICE 1ST QUARTER4:11", "ROUEN 1-0 NICE 1ST QUARTER 4:17", ""])
def test_joined_read_that_disagrees_is_rejected(monkeypatch, joined):
    obs = _reader(monkeypatch, joined)
    assert obs.home_score is None and obs.clock_seconds == 251
