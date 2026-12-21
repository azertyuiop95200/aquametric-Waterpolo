"""P2-544 : « Dernier score relu » ne retient que les lectures ≥ 65 % ; des lectures plus récentes, relues plusieurs fois
à l'identique mais moins sûres (3–2 relu 4 fois à 54–64 %), disparaissaient sans mention (sonde du passage 314)."""
from jinja2 import Environment, FileSystemLoader

from services.analysis_diagnostics import analysis_diagnostics


def _row(second, home, away, conf, clock):
    return {"second": second, "home_score": home, "away_score": away, "ocr_confidence": conf, "period": 1,
            "clock_seconds": clock, "numbers": [home, away], "raw_text": f"{home} {away} Q1", "is_replay": False,
            "is_break": False, "is_final": False}


ROWS = [_row(131, 2, 2, .73, 348), _row(170, 2, 2, .75, 309), _row(177, 3, 2, .54, 303),
        _row(183, 3, 2, .64, 296), _row(196, 3, 2, .61, 283), _row(209, 3, 2, .54, 270)]


def test_later_repeated_weak_readings_are_reported_not_retained():
    d = analysis_diagnostics({"observations": ROWS}, [])
    assert d["latest_repeated_score"] == {"left": 2, "right": 2, "second": 170}
    assert d["later_uncertain_score"] == {"left": 3, "right": 2, "count": 4, "second": 209.0}


def test_single_weak_reading_or_same_score_is_not_reported():
    assert analysis_diagnostics({"observations": ROWS[:3]}, [])["later_uncertain_score"] is None
    same = ROWS[:2] + [_row(190, 2, 2, .5, 290), _row(200, 2, 2, .5, 280)]
    assert analysis_diagnostics({"observations": same}, [])["later_uncertain_score"] is None


def test_weak_readings_before_the_retained_score_are_ignored():
    rows = [_row(10, 1, 0, .5, 470), _row(20, 1, 0, .5, 460)] + ROWS[:2]
    assert analysis_diagnostics({"observations": rows}, [])["later_uncertain_score"] is None


def test_evidence_block_shows_the_later_uncertain_score():
    env = Environment(loader=FileSystemLoader("templates"))
    diag = analysis_diagnostics({"observations": ROWS}, [])
    html = env.get_template("analysis_scoreboard_evidence.html").render(
        snapshot={"diagnostics": diag, "automatic": {"observations": ROWS, "candidates": []}, "verified_events": []})
    assert "Dernier score relu : 2–2" in html
    assert 'id="laterUncertainScore"' in html and "3–2 relu 4 fois" in html and "209,0 s" in html
    assert "Non retenu comme score" in html
