"""P2-1258 : « Dernier score relu : 3–2 à 17,0 s » alors que le bandeau était relu 3–2 jusqu'à 39,8 s avec une confiance
< 65 % (sonde du passage 493, vidéo synthétique) : la page laissait croire que la suite n'avait pas été lue. Ces lectures
sont désormais mentionnées (sans changer le score retenu ni l'instant de la dernière lecture sûre)."""
from jinja2 import Environment, FileSystemLoader

from services.analysis_diagnostics import analysis_diagnostics


def _row(second, home, away, conf):
    return {"second": second, "home_score": home, "away_score": away, "ocr_confidence": conf, "period": 1,
            "clock_seconds": None, "numbers": [home, away], "raw_text": f"GRA {home}-{away} LIL Q1", "is_replay": False,
            "is_break": False, "is_final": False}


ROWS = [_row(5.68, 3, 7, .70), _row(8.52, 3, 2, .817), _row(11.36, 3, 2, .45), _row(17.04, 3, 2, .883),
        _row(28.39, 3, 2, .425), _row(39.75, 3, 2, .507)]


def _html(diag, rows):
    env = Environment(loader=FileSystemLoader("templates"))
    return env.get_template("analysis_scoreboard_evidence.html").render(
        snapshot={"diagnostics": diag, "automatic": {"observations": rows, "candidates": []}, "verified_events": []})


def test_later_weak_readings_of_the_same_score_are_counted():
    d = analysis_diagnostics({"observations": ROWS}, [])
    latest = d["latest_repeated_score"]
    assert (latest["left"], latest["right"], latest["second"]) == (3, 2, 17.04)
    assert latest["weak_same_count"] == 2 and latest["weak_same_until"] == 39.75
    assert d["later_uncertain_score"] is None
    html = _html(d, ROWS)
    assert "Dernier score relu : 3–2</strong> à 17,0 s." in html
    assert 'id="latestScoreWeakSame"' in html and "2 fois jusqu’à 39,8 s" in html


def test_no_mention_without_later_weak_same_readings():
    rows = ROWS[:4] + [_row(30, 4, 2, .45)]
    d = analysis_diagnostics({"observations": rows}, [])
    assert "weak_same_until" not in d["latest_repeated_score"]
    assert 'id="latestScoreWeakSame"' not in _html(d, rows)
