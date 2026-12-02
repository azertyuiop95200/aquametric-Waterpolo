from services.auto_consistency import reconcile


def act(second, kind, side, **kw):
    base = dict(second=second, event_type=kind, side=side, cap_number=None, confidence=.9, counted=True,
                evidence="geste visible", team_evidence=kw.pop("team_evidence", "bonnet blanc vers la cage"),
                cap_colour=kw.pop("cap_colour", "unknown"), segment_index=0)
    base.update(kw)
    return base


SEG = [{"index": i, "start": i * 60.0, "end": (i + 1) * 60.0, "state": "in_play",
        "team_cap_colour": "white", "opponent_cap_colour": "blue"} for i in range(10)]


def counted(rows, kind, side=None):
    return [a for a in rows if a["counted"] and a["event_type"] == kind and (side is None or a["side"] == side)]


def test_scoreboard_adds_missing_goal_attributes_unknown_and_rejects_extra():
    actions = [act(50, "goal", "for"), act(130, "goal", "unknown"), act(200, "goal", "for")]
    readings = [{"second": 60, "team_score": 1, "opponent_score": 0},
                {"second": 140, "team_score": 1, "opponent_score": 1},
                {"second": 290, "team_score": 1, "opponent_score": 2},
                {"second": 300, "team_score": 1, "opponent_score": 2}]
    rows, st = reconcile(actions, SEG, readings)
    assert len(counted(rows, "goal", "for")) == 1          # but à 200 s non confirmé (score resté à 1)
    assert len(counted(rows, "goal", "against")) == 2      # 130 s attribué + 1 ajouté
    assert st["buts_attribues_score"] == 1 and st["buts_ajoutes_score"] == 1 and st["buts_ecartes_score"] == 1
    assert st["score_final_lu"] == {"for": 1, "against": 2}


def test_saved_shot_followed_by_goal_is_one_shot_and_save_is_cancelled():
    rows, st = reconcile([act(10, "shot_on_target", "against"), act(11, "save", "for"), act(12, "goal", "against")], SEG, [])
    assert not counted(rows, "shot_on_target") and not counted(rows, "save")
    assert st["doublons_tir"] == 1 and st["arrets_contredits"] == 1


def test_penalty_and_exclusion_inferred_and_dead_time_dropped():
    seg = [dict(SEG[0], state="pre_match")] + SEG[1:]
    rows, st = reconcile([act(20, "shot_off_target", "for"), act(70, "goal", "for", shot_type="penalty"),
                          act(130, "power_play_start", "against")], seg, [])
    assert not counted(rows, "shot_off_target")
    assert len(counted(rows, "penalty_earned", "for")) == 1
    assert len(counted(rows, "exclusion_earned", "against")) == 1


def test_colour_assigns_unknown_and_period_from_scoreboard():
    actions = [act(s, "pass_complete", "for", cap_colour="white") for s in (5, 6, 7)]
    actions.append(act(70, "turnover", "unknown", cap_colour="blue", team_evidence=""))
    actions.append(act(80, "turnover", "for", cap_colour="blue", team_evidence="tableau de score"))
    rows, st = reconcile(actions, SEG, [{"second": 60, "period": 2, "game_clock_seconds": 400}])
    assert [a["side"] for a in rows if a["event_type"] == "turnover"] == ["against", "against"]
    assert next(a for a in rows if a["second"] == 80)["period"] == 2
    assert next(a for a in rows if a["second"] == 80)["game_clock_seconds"] == 380


def test_tolerant_parser_keeps_scoreboard_state_and_colours():
    from services.video_action_schema import parse_segment_observation
    text = ('{"scene":"water_polo","state":"in_play","team_cap_colour":"white","opponent_cap_colour":"weird",'
            '"scoreboard":[{"second":3,"team_score":"2","opponent_score":5,"period":1},{"second":"x"}],'
            '"actions":[{"second":4,"event_type":"goal","side":"for","confidence":0.9,"evidence":"tir au fond des filets",'
            '"team_evidence":"bonnet blanc","shot_type":"penalty","cap_colour":"white","extra":1}],"summary":"ok"}')
    obs, dropped = parse_segment_observation(text)
    assert obs["state"] == "in_play" and obs["team_cap_colour"] == "white" and obs["opponent_cap_colour"] == "unknown"
    assert obs["scoreboard"][0]["opponent_score"] == 5 and obs["actions"][0]["shot_type"] == "penalty"


def test_swapped_end_screen_reading_does_not_create_phantom_goals():
    goals = [act(30 * k, "goal", "for") for k in range(1, 10)] + [act(30 * k + 5, "goal", "against") for k in range(1, 26)]
    readings = [{"second": 30 * k + 2, "team_score": min(k, 9), "opponent_score": k} for k in range(1, 26)]
    readings += [{"second": 800, "team_score": 25, "opponent_score": 9}, {"second": 820, "team_score": 25, "opponent_score": 9}]
    rows, st = reconcile(goals, SEG + [dict(SEG[0], index=20, start=600.0, end=900.0)], readings)
    assert st["score_final_lu"] == {"for": 9, "against": 25}
    assert st.get("buts_ajoutes_score", 0) == 0 and st["lectures_inversees"] == 2
    assert len(counted(rows, "goal", "for")) == 9


def test_sanction_mirror_and_discipline_duplicates():
    rows, st = reconcile([act(100, "exclusion_committed", "for"), act(104, "exclusion_committed", "for"),
                          act(300, "penalty_earned", "against"), act(310, "goal", "against", shot_type="penalty"),
                          act(311, "goal", "against")], SEG, [])
    assert len(counted(rows, "exclusion_committed", "for")) == 1 and len(counted(rows, "exclusion_earned", "against")) == 1
    assert len(counted(rows, "penalty_committed", "for")) == 1
    assert len(counted(rows, "goal", "against")) == 1
    assert counted(rows, "goal", "against")[0]["shot_type"] == "penalty"


def test_discipline_pass_doubles_plan_when_enabled(monkeypatch):
    import importlib
    import services.youtube_direct_actions as yt
    monkeypatch.setenv("AQUAMETRIC_DISCIPLINE_PASS", "1")
    monkeypatch.setenv("AQUAMETRIC_PASSING_PASS", "0")
    plan = yt.action_plan(125)
    assert len(plan) == 6 and [s.get("pass") for s in plan[3:]] == ["discipline"] * 3
    assert [s["index"] for s in plan] == list(range(6))


def test_token_per_minute_429_is_not_taken_for_a_daily_limit():
    from services.video_action_provider import _per_minute_limit
    long_msg = ("You exceeded your current quota, please check your plan and billing details. For more information "
                "on this error, head to: https://ai.google.dev/gemini-api/docs/rate-limits. To monitor your current "
                "usage, head to: https://ai.dev/rate-limit. * Quota exceeded for metric: "
                "generativelanguage.googleapis.com/generate_content_free_tier_input_token_count, limit: 250000. "
                "Please retry in 21.5s.")
    assert _per_minute_limit(long_msg) == (5.0, 22.5)
    assert _per_minute_limit("Quota exceeded for quota_id GenerateRequestsPerDayPerProjectPerModel-FreeTier")[0] is None
