"""P1-588 : un instant « inf » (codage, candidat ou action vidéo) faisait planter toute la chronologie unifiée
(OverflowError dans video_clock) ; la ligne est désormais gardée, sans instant."""
from services.unified_timeline import unified_timeline


def test_infinite_instants_kept_untimed():
    t = unified_timeline(coded=[{"video_s": "inf", "type": "tir", "periode": 1, "chrono": "7:00"}],
                         candidates=[{"second": float("inf"), "event_type": "goal_candidate_home"},
                                     {"second": 30, "event_type": "whistle_candidate"}],
                         video_actions=[{"second": float("-inf"), "label": "tir"}, {"second": float("nan"), "label": "x"}])
    assert t["total"] == 5 and t["untimed"] == 4
    assert [r["video_time"] for r in t["rows"]] == ["00:30", "", "", "", ""]
