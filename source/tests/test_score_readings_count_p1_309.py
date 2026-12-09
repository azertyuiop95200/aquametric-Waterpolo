"""P1-309 : « N lectures du score » comptait toutes les lectures OCR du bandeau, y compris le texte illisible ou un
chrono sans score (vidéo sans tableau : « 6 lectures du score » alors qu'aucun score n'avait été reconnu)."""
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from services.analysis_diagnostics import analysis_diagnostics

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"


def _fragment(diag, observations):
    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape())
    return env.get_template("analysis_scoreboard_evidence.html").render(
        snapshot={"diagnostics": diag, "automatic": {"observations": observations}})


def test_unreadable_ocr_text_is_not_counted_as_score_readings():
    rows = [{"second": s, "raw_text": t, "ocr_confidence": .4} for s, t in ((0, "00:00:00. 008"), (3, "ane"), (6, "ee"))]
    diag = analysis_diagnostics({"observations": rows}, [])
    assert diag["observations"] == 3 and diag["score_readings"] == 0
    html = _fragment(diag, rows)
    assert "0 lecture du score (sur 3 lectures OCR du bandeau" in html
    assert "3 lectures du score" not in html


def test_readable_scores_keep_the_plain_count():
    rows = [{"second": s, "raw_text": f"Q1 {h} 0", "home_score": h, "away_score": 0, "ocr_confidence": .9}
            for s, h in ((0, 0), (10, 1), (20, 1))]
    diag = analysis_diagnostics({"observations": rows}, [])
    assert diag["score_readings"] == 3
    html = _fragment(diag, rows)
    assert "3 lectures du score ·" in html and "lectures OCR du bandeau" not in html


def test_saved_diagnostics_without_the_new_field_fall_back_to_all_readings():
    diag = {"outcome": "partial", "message": "m", "observations": 2, "verified_events": 0, "goal_candidates": 0}
    assert "2 lectures du score ·" in _fragment(diag, [])


def test_coach_report_counts_score_readings_instead_of_a_bare_yes():
    import json
    from types import SimpleNamespace
    from services.reporting import _score_readings
    rows = [{"second": 0, "raw_text": "ane"}, {"second": 5, "home_score": 2, "away_score": 1}, "pas un dict"]
    assert _score_readings(SimpleNamespace(observations_json=json.dumps(rows))) == 1
    assert _score_readings(SimpleNamespace(observations_json="{cassé")) == 0
    assert _score_readings(None) == 0
    template = (TEMPLATES / "report.html").read_text(encoding="utf-8")
    assert "'OUI' if report.data_quality.ocr_available" not in template
    assert "du score au tableau d’affichage" in template
