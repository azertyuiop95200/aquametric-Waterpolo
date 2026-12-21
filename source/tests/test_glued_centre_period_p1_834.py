"""P1-834 : période au centre du bandeau collée au score de droite (sonde réelle 1080p, moteur du site) : toute la 2e
période manquait, et le rapport affirmait qu'elle était « absente de la vidéo »."""
import pytest

from services.analysis_diagnostics import analysis_diagnostics
from services.autonomous_engine import infer_candidates
from services.scoreboard_ocr import known_team_names, parse_scoreboard_text


def _read(text, home="ROUEN", away="NICE"):
    with known_team_names([home], [away]):
        p = parse_scoreboard_text(text)
    return p["home_score"], p["away_score"], p["period"], p["clock_seconds"]


@pytest.mark.parametrize("text, expected", [
    ("ROUEN 1 Q2ONICE", (1, 0, 2, None)), ("ROUEN 1 Q2O NICE", (1, 0, 2, None)), ("ROUEN 1 Q21 NICE", (1, 1, 2, None)),
    ("ROUEN 9 Q410 NICE", (9, 10, 4, None)), ("ROUEN1Q21NICE", (1, 1, 2, None)), ("ROUEN 1 QT31 NICE", (1, 1, 3, None)),
    ("ROUEN 1 P21 NICE", (1, 1, 2, None)), ("ROUENO Q1ONICE", (0, 0, 1, None)),
    ("ROUEN 1 Q2 6:331 NICE", (1, 1, 2, 393)), ("ROUEN 1 Q26:331NICE", (1, 1, 2, 393)),
    ("ROUEN 1 Q2 6:33ONICE", (1, 0, 2, 393)), ("ROUEN 1-ONICEQ2 6:33", (1, 0, 2, 393))])
def test_glued_reads(text, expected):
    assert _read(text) == expected


def test_nothing_is_guessed():
    assert _read("ROUEN 1 Q2ORLEANS", away="ORLEANS")[:2] == (None, None)  # score perdu : jamais un 0
    assert _read("MONACO Q21 NICE", home="MONACO")[:2] == (None, None)  # score de gauche perdu
    assert _read("IRAQ2 3 NICE", home="IRAQ")[2] is None  # le Q du nom n'est pas une période
    assert _read("ROUEN 1 0:453 NICE")[:2] == (None, None)  # dixièmes au point perdu (0:45.3)
    assert _read("ROUEN 1 Q7:5 NICE")[:2] == (None, None)


def _obs(second, home, away, period):
    return {"second": second, "home_score": home, "away_score": away, "period": period, "clock_seconds": None,
            "ocr_confidence": 0.93, "raw_text": f"ROUEN {home} Q{period} {away} NICE"}


def _message(rows, **kw):
    cands = infer_candidates(rows, [], **kw)
    change = [c for c in cands if c.event_type == "period_change_candidate"]
    diag = analysis_diagnostics({"observations": rows, "summary": {}, "candidates": [
        {"second": c.second, "event_type": c.event_type, "evidence": c.evidence} for c in cands]}, [])
    return change[0].summary, diag


def test_long_unread_passage_is_not_called_absent():
    rows = [_obs(t, 0, 0, 1) for t in (0, 13, 26, 39, 52)] + [_obs(t, 1, 1, 3) for t in (128, 141, 154, 167)]
    summary, diag = _message(rows)
    assert "Q2 jamais lue" in summary and "76 s" in summary and "0-0 → 1-1" in summary and "absente" not in summary
    assert "Période Q2 jamais lue au tableau" in diag["message"] and "absente" not in diag["message"]
    assert diag["missing_periods"] == [2] and diag["unread_periods"] == [2]  # toujours comptée comme non couverte


def test_consecutive_reads_still_say_absent():
    rows = [_obs(t, 0, 0, 1) for t in (0, 13, 26, 39, 52)] + [_obs(t, 1, 1, 3) for t in (65, 78, 91, 104)]
    summary, diag = _message(rows)
    assert "Q2 absente de la vidéo" in summary and "Période Q2 absente de la vidéo" in diag["message"]
    assert diag["unread_periods"] == []
