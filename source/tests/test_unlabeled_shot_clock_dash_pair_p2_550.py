"""P2-550 : chrono de possession NON étiqueté placé entre le chrono de période et le score (« Q1 7:34 28 CNM 0-0 GWP »,
disposition courante des diffusions) : le premier nombre (28) était pris pour le score de l'équipe à domicile → faux 28–0.
Quand plus de deux nombres sont lus et qu'UNE seule paire « a - b » apparaît, c'est elle le score."""
import pytest

from services.scoreboard_ocr import parse_scoreboard_text


def _hs(text):
    r = parse_scoreboard_text(text)
    return r["home_score"], r["away_score"]


@pytest.mark.parametrize("text,expected", [
    ("Q1 7:34 28 CNM 0-0 GWP", (0, 0)),
    ("Q2 4:12 17 CNM 3 – 2 GWP", (3, 2)),
    ("Q3 0:45 9 FRA 10—9 ESP", (10, 9)),
])
def test_single_dash_pair_wins_over_leading_shot_clock(text, expected):
    assert _hs(text) == expected


def test_order_kept_when_no_dash_pair():
    # Sans tiret, rien ne permet de trancher : comportement historique (deux premiers nombres).
    assert _hs("CNM 0 0 GWP Q1 7:34 28") == (0, 0)


def test_two_dash_pairs_are_not_guessed_between():
    # Deux paires « a - b » : on garde la règle historique, sans choisir une paire au hasard.
    assert _hs("Q1 7:34 2-1 CNM 3-2 GWP") == (2, 1)


def test_two_numbers_unchanged():
    assert _hs("Q1 7:34 CNM 2-1 GWP") == (2, 1)
    assert _hs("Q2 5:00 CNM 3 —-— 1 GWP") == (3, 1)


@pytest.mark.parametrize("text", ["Q1 7:28 28 CNM 1 -", "Q1 7:47 17 CNM 0O -", "Q1 6:45 15 CNM 2-", "}a1 6:02 2 CNM 2 -"])
def test_band_cut_in_the_middle_of_the_score_gives_no_score(text):
    # Sonde réelle du passage 318 : zone « haut gauche » coupant le bandeau → 47 faux scores (28–1, 24–1, 17–0…).
    r = parse_scoreboard_text(text)
    assert r["home_score"] is None and r["away_score"] is None
    assert r["period"] == 1 and r["clock_seconds"] is not None


def test_multi_dash_pair_with_leading_shot_clock():
    assert _hs("Q1 5:53 23 CNM 3—-— 1 GWP") == (3, 1)


class _Cap:
    def set(self, *_):
        return True

    def read(self):
        import numpy as np
        return True, np.zeros((72, 128, 3), dtype=np.uint8)


def test_score_read_preferred_over_clock_only_read_of_a_cut_zone(monkeypatch):
    import services.scoreboard_ocr as ocr
    left = {"name": "top_left", "x": 0.0, "y": 0.0, "w": 0.42, "h": 0.13}
    wide = {"name": "top_wide", "x": 0.0, "y": 0.0, "w": 0.67, "h": 0.13}
    texts = {(0.0, 0.0, 0.42, 0.13): ("Q1 7:28 28 CNM 1 -", 0.90),
             (0.0, 0.0, 0.67, 0.13): ("Q1 7:28 28 CNM 1 - 0 GWP", 0.80)}
    monkeypatch.setattr(ocr, "_roi", lambda frame, rect: rect)
    monkeypatch.setattr(ocr, "ocr_image", lambda rect: texts.get(rect, ("", 0.0)))
    obs = ocr.read_frame_observation(_Cap(), 32.8, [left, wide])
    assert obs is not None and obs.roi_name == "top_wide"
    assert (obs.home_score, obs.away_score, obs.period) == (1, 0, 1)
