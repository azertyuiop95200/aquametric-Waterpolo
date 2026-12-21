"""P1-559 : annonce de la période suivante pendant la pause (« NEXT: Q2 1:30 », « UP NEXT 3RD QUARTER »,
« COMING UP: Q3 2:00 », « À SUIVRE : 2E PÉRIODE », « PROCHAIN QT 2 »).

Sonde réelle (vidéo H.264 160 s, bandeau « CNM 1-0 GWP NEXT: Q2 m:ss » pendant 25 s de pause, moteur
`scan_local_video` → OCR Tesseract → relecture dense → `infer_periods`) : la période 2 commençait à 66,6 s, en pleine
pause, au lieu de 93,2 s (première lecture « Q2 7:44 ») ; le décompte de la pause était lu comme chrono de Q2.
"""
import pytest

from services.autonomous_engine import _status_kind, infer_candidates, infer_periods
from services.scoreboard_ocr import parse_scoreboard_text
from services.scoreboard_refine import refine_observations


@pytest.mark.parametrize("text", [
    "CNM 1-0 GWP NEXT: Q2 1:30", "NEXT: Q2 1:30 CNM 1 - 0 GWP", "UP NEXT 3RD QUARTER 2:00 CNM 1-0 GWP",
    "COMING UP: Q3 2:00", "À SUIVRE : 2E PÉRIODE 1:30 CNM 1 - 0 GWP", "PROCHAIN QT 2 1:30",
    "PROCHAINE PERIODE 2:00 CNM 1-0 GWP", "CNM 1-0 GWP NEXT: OT1 2:00", "NEXT - QUARTER 4 0:45",
])
def test_next_period_announcement_gives_no_period_and_no_clock(text):
    r = parse_scoreboard_text(text)
    assert r["period"] is None and r["clock_seconds"] is None
    assert r["is_break"] is True


def test_announcement_keeps_the_displayed_score():
    r = parse_scoreboard_text("CNM 1-0 GWP NEXT: Q2 1:30")
    assert (r["home_score"], r["away_score"]) == (1, 0)
    assert _status_kind({"second": 1.0, **r}) == "break"


@pytest.mark.parametrize("text,expected", [
    ("Q2 3:12 CNM 2-1 GWP", (2, 192, 2, 1)),
    ("NEXT GEN 2 Q2 3:12 CNM 2-1 GWP", (2, 192, 2, 1)),   # « NEXT » sans libellé de période : nom d'équipe possible
    ("Q2 3:12 NEXT 2 1 GWP", (2, 192, 2, 1)),
    ("Q3 4:10 QUART NEXT 3 2", (3, 250, 3, 2)),
])
def test_next_without_period_label_is_not_a_break(text, expected):
    r = parse_scoreboard_text(text)
    assert r["is_break"] is False
    assert (r["period"], r["clock_seconds"], r["home_score"], r["away_score"]) == expected


def test_announcement_does_not_start_next_period_early():
    rows = [
        {"second": 53.0, **parse_scoreboard_text("Q1 6:14 CNM 1-0 GWP")},
        {"second": 66.6, **parse_scoreboard_text("CNM 1-0 GWP NEXT: Q2 0:24")},
        {"second": 79.9, **parse_scoreboard_text("CNM 1-0 GWP NEXT: Q2 0:10")},
        {"second": 93.2, **parse_scoreboard_text("Q2 7:44 CNM 1-0 GWP")},
        {"second": 99.8, **parse_scoreboard_text("Q2 7:31 CNM 1-0 GWP")},
    ]
    periods = {p["period"]: p for p in infer_periods(rows, 160.0)}
    assert periods[2]["start_second"] == 93.2
    assert periods[1]["end_second"] == 53.0
    period_changes = [c for c in infer_candidates(rows, []) if "période" in c.to_dict().get("summary", "")]
    assert [round(c.second, 1) for c in period_changes] == [93.2]


# --- (b) score affiché sur l'écran d'annonce, décompte coupé par la zone ---------------------------------------------

@pytest.mark.parametrize("text,score", [
    ("CNM 1-1GWP NEXT: Q2 0:2", (1, 1)), ("CNM 1 - 1 GWP- NEXT: Q2 O:1", (1, 1)), ("CNM 10-9 GWP NEXT Q4 0:", (10, 9)),
    ("CNM 1-1 GWP 2ND QUARTER STARTS IN 1:30", (1, 1)), ("Q3 STARTS IN 1:30 CNM 3-2 GWP", (3, 2)),
])
def test_score_on_announcement_screen_is_read_despite_cut_countdown(text, score):
    r = parse_scoreboard_text(text)
    assert r["is_break"] is True and (r["period"], r["clock_seconds"]) == (None, None)
    assert (r["home_score"], r["away_score"]) == score


def test_announcement_with_extra_number_gives_no_score():
    r = parse_scoreboard_text("CNM 1-1 GWP NEXT: Q2 0:2 3")
    assert r["home_score"] is None and r["away_score"] is None


# --- (c) relecture dense : une pause entre deux lectures n'arrête plus la relecture ----------------------------------

def _truth_with_break(goals, pause=(60.0, 85.0)):
    """Vidéo simulée : Q1 jusqu'à 60 s, écran d'annonce 60–85 s (score affiché), Q2 ensuite."""
    def read_at(second):
        h = sum(1 for t, side in goals if side == "h" and second >= t)
        a = sum(1 for t, side in goals if side == "a" and second >= t)
        if pause[0] <= second < pause[1]:
            return {"second": second, **parse_scoreboard_text(f"CNM {h}-{a} GWP NEXT: Q2 0:{int(pause[1] - second):02d}")}
        q, clock = (1, 480 - int(second)) if second < pause[0] else (2, 480 - int(second - pause[1]))
        return {"second": second, **parse_scoreboard_text(f"Q{q} {clock // 60}:{clock % 60:02d} CNM {h}-{a} GWP")}
    return read_at


def _goal_windows(cands):
    return [c for c in cands if c.event_type.startswith(("score_change_window", "goal_candidate"))]


def test_goals_around_a_break_are_reread_on_both_sides_of_the_pause():
    goals = [(58.0, "h"), (59.5, "a"), (87.0, "h"), (140.0, "a")]
    read = _truth_with_break(goals)
    sparse = [read(s) for s in (0.0, 13.3, 26.6, 39.9, 53.2, 66.6, 79.9, 93.2, 106.5, 119.8, 133.1, 146.4, 159.8)]
    refined = refine_observations(sparse, read, budget=40)
    windows = _goal_windows(infer_candidates(refined, []))
    assert len(windows) == 4  # avant : 0-0 → 2-1 sur 53–93 s, deux fenêtres pour trois buts
    for w in windows:
        start, end = w.evidence["bracket_start_second"], w.evidence["bracket_end_second"]
        assert end - start <= 4.0
        assert not (60.0 <= start and end <= 85.0)  # jamais une fenêtre dans la pause
    truths = sorted(t for t, _s in goals)
    covered = [any(w.evidence["bracket_start_second"] < t <= w.evidence["bracket_end_second"] for w in windows)
               for t in truths]
    assert all(covered)
    periods = {p["period"]: p for p in infer_periods(refined, 160.0)}
    assert 85.0 <= periods[2]["start_second"] <= 90.0


def test_break_with_hidden_score_still_abandons_the_gap_and_replays_never_split():
    calls = []

    def read(second):
        calls.append(second)
        return {"second": second, **parse_scoreboard_text("REPLAY Q1 7:00 CNM 1-0 GWP")}

    sparse = [{"second": 0.0, **parse_scoreboard_text("Q1 8:00 CNM 0-0 GWP")},
              {"second": 100.0, **parse_scoreboard_text("Q1 6:00 CNM 1-0 GWP")}]
    refined = refine_observations(sparse, read, budget=10)
    assert len(calls) == 1 and len(refined) == 3
