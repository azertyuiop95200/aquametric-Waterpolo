"""P0-871 : le chrono s'arrête au but, puis un ralenti sans mention montre l'ancien tableau : la fenêtre proposée doit
contenir le but, pas suivre le ralenti. P1-872 / P1-873 : chrono ou score mal lu près d'un but."""
import random

import pytest

from services import rapid_match_analysis as rapid
from services.autonomous_engine import infer_candidates
from services.scoreboard_refine import hidden_replay_checks, refine_observations, with_replays_marked


class _Match:
    """Période(s) filmée(s) en continu : chrono arrêté après chaque but, puis ralenti (ancien score, ancien chrono)."""

    def __init__(self, seed, *, replay=True, label=False, clock=True, goals=16):
        r = random.Random(seed)
        self.clock, self.label = clock, label
        self.timeline, self.goals, self.replayed = [], [], {}
        score, left = [0, 0], 0.0
        for period in (1, 2, 3):
            marks = sorted((r.uniform(5, 465) for _ in range(goals // 3)), reverse=True)
            left = 480
            while left > 0:
                if marks and left <= marks[0]:
                    marks.pop(0)
                    side = r.randrange(2)
                    score[side] += 1
                    self.goals.append((len(self.timeline), "home" if side == 0 else "away"))
                    self.timeline += [(tuple(score), left, period)] * r.randint(15, 35)
                left -= 1
                self.timeline.append((tuple(score), left, period))
        if replay:
            for g, _side in self.goals:
                start, length = g + r.randint(5, 12), r.randint(8, 18)
                for k in range(length):
                    self.replayed[start + k] = max(0, int(g - 6 + .6 * k))
        self.calls = 0

    def read(self, t):
        self.calls += 1
        i = min(len(self.timeline) - 1, max(0, int(t)))
        shown = self.replayed.get(i, i)
        (h, a), clock, period = self.timeline[shown]
        return {"second": round(float(t), 2), "home_score": h, "away_score": a, "period": period, "ocr_confidence": .9,
                "clock_seconds": clock if self.clock else None,
                "raw_text": "REPLAY" if self.label and shown != i else "tableau"}

    def analyse(self, step=30, replay_budget=None):
        rows = [self.read(t) for t in range(1, len(self.timeline), step)]
        extra = rapid._replay_check_budget(rows) if replay_budget is None else replay_budget
        return refine_observations(rows, self.read, budget=rapid._refine_budget(rows), replay_budget=extra)

    def right(self, rows):
        """(buts dont la fenêtre contient l'instant vrai, fenêtres qui n'en contiennent aucun)."""
        left, wrong = list(self.goals), 0
        for c in infer_candidates(rows, []):
            if not c.event_type.startswith(("goal_candidate_", "score_change_window_")):
                continue
            t0, t1 = c.evidence["bracket_start_second"], c.evidence["bracket_end_second"]
            hit = [g for g in left if g[1] == c.evidence["side"] and t0 - 1 <= g[0] <= t1 + 1][:c.evidence["delta"]]
            wrong += len(hit) < c.evidence["delta"]
            left = [g for g in left if g not in hit]
        return len(self.goals) - len(left), wrong


@pytest.mark.parametrize("clock", [True, False])
def test_windows_contain_the_goals_when_the_clock_stops(clock):
    found = wrong = total = before = 0
    for seed in range(8):
        match = _Match(seed, clock=clock)
        ok, bad = match.right(match.analyse())
        found, wrong, total = found + ok, wrong + bad, total + len(match.goals)
        before += match.right(match.analyse(replay_budget=0))[0]
    assert found >= .97 * total and wrong <= .03 * total, (found, wrong, total)
    assert before < .8 * total  # le défaut corrigé


def test_labelled_replay_no_longer_abandons_the_part_before_it():
    for seed in range(6):
        match = _Match(seed, label=True)
        found, wrong = match.right(match.analyse())
        assert found == len(match.goals) and wrong == 0


def test_running_clock_needs_at_most_one_reading_per_goal():
    match = _Match(3, replay=False)
    match.analyse(replay_budget=0)
    base, match.calls = match.calls, 0
    rows = match.analyse()
    assert match.calls - base <= 2 * len(match.goals)
    assert match.right(rows) == (len(match.goals), 0)


def test_budget_is_bounded_and_respects_the_forced_number(monkeypatch):
    rows = [_Match(1).read(t) for t in range(1, 1500, 30)]
    assert 0 < rapid._replay_check_budget(rows) <= 150
    monkeypatch.setenv("AQUAMETRIC_OCR_REFINE_BUDGET", "4")
    assert rapid._replay_check_budget(rows) <= 4
    calls = []
    refine_observations(rows, lambda t: calls.append(t), budget=0, replay_budget=50)
    assert calls == []


def test_clock_proof_stops_the_search():
    def row(second, home, clock):
        return {"second": second, "home_score": home, "away_score": 0, "period": 1, "clock_seconds": clock, "raw_text": ""}
    live = [row(100, 0, 380), row(120, 0, 360), row(123, 1, 358)]
    assert hidden_replay_checks(with_replays_marked(live)) == []
    stopped = [row(100, 0, 370), row(120, 0, 360), row(123, 1, 358)]
    ((at, probes),) = hidden_replay_checks(with_replays_marked(stopped))
    assert at == 120 and probes and all(90 <= p < 120 for p in probes)


def _goals(rows):
    return [(c.event_type, c.evidence["bracket_start_second"], c.evidence["bracket_end_second"])
            for c in infer_candidates(rows, []) if c.event_type.startswith(("goal_candidate_", "score_change_window_"))]


def _row(second, home, clock, away=2):
    return {"second": second, "home_score": home, "away_score": away, "period": 2, "clock_seconds": clock,
            "ocr_confidence": .9, "raw_text": ""}


def test_one_clock_read_as_zero_does_not_turn_live_play_into_a_replay():
    rows = [_row(0, 3, 300), _row(10, 3, 290), _row(20, 3, 0), _row(30, 3, 270), _row(40, 3, 260), _row(50, 4, 250),
            _row(60, 4, 240), _row(70, 4, 230)]
    assert _goals(rows) == [("goal_candidate_home", 40, 50)]


def test_end_of_replay_meeting_the_stopped_clock_is_not_live_play():
    """Dernier direct 4:18, but à 4:17 ; ralenti 4:23, 4:21, puis 4:18 (= chrono du dernier direct)."""
    rows = [_row(0, 3, 268), _row(10, 3, 258), _row(17, 3, 263), _row(21, 3, 261), _row(26, 3, 258), _row(28, 4, 257),
            _row(40, 4, 250), _row(50, 4, 240)]
    assert _goals(rows) == [("goal_candidate_home", 10, 28)]


def test_scattered_wrong_score_does_not_hide_the_following_goals():
    homes = [5, 5, 6, 5, 5, 6, 6] + [5] * 12 + [6] * 6
    aways = [7] * 10 + [8] * 9 + [8] * 6
    rows = [_row(10 * i, h, 480 - 10 * i, a) for i, (h, a) in enumerate(zip(homes, aways))]
    assert [(t, s) for t, s, _e in _goals(rows) if t.startswith("goal")] == [("goal_candidate_away", 90), ("goal_candidate_home", 180)]


def test_a_real_goal_is_never_dropped_for_a_few_low_misreadings():
    rows = [_row(10 * i, 5 if i < 6 or i in (9, 13) else 6, 480 - 10 * i) for i in range(25)]
    assert [(t, s) for t, s, _e in _goals(rows)] == [("goal_candidate_home", 50)]
