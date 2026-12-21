"""P1-811 : une période lue une seule fois, contredite avant ET après (Q1, Q1, Q3, Q2, Q2), est une erreur de lecture :
elle créait un passage « Q1 → Q3 (période Q2 absente) » puis « Q3 → Q2 » et des périodes qui se chevauchent."""
from services.autonomous_engine import infer_candidates, infer_periods


def _obs(periods, step=20.0, score=(1, 1)):
    return [{"second": i * step, "period": p, "clock_seconds": None, "home_score": score[0], "away_score": score[1],
             "numbers": list(score), "ocr_confidence": .7, "raw_text": f"Q{p}"} for i, p in enumerate(periods)]


def _changes(obs):
    return [(c.evidence["before_period"], c.evidence["after_period"], c.evidence["skipped_periods"])
            for c in infer_candidates(obs, []) if c.event_type == "period_change_candidate"]


def test_single_wrong_reading_does_not_invent_a_period():
    obs = _obs([1, 1, 3, 2, 2, 2])
    assert [(p["period"], p["start_second"], p["end_second"]) for p in infer_periods(obs, 120)] == [(1, 0, 20), (2, 60, 100)]
    assert _changes(obs) == [(1, 2, [])]
    assert obs[2]["period"] == 3  # lecture d'origine inchangée


def test_single_step_back_ignored():
    obs = _obs([2, 2, 1, 2, 2, 3, 3])
    assert [p["period"] for p in infer_periods(obs, 140)] == [2, 3]
    assert _changes(obs) == [(2, 3, [])]


def test_goal_across_the_wrong_reading_still_found():
    obs = _obs([1, 1, 3, 1, 1])
    for row in obs[3:]:
        row["home_score"], row["numbers"] = 2, [2, 1]
    goals = [c for c in infer_candidates(obs, []) if "score" in c.event_type or "goal" in c.event_type]
    assert len(goals) == 1 and goals[0].evidence["before"] == [1, 1] and goals[0].evidence["after"] == [2, 1]


def test_real_sequences_untouched():
    for seq in ([1, 1, 2, 3, 3], [1, 1, 3, 3, 2, 2], [3, 3, 4, 1, 1, 2, 2], [1, 3, 2], [3, 3, 1, 1]):
        obs = _obs(seq)
        assert {p["period"] for p in infer_periods(obs, 200)} == set(seq), seq
    assert _changes(_obs([1, 1, 3, 3, 2, 2])) == [(1, 3, [2]), (3, 2, [])]
