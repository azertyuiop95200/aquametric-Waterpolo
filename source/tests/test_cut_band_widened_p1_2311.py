"""P1-2311 : bandeau d'une ligne coupé au bord droit de la zone « top_wide » (72 % de la largeur) : « GRANVILLE 1 - 0
LILLE Q2 5:4 » — score et période lus, chrono perdu (journaux non datables au tableau). La zone est relue élargie
jusqu'au bord droit ; gardé seulement si le score, la période et le début du chrono concordent."""
import numpy as np

import services.scoreboard_ocr as ocr


class _Cap:
    def set(self, *_a):
        return True

    def read(self):
        return True, np.zeros((480, 854, 3), dtype=np.uint8)


ZONE = {"name": "top_wide", "x": 0.0, "y": 0.0, "w": 0.72, "h": 0.2}


def _fake(wide_text):
    def ocr_image(roi):
        return (wide_text if roi.shape[1] >= 850 else "GRANVILLE 1 - O LILLE Q2 5:4"), .9
    return ocr_image


def test_cut_clock_is_read_on_the_widened_zone(monkeypatch):
    monkeypatch.setattr(ocr, "ocr_image", _fake("GRANVILLE 1 - O LILLE Q2 5:47"))
    obs = ocr.read_frame_observation(_Cap(), 102.7, [ZONE])
    assert (obs.home_score, obs.away_score, obs.period, obs.clock_seconds) == (1, 0, 2, 347)
    assert obs.roi_name == "top_wide+droite"


def test_widened_read_that_disagrees_is_ignored(monkeypatch):
    # Autre score, ou chrono qui ne prolonge pas « 5:4 » : lecture coupée gardée telle quelle (chrono non lu).
    for other in ("GRANVILLE 2 - O LILLE Q2 5:47", "GRANVILLE 1 - O LILLE Q2 6:12"):
        monkeypatch.setattr(ocr, "ocr_image", _fake(other))
        obs = ocr.read_frame_observation(_Cap(), 102.7, [ZONE])
        assert obs.clock_seconds is None and obs.roi_name == "top_wide" and obs.home_score == 1
