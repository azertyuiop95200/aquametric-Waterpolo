"""R25 : corrections de logique du rapport automatique et passes spécialisées."""
import pytest

from services.auto_consistency import reconcile, orient_by_names, _period_starts_from_breaks
from services.auto_derived import derive, effective_time
from services import specialist_passes as sp


def A(t, ev, side, **k):
    d = dict(second=t, event_type=ev, side=side, counted=True, confidence=.8, cap_number=None,
             segment_index=0, team_evidence="bonnet clair", cap_colour="unknown")
    d.update(k)
    return d


# --- 1. contre-attaques mesurées depuis la récupération ------------------------------------

def test_isolated_shots_after_saves_are_not_counterattacks():
    acts, t = [], 100
    for i in range(10):
        s = "for" if i % 2 == 0 else "against"
        acts += [A(t, "shot_on_target", s), A(t + .5, "save", "against" if s == "for" else "for")]
        t += 30
    _, st, _ = derive(acts)
    assert st["situations"] == {"even_attack": 10}


def test_quick_shot_after_save_is_a_counterattack():
    acts = [A(100, "shot_on_target", "against"), A(100.5, "save", "for"), A(108, "shot_off_target", "for")]
    ev, st, poss = derive(acts)
    assert poss[-1]["situation"] == "counterattack"
    assert any(e["event_type"] == "late_recovery" and e["perspective"] == "against" for e in ev)


# --- 2. situation penalty ---------------------------------------------------------------

def test_penalty_shot_gives_penalty_situation_even_after_exclusion():
    acts = [A(100, "pass_complete", "for"), A(105, "exclusion_committed", "against"),
            A(110, "goal", "for", shot_type="penalty", zone="penalty")]
    ev, st, _ = derive(acts)
    assert st["situations"] == {"penalty": 1}
    assert [e["phase"] for e in ev if e["event_type"] == "goal"] == ["penalty"]


# --- 3. orientation du tableau par les noms -------------------------------------------------

def test_scoreboard_consistently_reversed_is_fixed_by_team_names():
    reads = [{"second": 110, "team_score": 0, "opponent_score": 1, "team_label": "CN MARSEILLE", "opponent_label": "GRANVILLE WP"},
             {"second": 210, "team_score": 1, "opponent_score": 1, "team_label": "CN MARSEILLE", "opponent_label": "GRANVILLE WP"},
             {"second": 310, "team_score": 2, "opponent_score": 1}]
    acts = [A(100, "goal", "for"), A(200, "goal", "against"), A(300, "goal", "against")]
    out, st = reconcile(acts, [], reads, team="Granville", opponent="Marseille")
    goals = [(a["second"], a["side"]) for a in out if a["event_type"] == "goal" and a["counted"]]
    assert goals == [(100, "for"), (200, "against"), (300, "against")]
    assert st["score_final_lu"] == {"for": 1, "against": 2} and st["lectures_inversees_nom"] == 3


def test_name_orientation_ignores_unrelated_labels():
    reads = [{"second": 1, "team_score": 1, "opponent_score": 0, "team_label": "HOME", "opponent_label": "GUEST"}]
    out, n = orient_by_names(reads, "Granville", "Marseille")
    assert n == 0 and out[0]["team_score"] == 1


# --- 4. buts déduits d'un long écart : heure inconnue ----------------------------------------

def test_goals_deduced_from_final_score_only_have_unknown_time():
    out, st = reconcile([A(500, "goal", "against")], [], [{"second": 3000, "team_score": 0, "opponent_score": 7}])
    deduced = [a for a in out if a["event_type"] == "goal" and a.get("derived")]
    assert len(deduced) == 6 and all(a["time_unknown"] and a.get("period") is None for a in deduced)
    _, st2, poss = derive(out)
    assert all(not a.get("time_unknown") for p in poss for a in p["actions"])


# --- 5. arrêt retiré avec le tir fusionné au but ---------------------------------------------

def test_save_between_merged_shot_and_goal_is_dropped():
    out, st = reconcile([A(100, "shot_on_target", "for"), A(100.5, "save", "against"), A(102.6, "goal", "for")], [], [])
    assert [(a["event_type"], a["counted"]) for a in out if a["event_type"] != "save" or not a.get("derived")] == [
        ("shot_on_target", False), ("save", False), ("goal", True)]
    assert st["arrets_contredits"] == 1


def test_unsaved_shot_on_target_gets_a_deduced_save():
    out, st = reconcile([A(100, "shot_on_target", "for")], [], [])
    saves = [a for a in out if a["event_type"] == "save" and a["counted"]]
    assert len(saves) == 1 and saves[0]["side"] == "against" and saves[0]["derived"] and st["arrets_deduits"] == 1
    out2, st2 = reconcile([A(100, "shot_on_target", "for"), A(100.6, "save", "against")], [], [])
    assert st2.get("arrets_deduits", 0) == 0


# --- 6. quarts-temps estimés à partir des pauses ---------------------------------------------

def test_periods_numbered_from_three_longest_breaks():
    segs = [{"index": i, "start": i * 60, "end": (i + 1) * 60,
             "state": "pre_match" if i == 0 else "break" if i in (10, 20, 21, 30) else "in_play"} for i in range(40)]
    assert _period_starts_from_breaks(segs) == [660, 1320, 1860]
    acts = [A(i * 60 + 30, "shot_off_target", "for") for i in (5, 15, 25, 35)]
    out, st = reconcile(acts, segs, [])
    assert [a["period"] for a in out if a["event_type"] == "shot_off_target"] == [1, 2, 3, 4]
    assert all(a.get("period_estimated") for a in out if a["event_type"] == "shot_off_target")


def test_fewer_than_three_breaks_assign_no_period():
    segs = [{"index": i, "start": i * 60, "end": (i + 1) * 60, "state": "break" if i == 10 else "in_play"} for i in range(20)]
    out, _ = reconcile([A(30, "shot_off_target", "for")], segs, [])
    assert out[0].get("period") is None


# --- 7. faute offensive -------------------------------------------------------------------

def test_foul_by_team_in_possession_ends_attack_as_offensive_foul():
    acts = [A(100, "pass_complete", "for"), A(104, "foul", "for"), A(110, "shot_off_target", "against")]
    _, st, poss = derive(acts)
    assert poss[0]["outcome"] == "offensive_foul" and poss[1]["side"] == "against"


# --- voyants de fautes personnelles ------------------------------------------------------

def test_foul_lights_add_sanction_with_cap_number_and_mirror():
    reads = [{"second": 100, "team_score": 0, "opponent_score": 0, "team_fouls": []},
             {"second": 160, "team_score": 0, "opponent_score": 0, "team_fouls": [{"cap_number": 5, "fouls": 1}]},
             {"second": 220, "team_score": 0, "opponent_score": 0, "team_fouls": [{"cap_number": 5, "fouls": 1}]}]
    out, st = reconcile([], [], reads)
    committed = [a for a in out if a["event_type"] == "exclusion_committed"]
    earned = [a for a in out if a["event_type"] == "exclusion_earned"]
    assert len(committed) == 1 and committed[0]["cap_number"] == 5 and committed[0]["side"] == "for"
    assert len(earned) == 1 and earned[0]["side"] == "against"
    assert st["fautes_personnelles_lues"] == {"for": {"5": 1}}


def test_foul_light_names_an_existing_exclusion_instead_of_duplicating():
    reads = [{"second": 100, "team_score": 0, "opponent_score": 0},
             {"second": 160, "team_score": 0, "opponent_score": 0, "team_fouls": [{"cap_number": 9, "fouls": 1}]}]
    out, st = reconcile([A(150, "exclusion_committed", "for")], [], reads)
    committed = [a for a in out if a["event_type"] == "exclusion_committed" and a["counted"]]
    assert len(committed) == 1 and committed[0]["cap_number"] == 9 and st["bonnets_par_voyant"] == 1


# --- temps de jeu effectif ------------------------------------------------------------------

def test_effective_time_from_clock_readings():
    reads = [{"second": 0, "period": 1, "game_clock_seconds": 480}, {"second": 100, "period": 1, "game_clock_seconds": 420},
             {"second": 130, "period": 1, "game_clock_seconds": 300},   # saut impossible : ignoré
             {"second": 400, "period": 2, "game_clock_seconds": 480}]
    et = effective_time(reads)
    assert et["par_periode"] == {"1": 60} and et["total_seconds"] == 60
    assert effective_time([]) is None


# --- passes spécialisées -------------------------------------------------------------------

@pytest.mark.specialist_passes
def test_plan_extra_passes_adds_passing_and_discipline(monkeypatch):
    monkeypatch.setenv("AQUAMETRIC_DISCIPLINE_PASS", "1")
    monkeypatch.setenv("AQUAMETRIC_PASSING_PASS", "1")
    base = [{"index": 0, "start": 0, "end": 60, "status": "complete", "result": {"x": 1}},
            {"index": 1, "start": 60, "end": 90, "status": "pending"}]
    plan = sp.plan_extra_passes(base)
    assert [s.get("pass") for s in plan] == [None, None, "discipline", "discipline", "passing", "passing"]
    assert [s["index"] for s in plan] == list(range(6))
    assert all(s["status"] == "pending" and "result" not in s for s in plan[2:])


def test_filter_pass_actions():
    acts = [A(1, "goal", "for"), A(2, "pass_complete", "for"), A(3, "exclusion_committed", "against"),
            A(4, "goal", "for", shot_type="penalty")]
    assert [a["event_type"] for a in sp.filter_pass_actions("passing", acts)] == ["pass_complete"]
    assert [a["second"] for a in sp.filter_pass_actions("discipline", acts)] == [3, 4]
    assert sp.filter_pass_actions(None, acts) == acts


def test_passing_pass_replaces_main_pass_counts():
    rows = [dict(A(10, "pass_complete", "for"), source_pass="main"),
            dict(A(11, "pass_complete", "for"), source_pass="passing"),
            dict(A(12, "bad_pass", "against"), source_pass="passing"),
            dict(A(70, "pass_complete", "for"), source_pass="main")]
    segs = [{"pass": "passing", "status": "complete", "start": 0, "end": 60}]
    rows, st = sp.apply_specialist_passes(rows, segs)
    assert [r["counted"] for r in rows] == [False, True, True, True]
    assert st["passes_remplacees"] == 1 and st["passes_specialisees"] == 2


def test_focus_segments_prioritise_goals_and_skip_known_caps():
    plan = [{"index": 0, "status": "complete", "start": 0, "end": 60, "result": {"scene": "water_polo", "state": "in_play", "actions": [
        A(10, "shot_on_target", "for"), A(20, "goal", "against"), A(30, "goal", "for", cap_number=4),
        A(40, "exclusion_committed", "for"), A(50, "pass_complete", "for")]}}]
    segs = sp.focus_segments(plan, duration=60, limit=2)
    assert [s["target"]["event_type"] for s in segs] == ["goal", "exclusion_committed"]
    assert segs[0]["start"] == 14 and segs[0]["end"] == 23 and segs[0]["pass"] == "focus"
    assert [s["index"] for s in segs] == [1, 2]


def test_focus_reading_names_action_without_inventing():
    rows = [A(20, "goal", "against"), A(40, "goal", "for")]
    segs = [{"pass": "focus", "status": "complete", "target": {"second": 20, "event_type": "goal"},
             "result": {"focus": {"found": True, "cap_number": 7, "side": "against", "cap_colour": "blue",
                                  "confidence": .8, "evidence": "Numéro 7 lisible sur le bonnet bleu"}}},
            {"pass": "focus", "status": "complete", "target": {"second": 40, "event_type": "goal"},
             "result": {"focus": {"found": True, "cap_number": 3, "side": "against", "confidence": .9, "evidence": "x"}}}]
    rows, st = sp.apply_specialist_passes(rows, segs)
    assert rows[0]["cap_number"] == 7 and rows[0]["identity_source"] == "focus"
    assert rows[1]["cap_number"] is None          # équipe contradictoire : rien n'est forcé
    assert st["bonnets_lus"] == 1 and st["extraits_cibles"] == 2


def test_parse_focus_rejects_unreadable_numbers():
    assert sp.parse_focus('```json\n{"found": true, "cap_number": 11, "side": "for", "confidence": 0.7, "evidence": "11 lisible"}\n```')["cap_number"] == 11
    assert sp.parse_focus('{"found": true, "cap_number": 11, "evidence": ""}')["found"] is False
    assert sp.parse_focus('{"found": true, "cap_number": 99, "evidence": "x"}')["cap_number"] is None
