"""P1-570 : match en deux mi-temps affiché en français (« 1ÈRE MI-TEMPS 5:40 », « 2E MI-TEMPS 3:12 »).

Avant : chaque lecture en jeu était prise pour l'écran de pause (« MI-TEMPS ») → score et chrono jamais utilisés, aucun but
trouvé de toute la vidéo ; et sans tiret le numéro de la mi-temps devenait un score (« 2E MI-TEMPS 3:12 CNM 4 3 GWP » →
2–4). « MI-TEMPS » seul reste la pause ; la période reste inconnue (une mi-temps n'est pas un quart-temps).
"""
import pytest

from services.autonomous_engine import _status_kind, infer_candidates
from services.scoreboard_ocr import parse_scoreboard_text
from services.scoreboard_refine import refine_observations


def _key(text):
    r = parse_scoreboard_text(text)
    return r["period"], r["clock_seconds"], r["home_score"], r["away_score"], r["is_break"]


@pytest.mark.parametrize("text,expected", [
    ("2E MI-TEMPS 3:12 CNM 4-3 GWP", (None, 192, 4, 3, False)),
    ("2ÈME MI-TEMPS 3:12 CNM 4-3 GWP", (None, 192, 4, 3, False)),
    ("CNM 4-3 GWP 1ERE MI-TEMPS 5:40", (None, 340, 4, 3, False)),
    ("CNM 4-3 GWP 1ère mi-temps 5:40", (None, 340, 4, 3, False)),
    ("PREMIERE MI-TEMPS 6:00 CNM 0-0 GWP", (None, 360, 0, 0, False)),
    ("SECONDE MI TEMPS 1:05 CNM 7-6 GWP", (None, 65, 7, 6, False)),
    # Sans tiret : le numéro de la mi-temps n'est jamais un score (avant : 2–4).
    ("2E MI-TEMPS 3:12 CNM 4 3 GWP", (None, 192, 4, 3, False)),
    ("CNM 4 3 GWP 2E MI-TEMPS 3:12", (None, 192, 4, 3, False)),
    # « 1 » lu « L » / « I » par Tesseract (sonde réelle).
    ("LERE MI-TEMPS 5:40 CNM 1-0 GWP", (None, 340, 1, 0, False)),
    ("IERE MI-TEMPS 5:40 CNM 1 0 GWP", (None, 340, 1, 0, False)),
])
def test_half_period_label_is_live_play(text, expected):
    assert _key(text) == expected
    assert _status_kind({**parse_scoreboard_text(text), "second": 0.0}) == "live_or_unknown"


@pytest.mark.parametrize("text,score", [
    ("CNM 4-3 GWP MI-TEMPS", (4, 3)),
    ("MI-TEMPS CNM 4-3 GWP", (4, 3)),
    ("CNM 4-3 GWP MI TEMPS", (4, 3)),
    ("CNM 4-3 GWP MI-TEM", (4, 3)),          # statut coupé (P1-560)
    ("CNM O—1 GWP MI-TEMPS 3:0", (0, 1)),
])
def test_bare_mi_temps_is_still_the_pause(text, score):
    r = parse_scoreboard_text(text)
    assert (r["home_score"], r["away_score"]) == score
    assert r["is_break"] is True


def test_quarter_labels_unchanged():
    assert _key("2E PERIODE 3:12 CNM 4 3 GWP") == (2, 192, 4, 3, False)
    assert _key("FIN DU 2E QT CNM 4-3 GWP") [1:] == (None, 4, 3, True)


def _half_match(goals, pause=(60.0, 85.0)):
    def read_at(second):
        h = sum(1 for t, side in goals if side == "h" and second >= t)
        a = sum(1 for t, side in goals if side == "a" and second >= t)
        if pause[0] <= second < pause[1]:
            return {"second": second, **parse_scoreboard_text(f"CNM {h}-{a} GWP MI-TEMPS")}
        label, clock = (("1ERE", 600 - int(second)) if second < pause[0]
                        else ("2E", 600 - int(second - pause[1])))
        return {"second": second,
                **parse_scoreboard_text(f"{label} MI-TEMPS {clock // 60}:{clock % 60:02d} CNM {h}-{a} GWP")}
    return read_at


def test_goals_of_a_french_half_match_are_found():
    goals = [(30.0, "h"), (100.0, "a"), (140.0, "h")]
    read = _half_match(goals)
    sparse = [read(s) for s in (0.0, 13.3, 26.6, 39.9, 53.2, 66.6, 79.9, 93.2, 106.5, 119.8, 133.1, 146.4, 159.8)]
    refined = refine_observations(sparse, read, budget=40)
    windows = [c for c in infer_candidates(refined, [])
               if c.event_type.startswith(("score_change_window", "goal_candidate"))]
    assert len(windows) == 3  # avant : 0 (toutes les lectures en jeu prises pour la pause)
    for w, (t, _side) in zip(sorted(windows, key=lambda c: c.second), goals):
        assert w.evidence["bracket_start_second"] <= t + 0.01 <= w.evidence["bracket_end_second"] + 0.01
