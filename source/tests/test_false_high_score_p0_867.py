"""P0-867 / P1-868 : lectures fausses du score. Avant : trois lectures « 8 » au lieu de « 3 » et plus aucun but jusqu'à la fin."""
import random

import pytest

from services.autonomous_engine import infer_candidates, unfilmed_gaps

GOALS = [(300, "home"), (675, "away"), (900, "home"), (1200, "away"), (1500, "home"), (1950, "away"), (2250, "home"), (2700, "away")]


def _rows(goals, instants, wrong=()):
    rows = []
    for t in instants:
        h, a = (sum(g <= t and s == side for g, s in goals) for side in ("home", "away"))
        for start, end, change in wrong:
            if start <= t < end:
                h, a = change(h, a)
        rows.append({"second": float(t), "home_score": h, "away_score": a, "ocr_confidence": .9, "raw_text": f"ROUEN {h} - {a} NICE"})
    return rows


def _changes(rows):
    return [c for c in infer_candidates(rows, []) if c.event_type.startswith(("goal_candidate_", "score_change_window_"))]


def _exact(rows, goals=GOALS):
    found = _changes(rows)
    assert len(found) == len(goals), [(c.evidence["before"], c.evidence["after"]) for c in found]
    for (instant, side), c in zip(goals, found):
        assert c.event_type.endswith(side) and c.evidence["bracket_start_second"] <= instant <= c.evidence["bracket_end_second"]


@pytest.mark.parametrize("length", [1, 2, 3, 4, 6])
@pytest.mark.parametrize("at", [0, 930, 1700])
@pytest.mark.parametrize("change", [lambda h, a: (h + 1, a), lambda h, a: (8, a), lambda h, a: (h, a + 5), lambda h, a: (h + 2, a + 1)])
def test_a_false_high_score_never_hides_the_rest_of_the_match(length, at, change):
    _exact(_rows(GOALS, range(0, 3000, 15), [(at, at + 15 * length, change)]))


def test_dense_reread_around_the_false_score():
    """La relecture serrée (une image toutes les 4 s) relit la même erreur plusieurs fois."""
    instants = sorted(set(range(0, 3000, 25)) | set(range(1000, 1040, 4)))
    _exact(_rows(GOALS, instants, [(1004, 1036, lambda h, a: (h + 6, a))]))


def test_a_long_old_score_replay_never_erases_a_real_goal():
    rows = _rows(GOALS, range(0, 3000, 5))
    for row in rows:  # 40 s d'ancien score juste après deux lectures du but de 900 s
        if 910 <= row["second"] < 950:
            row["home_score"] -= 1
    _exact(rows)


def test_two_goals_then_the_old_score_shown_at_the_break_are_kept():
    goals = GOALS[:3]
    rows = _rows(goals, range(0, 1100, 15), [(1000, 1055, lambda h, a: (h - 1, a))])  # 4 lectures basses, 45 s
    assert len(_changes(rows)) == 3


def test_old_score_replay_without_clock_gives_one_goal_with_the_right_window():
    rows = [{"second": t, "home_score": h, "away_score": 2, "ocr_confidence": .9, "raw_text": "x"}
            for t, h in ((100, 3), (110, 3), (114, 4), (118, 3), (122, 3), (126, 4), (130, 4), (150, 4))]
    found = _changes(rows)
    assert [(c.event_type, c.evidence["bracket_start_second"], c.evidence["bracket_end_second"]) for c in found] == [
        ("goal_candidate_home", 110.0, 114.0)]  # avant : une fenêtre, plus un but « entre 122 et 126 s » pendant le ralenti


def test_live_clock_keeps_running_means_a_misread_not_a_replay():
    rows = [{"second": t, "home_score": h, "away_score": 2, "ocr_confidence": .9, "raw_text": "x", "period": 2, "clock_seconds": 300 - t}
            for t, h in ((100, 3), (110, 3), (114, 4), (118, 3), (122, 3), (126, 4), (130, 4), (150, 4))]
    assert any(c.event_type == "goal_candidate_home" and c.evidence["bracket_start_second"] == 122.0 for c in _changes(rows))


def test_match_that_starts_at_zero_after_the_end_of_another_one():
    rows = [{"second": float(t), "home_score": 10, "away_score": 8, "ocr_confidence": .9, "raw_text": "x"} for t in range(0, 60, 15)]
    rows += [dict(r, second=r["second"] + 60) for r in _rows(GOALS, range(0, 3000, 15))]
    _exact(rows, [(g + 60, s) for g, s in GOALS])


def test_random_misreadings_cost_almost_no_goal():
    rng, total, found, false = random.Random(7), 0, 0, 0
    for _ in range(60):
        goals = sorted((rng.uniform(20, 4780), rng.choice(["home", "away"])) for _ in range(rng.randint(8, 24)))
        instants = sorted([rng.uniform(0, 4800) for _ in range(200)] + [max(0, g + rng.uniform(-12, 12)) for g, _ in goals for _ in range(4)])
        wrong = []
        for _ in range(3):
            t, home, d = rng.uniform(0, 4800), rng.random() < .5, rng.choice([1, 2, 3, 5, 6, -1, -3])
            wrong.append((t, t + rng.uniform(5, 120), (lambda h, a, d=d: (max(0, h + d), a)) if home else (lambda h, a, d=d: (h, max(0, a + d)))))
        changes = _changes(_rows(goals, instants, wrong))

        def shows(c, g, s):
            return c.event_type.endswith(s) and c.evidence["bracket_start_second"] - .01 <= g <= c.evidence["bracket_end_second"] + .01
        total += len(goals)
        found += sum(any(shows(c, g, s) for c in changes) for g, s in goals)
        false += sum(c.event_type.startswith("goal_") and not any(shows(c, g, s) for g, s in goals) for c in changes)
    assert found / total > .96 and false / total < .02  # avant : 76 % des buts


def test_other_readers_of_the_stable_score_accept_the_filter():
    assert unfilmed_gaps(_rows(GOALS, range(0, 3000, 15), [(930, 1000, lambda h, a: (8, a))])) == []
    assert infer_candidates([], []) == []
