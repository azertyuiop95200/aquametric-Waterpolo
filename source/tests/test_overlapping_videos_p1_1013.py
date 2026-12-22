"""P1-1013 : vidéos d'un même match qui se recouvrent : le but vu à la fin de l'une et revu au début de la suivante n'est
compté qu'une fois, et le rapport dit pourquoi."""
from services.youtube_parts import aggregate_captures
from tests.test_goals_across_video_parts_p1_865 import _capture, _goals, _rows

GOALS = [(100, "g"), (580, "d"), (900, "g")]


def test_goal_seen_in_two_overlapping_videos_is_counted_once():
    # Vidéo 2 reprise 40 s avant la fin de la vidéo 1 (début placé à 600 s, sa durée connue) : avant, « 1-0 → 1-1 » deux fois.
    auto = aggregate_captures([_capture(1, 0.0, _rows(GOALS, 0, 600)), _capture(2, 600.0, _rows(GOALS, 560, 1200))], 2)["automatic"]
    goals = _goals(auto)
    assert [(g["evidence"]["before"], g["evidence"]["after"]) for g in goals] == [([0, 0], [1, 0]), ([1, 0], [1, 1]), ([1, 1], [2, 1])]
    assert goals[1]["partie"] == 1 and goals[1]["evidence"]["seen_again_in_part"] == 2
    assert "compté une seule fois" in goals[1]["summary"]
    assert any("se recouvrent" in str(x) for x in auto["limitations"])


def test_videos_that_follow_each_other_are_unchanged():
    auto = aggregate_captures([_capture(1, 0.0, _rows(GOALS, 0, 600)), _capture(2, 600.0, _rows(GOALS, 600, 1200))], 2)["automatic"]
    assert len(_goals(auto)) == 3
    assert not any("se recouvrent" in str(x) for x in auto["limitations"])
    assert not any("seen_again_in_part" in g["evidence"] for g in _goals(auto))


def test_same_video_uploaded_twice_counts_its_goals_once():
    rows = _rows(GOALS, 0, 1200)
    auto = aggregate_captures([_capture(1, 0.0, rows), _capture(2, 1200.0, [dict(r) for r in rows])], 2)["automatic"]
    assert len(_goals(auto)) == 3
