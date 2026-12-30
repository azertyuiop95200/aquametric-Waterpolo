"""P3-2060 : lien YouTube en 2 parties, partie 1 recapturée courte, les deux équipes marquent entre deux lectures
(0–0 → 1–1) : la chronologie liste deux « Variation du score au tableau — gauche / droite du bandeau (à vérifier) »,
mais le bloc des mesures disait « 16 lectures du score · 0 changement de score candidat à vérifier » (sonde 646
`sonde_youtube_capture.py --parties 2 --lille-saut --recapture courte-apres --vitesse 1`)."""
from jinja2 import Environment, FileSystemLoader

from services.analysis_diagnostics import analysis_diagnostics


def _row(second, home, away):
    return {"second": second, "home_score": home, "away_score": away, "ocr_confidence": .9, "period": 1,
            "clock_seconds": 400 - second, "numbers": [home, away], "raw_text": f"{home} {away} Q1", "is_replay": False,
            "is_break": False, "is_final": False}


def _html(candidates):
    rows = [_row(0, 0, 0), _row(4, 0, 0), _row(90, 1, 1), _row(94, 1, 1)]
    auto = {"observations": rows, "candidates": candidates}
    diag = analysis_diagnostics(auto, [])
    env = Environment(loader=FileSystemLoader("templates"))
    return diag, env.get_template("analysis_scoreboard_evidence.html").render(
        snapshot={"diagnostics": diag, "automatic": auto, "verified_events": []})


def test_score_change_windows_are_counted_as_candidates():
    cands = [{"event_type": "score_change_window_home", "second": 4.0},
             {"event_type": "score_change_window_away", "second": 4.0}]
    diag, html = _html(cands)
    assert diag["goal_candidates"] == 0 and diag["score_change_windows"] == 2
    assert "2 changements de score candidats à vérifier" in html
    assert "0 changement de score candidat" not in html


def test_goal_candidates_alone_unchanged():
    diag, html = _html([{"event_type": "goal_candidate_home", "second": 50.0}])
    assert diag["score_change_windows"] == 0 and "1 changement de score candidat à vérifier" in html
    _, html = _html([])
    assert "0 changement de score candidat à vérifier" in html
