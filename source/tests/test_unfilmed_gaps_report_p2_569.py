"""P2-569 : morceau du match absent de la vidéo à l'intérieur d'une période filmée, MÊME sans changement de score.
P1-568 ne le signalait que quand un but y tombait (fenêtre à vérifier). Sans but, le rapport laissait croire que la
vidéo couvrait la période en continu : aucune mention nulle part."""
from jinja2 import Environment, FileSystemLoader

from services.analysis_diagnostics import analysis_diagnostics
from services.autonomous_engine import unfilmed_gaps
from services.scoreboard_ocr import parse_scoreboard_text


def r(second, text):
    return {"second": float(second), "ocr_confidence": 0.9, "raw_text": text, **parse_scoreboard_text(text)}


PART1 = [r(0, "Q2 7:00 CNM 3-2 GWP"), r(20, "Q2 6:40 CNM 3-2 GWP"), r(60, "Q2 6:00 CNM 3-2 GWP"),
         r(120, "Q2 5:00 CNM 3-2 GWP")]
JUMP_NO_GOAL = PART1 + [r(130, "Q2 3:00 CNM 3-2 GWP"), r(140, "Q2 2:50 CNM 3-2 GWP"), r(160, "Q2 2:30 CNM 3-2 GWP")]


def test_gap_without_score_change_is_detected():
    [gap] = unfilmed_gaps(JUMP_NO_GOAL)
    assert gap["period"] == 2 and gap["clock_before"] == 300 and gap["clock_after"] == 180
    assert gap["second_before"] == 120.0 and gap["second_after"] == 130.0 and gap["missing_play_s"] == 110.0


def test_gap_with_goal_is_detected_too():
    rows = PART1 + [r(130, "Q2 3:00 CNM 4-2 GWP"), r(140, "Q2 2:50 CNM 4-2 GWP"), r(160, "Q2 2:30 CNM 4-2 GWP")]
    assert len(unfilmed_gaps(rows)) == 1


def test_continuous_footage_has_no_gap():
    rows = PART1 + [r(150, "Q2 5:00 CNM 3-2 GWP"), r(180, "Q2 4:40 CNM 4-2 GWP"), r(190, "Q2 4:30 CNM 4-2 GWP"),
                    r(230, "Q2 3:50 CNM 4-2 GWP")]
    assert unfilmed_gaps(rows) == []


def test_single_misread_clock_is_not_a_gap():
    rows = PART1 + [r(130, "Q2 1:50 CNM 3-2 GWP"), r(140, "Q2 4:40 CNM 3-2 GWP"), r(150, "Q2 4:30 CNM 3-2 GWP")]
    assert unfilmed_gaps(rows) == []


def test_period_change_is_not_a_gap():
    rows = PART1 + [r(300, "Q3 8:00 CNM 3-2 GWP"), r(310, "Q3 7:50 CNM 3-2 GWP"), r(320, "Q3 7:40 CNM 3-2 GWP")]
    assert unfilmed_gaps(rows) == []


def test_double_speed_capture_rate_is_respected():
    # Capture ×2 lue avant remise à l'échelle : 60 s de chrono en 30 s de vidéo = normal.
    rows = [r(0, "Q1 8:00 A 0-0 B"), r(10, "Q1 7:40 A 0-0 B"), r(20, "Q1 7:20 A 0-0 B"), r(50, "Q1 6:20 A 0-0 B"),
            r(60, "Q1 6:00 A 0-0 B")]
    assert unfilmed_gaps(rows, rate=2.0) == []
    jump = rows[:3] + [r(30, "Q1 5:00 A 0-0 B"), r(40, "Q1 4:40 A 0-0 B"), r(50, "Q1 4:20 A 0-0 B")]
    [gap] = unfilmed_gaps(jump, rate=2.0)
    assert gap["missing_play_s"] == 120.0 and gap["video_elapsed_s"] == 20.0


def test_input_observations_are_not_mutated():
    rows = [dict(o) for o in JUMP_NO_GOAL]
    unfilmed_gaps(rows)
    assert rows == JUMP_NO_GOAL


def _auto(rows):
    return {"observations": rows, "candidates": [], "summary": {}}


def test_diagnostics_list_and_message():
    diag = analysis_diagnostics(_auto(JUMP_NO_GOAL), [])
    [gap] = diag["unfilmed_gaps"]
    assert gap["label"] == ("Q2 : chrono 5:00 → 3:00 entre 120,0 s et 130,0 s de la vidéo, environ 110 s de jeu absentes")
    assert "1 morceau de jeu absent de la vidéo" in diag["message"] and "110 s" in diag["message"]


def test_diagnostics_without_gap_unchanged():
    diag = analysis_diagnostics(_auto(PART1), [])
    # P2-1458 : vidéo filmée seulement en Q2 : « Période Q1 absente de la vidéo » est dit (juste) ; aucun morceau absent
    # à l'intérieur de la période filmée.
    assert diag["unfilmed_gaps"] == [] and "morceau" not in diag["message"]
    assert "Période Q1 absente de la vidéo" in diag["message"]


def test_evidence_block_lists_the_gaps():
    env = Environment(loader=FileSystemLoader("templates"))
    auto = _auto(JUMP_NO_GOAL)
    html = env.get_template("analysis_scoreboard_evidence.html").render(
        snapshot={"diagnostics": analysis_diagnostics(auto, []), "automatic": auto, "verified_events": []})
    assert 'id="unfilmedGaps"' in html and "Q2 : chrono 5:00 → 3:00" in html
    html = env.get_template("analysis_scoreboard_evidence.html").render(
        snapshot={"diagnostics": analysis_diagnostics(_auto(PART1), []), "automatic": _auto(PART1),
                  "verified_events": []})
    assert 'id="unfilmedGaps"' not in html
