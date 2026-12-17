"""P3-589 : total des candidats à revoir non plafonné par la chronologie déjà tronquée."""
from services.unified_timeline import review_candidates, unified_timeline


def test_total_counts_candidates_beyond_truncated_timeline():
    candidates = [{"second": i, "event_type": "goal"} for i in range(2500)]
    timeline = unified_timeline(candidates=candidates, max_rows=2000)
    assert timeline["truncated"] and len(timeline["rows"]) == 2000
    review = review_candidates(timeline)
    assert review["total"] == 2500
    assert review["truncated"] and len(review["rows"]) == 300


def test_untimed_candidates_not_counted_and_small_list_not_truncated():
    candidates = [{"second": i, "event_type": "goal"} for i in range(5)] + [{"event_type": "goal"}]
    review = review_candidates(unified_timeline(candidates=candidates))
    assert review["total"] == 5 and not review["truncated"] and len(review["rows"]) == 5


def test_old_timeline_without_timed_counts_still_works():
    review = review_candidates({"rows": [{"source": "candidat à vérifier", "second": 3.0}]})
    assert review["total"] == 1 and not review["truncated"]
