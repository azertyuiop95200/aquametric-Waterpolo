from services.auto_derived import derive, build_possessions
from services.elite_performance import elite_report


def act(t, kind, side, **kw):
    return dict(second=float(t), event_type=kind, side=side, counted=True, cap_number=None, **kw)


def test_possessions_situations_and_derived_counters():
    actions = [
        act(10, "pass_complete", "for"), act(14, "shot_on_target", "for"), act(15, "save", "against"),
        act(20, "shot_on_target", "against"), act(21, "goal", "against"),                       # contre-attaque 5 s
        act(40, "pass_complete", "for"), act(45, "exclusion_committed", "against"),
        act(46, "exclusion_earned", "for"), act(55, "goal", "for"),                              # 6c5 réussi
        act(70, "pass_complete", "against"), act(75, "foul", "for"), act(80, "turnover", "against", cause="handling"),
        act(90, "timeout", "for"),
    ]
    events, stats, poss = derive(actions)
    sides = [(p["side"], p["outcome"], p["situation"]) for p in poss]
    assert sides[0] == ("for", "save", "even_attack")
    assert sides[1] == ("against", "goal", "counterattack")
    assert ("for", "goal", "power_play") in sides
    r = elite_report(events, scope="automatic")
    team, opp = r["team"], r["opponent"]
    assert team["goals"] == 1 and opp["goals"] == 1
    assert team["goals_against"] == 1 and team["save_pct"] is None or team["save_pct"] == 0.0
    assert opp["saves"] == 1 and opp["goals_against"] == 1 and opp["save_pct"] == 50.0
    assert team["power_play_completed"] == 1 and team["power_play_conversion"] == 100.0
    assert opp["penalty_kill_completed"] == 1 and opp["penalty_kill_success"] == 0.0
    assert opp["counterattacks"] == 1 and team["late_recoveries"] == 1
    assert team["exclusions_earned"] == 1 and opp["exclusions_committed"] == 1
    assert opp["fouls_earned"] == 1 and team["fouls_committed"] == 1
    assert opp["unforced_errors"] == 1 and team["timeouts"] == 1
    assert team["swimoffs_won"] == 1 and opp["swimoffs_lost"] == 1
    assert team["possession_ends"] >= 2 and team["attack_conversion"] is not None
    assert team["shot_conversion"] == 50.0      # portée automatique : buts / tirs


def test_gap_without_observation_closes_attack_unclassified():
    poss = build_possessions([act(0, "pass_complete", "for"), act(60, "pass_complete", "for")])
    assert [p["outcome"] for p in poss] == ["unknown", "unknown"]


def test_period_boundary_gives_swim_off_and_period_end():
    segs = [{"start": 0, "end": 60, "state": "in_play"}, {"start": 60, "end": 120, "state": "break"},
            {"start": 120, "end": 180, "state": "in_play"}]
    events, stats, poss = derive([act(10, "pass_complete", "for"), act(130, "pass_complete", "against")], segs, [])
    kinds = [(e["event_type"], e["perspective"]) for e in events]
    assert ("swim_off_won", "for") in kinds and ("swim_off_won", "against") in kinds
    assert stats["debuts_periode"] == 1
