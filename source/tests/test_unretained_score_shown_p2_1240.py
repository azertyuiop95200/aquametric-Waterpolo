"""P2-1240 : « 1 lecture du score (sur 4 lectures OCR du bandeau…) » sans jamais dire laquelle quand elle n'est ni
retenue (relue ≥ 2 fois à ≥ 65 %) ni « moins sûre » (relue ≥ 2 fois sous 65 %) — sonde Chromium du passage 484 (deux
vidéos importées sur téléphone). La lecture la plus récente est montrée « non retenue, à vérifier », jamais comme score."""
from jinja2 import Environment, FileSystemLoader

from services.analysis_diagnostics import analysis_diagnostics


def _row(second, home, away, conf, replay=False):
    return {"second": second, "home_score": home, "away_score": away, "ocr_confidence": conf, "period": 1,
            "clock_seconds": 400 - second, "numbers": [home, away], "raw_text": f"{home} {away} Q1", "is_replay": replay,
            "is_break": False, "is_final": False}


def _html(rows):
    diag = analysis_diagnostics({"observations": rows}, [])
    env = Environment(loader=FileSystemLoader("templates"))
    return diag, env.get_template("analysis_scoreboard_evidence.html").render(
        snapshot={"diagnostics": diag, "automatic": {"observations": rows, "candidates": []}, "verified_events": []})


def test_single_reading_is_named_as_not_retained():
    diag, html = _html([_row(4.0, 0, 8, .81)])
    assert diag["latest_repeated_score"] is None and diag["score_readings"] == 1
    assert diag["unretained_score"] == {"left": 0, "right": 8, "second": 4.0, "confidence": .81, "count": 1}
    assert 'id="unretainedScore"' in html and "<strong>0–8</strong> à 4,0 s (confiance 81 %), lue une seule fois" in html
    assert "non retenue comme score" in html and "Dernier score relu" not in html


def test_most_recent_of_differing_readings_with_its_count():
    diag, _ = _html([_row(10, 1, 0, .9), _row(20, 2, 0, .5), _row(30, 1, 0, .4), _row(40, 9, 9, .99, replay=True)])
    # 1–0 lu 2 fois (une seule fois à ≥ 65 %) : ni retenu, ni « moins sûr » (une seule lecture faible de chaque score) ;
    # le ralenti (replay) n'est jamais pris.
    assert diag["later_uncertain_score"] is None
    assert diag["unretained_score"] == {"left": 1, "right": 0, "second": 30.0, "confidence": .4, "count": 2}


def test_not_shown_when_a_score_is_retained_or_reported_as_less_sure():
    retained = [_row(10, 2, 2, .8), _row(20, 2, 2, .8), _row(30, 3, 2, .9)]
    diag, html = _html(retained)
    assert diag["latest_repeated_score"] and diag["unretained_score"] is None and 'id="unretainedScore"' not in html
    weak = [_row(10, 3, 2, .5), _row(20, 3, 2, .6)]
    diag, html = _html(weak)
    assert diag["later_uncertain_score"] and diag["unretained_score"] is None and 'id="unretainedScore"' not in html
    diag, html = _html([])
    assert diag["unretained_score"] is None and 'id="unretainedScore"' not in html
