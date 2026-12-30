"""P2-1260 : fichiers Q1 puis Q2 dont le premier s'arrête avant la fin de la période (dernière lecture « Q1 6:30 », puis
« Q2 7:00 » 2 s plus tard) : la fin de Q1 (au moins 6 min 28 s de jeu) manquait à la vidéo sans que le rapport le dise
(seuls les trous À L'INTÉRIEUR d'une période étaient signalés). Rien n'est compté : morceau signalé « à vérifier »."""
from jinja2 import Environment, FileSystemLoader

from services.analysis_diagnostics import analysis_diagnostics
from services.autonomous_engine import period_end_gaps


def _row(second, period, clock, home=3, away=2):
    return {"second": float(second), "home_score": home, "away_score": away, "ocr_confidence": .9, "period": period,
            "clock_seconds": clock, "numbers": [home, away], "raw_text": f"GRA {home}-{away} LIL Q{period}",
            "is_replay": False, "is_break": False, "is_final": False}


def _q1_then_q2(last_q1_clock=390, gap_s=2.0, q1_step=-10):
    rows = [_row(t, 1, 420 + q1_step * k) for k, t in enumerate(range(0, 31, 10))]
    rows[-1] = _row(30, 1, last_q1_clock)
    rows += [_row(30 + gap_s, 2, 420), _row(40 + gap_s, 2, 410), _row(50 + gap_s, 2, 400)]
    return rows


def test_missing_end_of_period_is_reported():
    gaps = period_end_gaps(_q1_then_q2())
    assert len(gaps) == 1
    g = gaps[0]
    assert (g["kind"], g["period"], g["clock_before"], g["second_before"], g["second_after"]) == ("period_end", 1, 390, 30.0, 32.0)
    assert g["missing_play_s"] == 388.0
    d = analysis_diagnostics({"observations": _q1_then_q2()}, [])
    assert [x["label"] for x in d["unfilmed_gaps"]] == [
        "fin de Q1 : dernier chrono lu 6:30 à 30,0 s, puis Q2 dès 32,0 s de la vidéo, au moins 388 s de jeu absentes"]
    assert "au moins 388 s de jeu absentes)" in d["message"] and "de jeu au chrono" not in d["message"]
    assert "au moins 388 s de jeu absentes" in d["message"]
    html = Environment(loader=FileSystemLoader("templates")).get_template("analysis_scoreboard_evidence.html").render(
        snapshot={"diagnostics": d, "automatic": {"observations": _q1_then_q2(), "candidates": []}, "verified_events": []})
    assert 'id="unfilmedGaps"' in html and "fin de Q1 : dernier chrono lu 6:30" in html


def test_period_ending_on_video_is_not_reported():
    # Q1 lu à 0:15 puis Q2 2 min plus tard (pause entre périodes) : rien ne manque.
    rows = [_row(0, 1, 45), _row(10, 1, 35), _row(30, 1, 15), _row(150, 2, 420), _row(160, 2, 410)]
    assert period_end_gaps(rows) == []
    # chrono encore à 1:00 mais 3 min de vidéo jusqu'à Q2 : la fin de Q1 peut être filmée (tableau illisible).
    rows = [_row(0, 1, 80), _row(10, 1, 70), _row(20, 1, 60), _row(200, 2, 420), _row(210, 2, 410)]
    assert period_end_gaps(rows) == []


def test_counting_up_clock_or_lone_reading_is_not_trusted():
    # chrono qui MONTE (temps écoulé, pas restant) : aucune conclusion.
    rows = [_row(0, 1, 360), _row(10, 1, 370), _row(20, 1, 380), _row(30, 1, 390), _row(32, 2, 0), _row(42, 2, 10)]
    assert period_end_gaps(rows) == []
    # une seule lecture de Q2 (peut-être une erreur d'OCR de la période) : rien.
    rows = _q1_then_q2()[:5]
    assert period_end_gaps(rows) == []
