"""P2-838 : temps de jeu lu au tableau pour les lignes repérées sur la vidéo ; rien d'inventé hors lectures cohérentes."""
from analysis_result_clean_v2 import _unified_timeline


def _obs(second, period, clock, **more):
    return {"second": second, "period": period, "clock_seconds": clock, "ocr_confidence": 0.9, **more}


def _snapshot(observations, seconds, **automatic):
    return {"automatic": {"observations": observations, "candidates": [
        {"second": s, "event_type": "goal_candidate_home", "summary": "x"} for s in seconds], **automatic}}


READINGS = [_obs(30, 1, 60), _obs(40, 1, 50), _obs(50, 1, 40), _obs(95, 2, 475)]


def _times(snapshot, stats=None):
    return [r["match_time"] for r in _unified_timeline(snapshot, stats)["rows"]]


def test_candidate_gets_the_clock_read_on_the_board():
    assert _times(_snapshot(READINGS, [35, 40])) == ["P1 0:55 (tableau)", "P1 0:50 (tableau)"]


def test_nothing_invented_between_periods_after_the_last_read_or_without_reads():
    assert _times(_snapshot(READINGS, [70, 300])) == ["", ""]
    assert _times(_snapshot([], [35])) == [""]


def test_reads_of_a_previous_video_are_not_used():
    assert _times(_snapshot(READINGS, [35], stale_source=True)) == [""]


def test_coded_event_keeps_its_own_time():
    stats = {"timeline": [{"periode": 1, "chrono": "0:58", "equipe": "A", "type": "tir", "video_s": 35}]}
    assert _times(_snapshot(READINGS, []), stats) == ["P1 0:58"]
