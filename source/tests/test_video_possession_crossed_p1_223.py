"""P1-223 : possession vidéo « pour » contenant un début de possession adverse -> intervalle écarté, dit dans la note."""
import pytest

pytest.importorskip("sqlalchemy")


def _row(kind, second, segment=0, side="for", counted=True):
    return dict(event_type=kind, second=second, segment_index=segment, side=side, counted=counted)


def test_interval_spanning_opponent_possession_start_is_discarded():
    from services.video_action_report import bounded_possessions
    result = bounded_possessions([_row("possession_start", 1), _row("possession_start", 4, side="against"),
                                  _row("possession_end", 6, side="against"), _row("possession_end", 9)])
    assert [(i["side"], i["start_second"]) for i in result["intervals"]] == [("against", 4)]
    assert "1 intervalle écarté" in result["note"]


def test_opponent_start_in_other_segment_or_uncounted_does_not_discard():
    from services.video_action_report import bounded_possessions
    result = bounded_possessions([_row("possession_start", 1), _row("possession_start", 4, segment=1, side="against"),
                                  _row("possession_start", 5, side="against", counted=False), _row("possession_end", 9)])
    assert result["count"] == 1 and result["intervals"][0]["start_second"] == 1
    assert "écarté" not in result["note"]


def test_opponent_start_exactly_at_boundary_keeps_interval():
    from services.video_action_report import bounded_possessions
    result = bounded_possessions([_row("possession_start", 1), _row("possession_end", 9),
                                  _row("possession_start", 9, side="against")])
    assert result["count"] == 1
