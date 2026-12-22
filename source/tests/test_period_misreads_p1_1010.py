"""P1-1010 : périodes mal lues isolées mais proches (séparées par une seule bonne lecture) : jamais une période « absente »
fabriquée, jamais un but perdu (« buts non filmés, non comptés »)."""
import random

from services.autonomous_engine import infer_candidates, without_period_spikes
from services.youtube_parts import aggregate_captures
from tests.test_goals_across_video_parts_p1_865 import _capture, _goals, _rows


def _set_periods(rows, length, wrong):
    for r in rows:
        r["period"] = 1 + int(r["second"] // (length / 4))
        if r["second"] in wrong:
            r["period"], r["ocr_confidence"] = wrong[r["second"]], .6
    return rows


def _scores(rows):
    return [c for c in infer_candidates(rows, []) if c.event_type.startswith(("goal_candidate_", "score_change_window_"))]


def test_two_close_isolated_misreads_do_not_hide_a_goal():
    # « Q1 ×n, Q4, Q1, Q3, Q1 ×n » ; but à 375 s : la lecture « Q3 » est la première du nouveau score.
    goals = [(101, "g"), (375, "d"), (456, "g")]
    rows = _set_periods(_rows(goals, 0, 1600, step=6), 1600, {368.0: 4, 380.0: 3})
    cands = infer_candidates(rows, [])
    away = [c for c in _scores(rows) if c.evidence["side"] == "away"]
    assert len(away) == 1 and away[0].event_type == "goal_candidate_away"  # avant : aucun, « Période Q2 absente »
    assert not [c for c in cands if c.event_type == "period_change_candidate" and c.second < 400]
    rejected = [r["second"] for r in without_period_spikes(rows) if "period_rejected" in r]
    assert rejected == [368.0, 380.0]


def test_double_misread_next_to_a_single_one_is_rejected_too():
    # « Q3 ×n, Q1, Q1, Q3 ×3, Q2, Q3 ×n » : le Q2 isolé coupait le voisin en deux (trop court pour écarter « Q1, Q1 »).
    goals = [(1000, "d"), (1393, "g")]
    rows = _set_periods(_rows(goals, 0, 2400, step=6), 2400, {1382.0: 1, 1388.0: 1, 1412.0: 2})
    home = [c for c in _scores(rows) if c.evidence["side"] == "home"]
    assert len(home) == 1 and home[0].event_type == "goal_candidate_home"
    changes = [c for c in infer_candidates(rows, []) if c.event_type == "period_change_candidate"]
    assert [(c.evidence["before_period"], c.evidence["after_period"]) for c in changes] == [(1, 2), (2, 3), (3, 4)]


def test_real_period_change_with_a_misread_is_kept():
    # Vrai passage Q1 → Q2 avec une lecture isolée « Q1 » juste après : rien d'écarté qui soit entre les deux.
    rows = _set_periods(_rows([(100, "g")], 0, 800, step=6), 800, {206.0: 1})
    assert not [r for r in without_period_spikes(rows) if "period_rejected" in r]


def test_random_period_misreads_lose_no_goal_whole_or_split():
    lost = extra = 0
    for seed in range(80):
        rnd = random.Random(seed)
        length = rnd.choice([1600, 2400])
        goals, t = [], rnd.randint(30, 120)
        while t < length - 20:
            goals.append((t, rnd.choice("gd")))
            t += rnd.randint(70, 300)
        rows = _rows(goals, 0, length, step=6)
        wrong = {r["second"]: rnd.choice([1, 2, 3, 4]) for r in rows if rnd.random() < .05}
        _set_periods(rows, length, wrong)
        cuts = [0] + sorted(rnd.sample(range(200, length - 200), 2)) + [length]
        caps = [_capture(i + 1, float(cuts[i]), [dict(r, second=r["second"] - cuts[i]) for r in rows
                                                 if cuts[i] <= r["second"] < cuts[i + 1]]) for i in range(3)]
        for found in (_scores(rows), [type("C", (), {"evidence": c["evidence"]}) for c in _goals(aggregate_captures(caps, 3)["automatic"])]):
            for side, code in (("home", "g"), ("away", "d")):
                truth = sum(1 for _, s in goals if s == code)
                got = sum(1 for c in found if c.evidence["side"] == side)
                lost += max(0, truth - got)
                extra += max(0, got - truth)
    assert lost == 0  # avant : 6 buts perdus sur 160 analyses
    assert extra == 0


def test_short_burst_at_the_end_of_a_video_is_not_a_second_goal_p1_1011():
    # « 1-2 » lu « 2-2 » sur 3 images près de la fin de la vidéo 1 : démenti coupé par la fin de la vidéo (< 60 s), but
    # compté dans la partie 1, puis le VRAI 1-2 → 2-2 dans la partie 2 : avant, deux buts pour un.
    goals = [(54, "d"), (303, "g"), (586, "d"), (873, "g"), (1098, "g")]
    rows = _rows(goals, 0, 1200, step=6)
    for r in rows:
        if 740 <= r["second"] <= 752:
            r["home_score"], r["ocr_confidence"] = 2, .6
    cuts = [0, 790, 1200]
    caps = [_capture(i + 1, float(cuts[i]), [dict(r, second=r["second"] - cuts[i]) for r in rows
                                             if cuts[i] <= r["second"] < cuts[i + 1]]) for i in range(2)]
    assert sum(1 for c in _goals(caps[0]["automatic"]) if c["evidence"]["side"] == "home") == 2  # démenti coupé
    home = [c for c in _goals(aggregate_captures(caps, 2)["automatic"]) if c["evidence"]["side"] == "home"]
    assert [c["event_type"] for c in home] == ["goal_candidate_home"] * 3
    assert home[1]["second"] > 870 and home[1]["evidence"]["earlier_disproved_reading"]["second"] == 740.0
    assert "un seul but" in home[1]["summary"]


def test_burst_never_followed_by_the_same_goal_is_left_alone_p1_1011():
    # Sans but identique plus tard, rien ne change (pas de démenti complet : la fin du match coupe tout).
    goals = [(100, "g")]
    rows = _rows(goals, 0, 900, step=6)
    for r in rows:
        if 740 <= r["second"] <= 752:
            r["home_score"], r["ocr_confidence"] = 2, .6
    caps = [_capture(1, 0.0, [r for r in rows if r["second"] < 790]), _capture(2, 790.0, [dict(r, second=r["second"] - 790) for r in rows if r["second"] >= 790])]
    before = [c["event_type"] for c in _goals(caps[0]["automatic"])]
    assert [c["event_type"] for c in _goals(aggregate_captures(caps, 2)["automatic"])] == before


def test_burst_disproved_by_the_other_team_scoring_before_the_video_ends_p2_1012():
    # « 2-2, 3-2 ×3 (faux), 2-2, 2-3 ×8 » puis fin de la vidéo : démenti de moins de 60 s, mais par un but ADVERSE (un ralenti
    # montre l'ancien score, jamais un but de l'autre équipe). Avant : 3-2 restait la référence, le but adverse était perdu.
    goals = [(69, "g"), (345, "g"), (486, "d"), (727, "d"), (870, "d")]
    rows = _rows(goals, 607, 922, step=6)
    for r in rows:
        if 241 <= r["second"] <= 255:  # 3 lectures (849, 855, 861 s du match)
            r["home_score"], r["ocr_confidence"] = 3, .6
    cands = _scores(rows)
    assert [(c.event_type, c.evidence["before"], c.evidence["after"]) for c in cands] == [
        ("goal_candidate_away", [2, 1], [2, 2]), ("goal_candidate_away", [2, 2], [2, 3])]


def test_real_goal_then_short_replay_of_the_old_score_is_still_a_goal_p2_1012():
    # Vrai but 2-2 → 3-2 puis l'ANCIEN score rediffusé 40 s jusqu'à la fin de la vidéo : toujours un but (règle des 60 s).
    rows = _rows([(60, "g"), (150, "g")], 0, 220, step=6)
    for r in rows:
        if r["second"] >= 176:
            r["home_score"] = 1
    home = [c for c in _scores(rows) if c.evidence["side"] == "home"]
    assert [c.event_type for c in home] == ["goal_candidate_home", "goal_candidate_home"]
