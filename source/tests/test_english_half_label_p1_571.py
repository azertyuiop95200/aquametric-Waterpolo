"""P1-571 : match en deux mi-temps affiché en anglais ou en abrégé (« 1ST HALF », « 2ND HALF », « HALF 2 », « H2 », « 2H »).

Avant : « 2ND HALF » devenait la période 2 = Q2 (frise « Période 1 / Période 2 », rapport statistique qui codait la 2e
mi-temps en Q2 — avant le changement de côté — et annonçait Q3 / Q4 « sans événement ») ; « HALF 2 3:12 CNM 4 3 GWP »,
« H2 … », « 2H … », « 2NDHALF … » fabriquaient 2–4, « HALF 1 5:40 CNM 1 0 GWP » 1–1. Même règle que P1-570 (français) :
libellé retiré, période inconnue (une mi-temps n'est pas un quart-temps : rien deviné).
"""
import pytest

from analytics.app_bridge import usable_period_bounds
from services.autonomous_engine import _status_kind, infer_candidates, infer_periods
from services.scoreboard_ocr import parse_scoreboard_text
from services.scoreboard_refine import refine_observations


def _key(text):
    r = parse_scoreboard_text(text)
    return r["period"], r["clock_seconds"], r["home_score"], r["away_score"], r["is_break"]


@pytest.mark.parametrize("text,expected", [
    ("1ST HALF 5:40 CNM 4-3 GWP", (None, 340, 4, 3, False)),
    ("2ND HALF 5:40 CNM 4-3 GWP", (None, 340, 4, 3, False)),
    ("2ND HALF 3:12 CNM 4 3 GWP", (None, 192, 4, 3, False)),
    ("CNM 4 3 GWP 2ND HALF 3:12", (None, 192, 4, 3, False)),
    ("CNM 5 4 GWP- 2ND HALF 0:45", (None, 45, 5, 4, False)),   # lecture Tesseract réelle
    ("FIRST HALF 6:00 CNM 0 0 GWP", (None, 360, 0, 0, False)),
    ("SECOND HALF 1:05 CNM 7 6 GWP", (None, 65, 7, 6, False)),
    # Sans tiret : le numéro de la mi-temps n'est jamais un score (avant : 2–4 / 1–1).
    ("2NDHALF 3:12 CNM 4 3 GWP", (None, 192, 4, 3, False)),
    ("HALF 2 3:12 CNM 4 3 GWP", (None, 192, 4, 3, False)),
    ("HALF 1 5:40 CNM 1 0 GWP", (None, 340, 1, 0, False)),
    ("H2 3:12 CNM 4 3 GWP", (None, 192, 4, 3, False)),
    ("CNM 4 3 GWP H1 5:40", (None, 340, 4, 3, False)),
    ("2H 3:12 CNM 4 3 GWP", (None, 192, 4, 3, False)),
])
def test_half_label_is_neither_a_quarter_nor_a_score(text, expected):
    assert _key(text) == expected
    assert _status_kind({**parse_scoreboard_text(text), "second": 0.0}) == "live_or_unknown"


@pytest.mark.parametrize("text,expected", [
    # Libellés de quart-temps inchangés.
    ("2ND QTR 3:12 CNM 4 3 GWP", (2, 192, 4, 3, False)),
    ("2ND 3:12 CNM 4 3 GWP", (2, 192, 4, 3, False)),
    ("Q2 3:12 CNM 4 3 GWP", (2, 192, 4, 3, False)),
    ("3RD QUARTER 3:12 CNM 4 3 GWP", (3, 192, 4, 3, False)),
    # Le chiffre des minutes du chrono n'est jamais pris pour le numéro de mi-temps.
    ("HALF 1:30 CNM 4-3 GWP", (None, 90, 4, 3, False)),
    # Un nom d'équipe « H2O » n'est pas un libellé de mi-temps.
    ("Q1 5:40 H2O 4-3 GWP", (1, 340, 4, 3, False)),
])
def test_other_labels_unchanged(text, expected):
    assert _key(text) == expected


def test_half_time_screen_is_still_the_pause():
    r = parse_scoreboard_text("CNM 4-3 GWP HALF TIME")
    assert (r["home_score"], r["away_score"], r["is_break"]) == (4, 3, True)
    # « HALF » seul (statut coupé, ambigu) : décision P1-560 inchangée, aucun score.
    assert parse_scoreboard_text("CNM 6-5 GWP HALF")["home_score"] is None


def _half_match(goals, pause=(60.0, 85.0), labels=("1ST HALF", "2ND HALF")):
    def read_at(second):
        h = sum(1 for t, side in goals if side == "h" and second >= t)
        a = sum(1 for t, side in goals if side == "a" and second >= t)
        if pause[0] <= second < pause[1]:
            return {"second": second, **parse_scoreboard_text(f"CNM {h}-{a} GWP HALF TIME")}
        label, clock = ((labels[0], 600 - int(second)) if second < pause[0]
                        else (labels[1], 600 - int(second - pause[1])))
        return {"second": second,
                **parse_scoreboard_text(f"{label} {clock // 60}:{clock % 60:02d} CNM {h} {a} GWP")}
    return read_at


SPARSE = (0.0, 13.3, 26.6, 39.9, 53.2, 66.6, 79.9, 93.2, 106.5, 119.8, 133.1, 146.4, 159.8)


@pytest.mark.parametrize("labels", [("1ST HALF", "2ND HALF"), ("HALF 1", "HALF 2"), ("H1", "H2")])
def test_english_half_match_goals_found_and_no_quarter_invented(labels):
    goals = [(30.0, "h"), (100.0, "a"), (140.0, "h")]
    read = _half_match(goals, labels=labels)
    refined = refine_observations([read(s) for s in SPARSE], read, budget=40)
    windows = [c for c in infer_candidates(refined, [])
               if c.event_type.startswith(("score_change_window", "goal_candidate"))]
    assert len(windows) == 3
    for w, (t, _side) in zip(sorted(windows, key=lambda c: c.second), goals):
        assert w.evidence["bracket_start_second"] <= t + 0.01 <= w.evidence["bracket_end_second"] + 0.01
    # Aucun score fabriqué avec le numéro de la mi-temps.
    assert {(r["home_score"], r["away_score"]) for r in refined if r.get("home_score") is not None} <= {
        (0, 0), (1, 0), (1, 1), (2, 1)}
    # Avant : « Période 1 / Période 2 » = Q1 / Q2 → la 2e mi-temps codée en Q2 dans le rapport statistique.
    periods = infer_periods(refined, 160.0)
    assert periods == []
    assert usable_period_bounds([{"number": p["period"], "start": p["start_second"], "end": p["end_second"]}
                                 for p in periods]) == []
