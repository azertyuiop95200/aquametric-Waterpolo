"""P2-1508 : but lu au tableau sans but codé proche, codage SANS instant vidéo (buts situés au chrono lu, P2-1506) : le
message demandait de vérifier « l'instant vidéo du but codé », que personne n'a saisi — c'est la période / le chrono."""
from analytics.scoreboard_clock import board_goals_messages

from tests.test_coded_goal_vs_board_p2_1385 import NAMES, OBS
from tests.test_untimed_goals_vs_board_p2_1506 import _untimed


def test_untimed_coding_asks_for_period_or_clock():
    rows = [_untimed("A", 400, "faute", ""), _untimed("A", 390), _untimed("B", 300, "faute", "")]
    msgs = board_goals_messages(rows, OBS, NAMES, placed_goals=True)
    assert len(msgs) == 1 and msgs[0].endswith("but oublié au codage, ou période ou chrono du but codé à vérifier."), msgs


def test_timed_coding_keeps_video_instant_wording():
    rows = [dict(_untimed("A", 400, "faute", ""), video_s=20.0), dict(_untimed("A", 390), video_s=30.0),
            dict(_untimed("B", 300, "faute", ""), video_s=120.0)]
    msgs = board_goals_messages(rows, OBS, NAMES, placed_goals=True)
    assert len(msgs) == 1 and msgs[0].endswith("ou instant vidéo du but codé à vérifier."), msgs
