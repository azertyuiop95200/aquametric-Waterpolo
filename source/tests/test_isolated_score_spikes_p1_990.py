"""P1-990 : lecture isolée plus haute du tableau (bruit de lecture) : jamais deux candidats pour le même but, jamais un but
adverse perdu juste après le pic, et la même règle quand le match est en plusieurs vidéos."""
import random

from services.autonomous_engine import infer_candidates
from services.youtube_parts import aggregate_captures
from tests.test_goals_across_video_parts_p1_865 import _capture, _goals, _rows


def _cands(rows):
    return [c for c in infer_candidates(rows, []) if c.event_type.startswith(("goal_candidate_", "score_change_window_"))]


def _spike(rows, second, home=None, away=None):
    for r in rows:
        if r["second"] == second:
            if home is not None:
                r["home_score"] = home
            if away is not None:
                r["away_score"] = away
            r["ocr_confidence"] = .6
    return rows


def test_spike_then_same_real_goal_is_one_candidate():
    rows = _spike(_rows([(30, "d"), (300, "d"), (500, "g")], 0, 700, step=5), 452, home=1)
    cands = _cands(rows)
    home = [c for c in cands if c.evidence["side"] == "home"]
    assert len(home) == 1  # avant : fenêtre 0-2 → 1-2 à 452 s ET but 0-2 → 1-2 à 502 s
    goal = home[0]
    assert goal.evidence["bracket_start_second"] < 500 <= goal.evidence["bracket_end_second"]
    assert goal.evidence["earlier_disproved_reading"]["second"] == 452.0
    assert "lecture isolée" in goal.summary


def test_spike_just_before_other_team_goal_does_not_hide_it():
    # 0-0, « 1-0 » lu une fois, puis 0-1 : avant, comparé au pic, le but adverse disparaissait sans trace.
    rows = _spike(_rows([(90, "d"), (200, "g")], 0, 400, step=5), 87, home=1)
    sides = [c.evidence["side"] for c in _cands(rows) if c.evidence.get("score_state_confirmed")]
    assert sides == ["away", "home"]


def test_spike_never_followed_by_a_real_goal_stays_a_window_to_check():
    rows = _spike(_rows([(100, "d")], 0, 160, step=5), 147, home=1)
    cands = _cands(rows)
    assert [c.event_type for c in cands] == ["goal_candidate_away", "score_change_window_home"]


def test_spike_at_the_end_of_a_video_is_disproved_by_the_next_one():
    goals = [(100, "g"), (700, "g"), (900, "d")]
    rows = _rows(goals, 0, 600)
    _spike(rows, 578.0, home=2)
    captures = [_capture(1, 0.0, rows), _capture(2, 600.0, _rows(goals, 600, 1200))]
    assert sum(1 for c in _goals(captures[0]["automatic"]) if c["evidence"]["side"] == "home") == 2  # pic non démenti
    auto = aggregate_captures(captures, 2)["automatic"]
    home = [c for c in _goals(auto) if c["evidence"]["side"] == "home"]
    assert len(home) == 2
    assert home[1]["evidence"]["earlier_disproved_reading"]["second"] == 578.0 and home[1]["partie"] == 2


def test_random_noisy_matches_one_candidate_per_goal_whole_or_split():
    extra = lost = 0
    for seed in range(60):
        rnd = random.Random(seed)
        length = rnd.choice([1600, 2400])
        goals, t = [], rnd.randint(30, 120)
        while t < length - 20:
            goals.append((t, rnd.choice("gd")))
            t += rnd.randint(70, 300)
        rows = _rows(goals, 0, length, step=6)
        for r in rows:
            if rnd.random() < .03:
                r["home_score"] += rnd.choice([1, -1])
                r["ocr_confidence"] = .6
        cuts = [0] + sorted(rnd.sample(range(200, length - 200), 2)) + [length]
        caps = [_capture(i + 1, float(cuts[i]), [dict(r, second=r["second"] - cuts[i]) for r in rows
                                                 if cuts[i] <= r["second"] < cuts[i + 1]]) for i in range(3)]
        for found in (len(_cands(rows)), len(_goals(aggregate_captures(caps, 3)["automatic"]))):
            extra += max(0, found - len(goals))
            lost += max(0, len(goals) - found)
    assert lost == 0
    # Avant : 73 candidats en trop sur 120 analyses ; après : 22 (pics jamais suivis du même but, ou démentis par une seule
    # lecture : restent des fenêtres à vérifier, ce qui est voulu).
    assert extra <= 25


def test_two_isolated_spikes_are_not_a_replay_p1_991():
    # « 11-7, 12-7, 11-7 ×6, 12-7, 11-7… » : 36 s de jeu pris pour un ralenti, but de fin de match compté sans avoir été marqué.
    rows = _rows([(60, "g")], 0, 230, step=6)  # fin de la vidéo : démenti trop court pour ``_drop_scattered_highs``
    _spike(rows, 152.0, home=2)
    _spike(rows, 194.0, home=2)
    assert not [c for c in _cands(rows) if c.event_type.startswith("goal_candidate_home") and c.second > 100]


def test_real_replay_of_the_old_score_still_recognised_p1_991():
    # Vrai ralenti : l'ancien score rediffusé puis le nouveau score qui TIENT : un seul but, pas de second candidat.
    rows = _rows([(60, "g"), (150, "g")], 0, 300, step=6)
    for r in rows:
        if 158 <= r["second"] <= 176:
            r["home_score"] = 1
    home = [c for c in _cands(rows) if c.evidence["side"] == "home"]
    assert len(home) == 2 and home[1].event_type == "goal_candidate_home"


def test_single_contrary_reading_window_points_to_the_goal_p2_992():
    # « 0-2, 1-2, 0-2, 1-2… », chrono lu qui descend (pas un ralenti, P1-868) : une seule lecture contraire ne départage
    # pas (la fenêtre reste, règle « truth gate v7 ») ; avant, rien ne disait que c'était le même 0-2 → 1-2 que le but.
    rows = _rows([(30, "d"), (60, "d"), (233, "g")], 0, 400, step=5)
    for r in rows:
        r["clock_seconds"] = 480 - r["second"]
    _spike(rows, 227.0, home=1)
    window, goal = [c for c in _cands(rows) if c.evidence["side"] == "home"]
    assert (window.event_type, goal.event_type) == ("score_change_window_home", "goal_candidate_home")
    assert window.evidence["same_score_change_as_second"] == goal.second == 237.0
    assert "ne pas compter deux fois" in window.summary
