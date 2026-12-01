from types import SimpleNamespace

from services.ultimate_analytics import _basic


def ev(kind):
    return SimpleNamespace(event_type=kind, note="", context_meta=None)


def test_shot_accuracy_ignores_unknown_outcomes_and_efficiency_uses_all_shots():
    b = _basic([ev("goal"), ev("shot_on_target"), ev("shot_off_target"), ev("shot_unknown")])
    assert b["shots"] == 4
    assert b["shot_accuracy_pct"] == round(100 * 2 / 3, 1)
    assert b["scoring_efficiency_pct"] == 25.0


def test_derived_saves_from_opponent_shots_on_target():
    from services.video_action_report import _derive_goalkeeping
    own, opp = {}, {"shots_on_target": 10, "goals": 7}
    _derive_goalkeeping(own, opp)
    assert own["saves_derived"] == 3
    assert own["save_pct_derived"] == 30.0
