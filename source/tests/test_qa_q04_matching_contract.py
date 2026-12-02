"""Q04 synthetic contract, not a sporting accuracy benchmark.
Thresholds frozen in QA_Q04_PROTOCOL.md: head F1 >= .85, agreement >= .90.
Fixture head diameter 10 px => tolerance 5 px; real frames require measured diameters.
"""
import pytest
from services.detection_evaluation import evaluate_points

def counts(ref, pred, completeness="complete"):
    result = evaluate_points(ref, pred, 5, completeness=completeness)
    tp = result["matched"]
    fp = result["unmatched_predictions"] if completeness == "complete" else None
    fn = result["missed"]
    f1 = None if fp is None or tp is None or not (2*tp+fp+fn) else 2*tp/(2*tp+fp+fn)
    return tp, fp, fn, result["precision"], result["recall"], f1

def test_duplicate_prediction_is_false_positive():
    assert counts({"a":(0,0),"b":(20,0)}, [(0,0),(1,0),(20,0)]) == (2,1,0,2/3,1,.8)

def test_augmenting_path_avoids_greedy_miss():
    assert counts({"a":(0,0),"b":(4,0)}, [(1,0),(-4,0)]) == (2,0,0,1,1,1)

@pytest.mark.parametrize("ref,pred,expected", [
    ({}, [], (0,0,0,None,None,None)),
    ({"a":(0,0)}, [], (0,0,1,None,0,0)),
    ({}, [(0,0)], (0,1,0,0,None,0)),
])
def test_empty_cases(ref,pred,expected):
    assert counts(ref,pred) == expected

def test_partial_reference_does_not_certify_false_positives():
    assert counts({"a":(0,0)}, [(0,0),(20,0)], "partial") == (1,None,0,None,1,None)

def test_independent_annotators_disagree():
    a={"a":(0,0),"b":(20,0)}
    b={"x":(1,0),"y":(40,0)}
    ab=counts(a,list(b.values()))
    ba=counts(b,list(a.values()))
    assert ab == ba == (1,1,1,.5,.5,.5)
    assert ab[-1] < .90


def test_unknown_reference_is_not_an_empty_complete_frame():
    assert counts({}, [(0,0)], "unknown") == (None,None,None,None,None,None)


def test_matching_cardinality_does_not_certify_localization_error():
    # Both assignments have two matches; prefer minimum total error.
    result = evaluate_points({"a":(0,0),"b":(1,0)}, [(0,0),(3,0)], 5, completeness="complete")
    assert result["matched"] == 2
    error = sum(m["error_px"] for m in result["matches"].values())
    assert error == 2


def test_minimum_cost_matches_exhaustive_small_fixture():
    # Independent exhaustive oracle: cardinality first, Euclidean cost second.
    from itertools import product
    from math import hypot
    from random import Random
    rng = Random(404)
    for _ in range(80):
        ref = {str(i): (rng.randrange(10), rng.randrange(10)) for i in range(3)}
        pred = [(rng.randrange(10), rng.randrange(10)) for _ in range(4)]
        candidates = []
        for assignment in product(range(-1, len(pred)), repeat=len(ref)):
            used = [j for j in assignment if j >= 0]
            if len(used) != len(set(used)):
                continue
            errors = [hypot(ref[k][0]-pred[j][0], ref[k][1]-pred[j][1])
                      for k,j in zip(ref, assignment) if j >= 0]
            if all(e <= 5 for e in errors):
                candidates.append((-len(used), sum(errors)))
        expected = min(candidates)
        result = evaluate_points(ref, pred, 5, completeness="complete")
        assert -result["matched"] == expected[0]
        assert sum(m["error_px"] for m in result["matches"].values()) == pytest.approx(expected[1], abs=.0002)


@pytest.mark.parametrize("distance,expected", [(5,1),(5.0001,0)])
def test_frozen_tolerance_boundary(distance, expected):
    result = evaluate_points({"a":(0,0)}, [(distance,0)], 5, completeness="complete")
    assert result["matched"] == expected
    assert result["missed"] == 1-expected
    assert result["unmatched_predictions"] == 1-expected

@pytest.mark.parametrize("bad", [0,-1,float("nan"),float("inf"),True])
def test_invalid_tolerance_cannot_certify_detection(bad):
    with pytest.raises(ValueError):
        evaluate_points({"a":(0,0)}, [(0,0)], bad, completeness="complete")


def test_annotator_order_does_not_change_aggregate_metrics():
    # Ambiguous neighborhood: both annotators have a different insertion order.
    a = {"a": (0, 0), "b": (4, 0), "c": (20, 0)}
    b = [(1, 0), (-4, 0), (40, 0)]
    assert counts(a, b) == counts(dict(reversed(list(a.items()))), list(reversed(b)))
    assert counts(a, b) == (2, 1, 1, 2/3, 2/3, 2/3)


@pytest.mark.parametrize("ref,pred,tolerance", [
    ({"a": (10**400, 0)}, [], 5),
    ({}, [(10**400, 0)], 5),
    ({}, [], 10**400),
])
def test_unrepresentable_integer_rejected_as_invalid_input(ref, pred, tolerance):
    with pytest.raises(ValueError):
        evaluate_points(ref, pred, tolerance, completeness="complete")


def test_coverage_type_contract():
    import pytest
    from services.detection_evaluation import evaluate_points
    for invalid in ([], {}, None, True, 1, 'invalid'):
        with pytest.raises(ValueError, match='Couverture invalide'):
            evaluate_points({}, [], 5, completeness=invalid)
    assert evaluate_points({}, [], 5, completeness='complete')['evaluated'] is True


def test_sub_epsilon_nearest_prediction():
    result = evaluate_points({'a': (0, 0)}, [(1.0, 0), (1.0 - 5e-11, 0)], 5, completeness='complete')
    assert result['matches']['a']['prediction_index'] == 1


@pytest.mark.parametrize("side", ["start", "end"])
def test_duplicate_track_id_in_either_frame_rejected(side):
    from services.detection_evaluation import endpoint_continuity
    ref = {"a": (0, 0), "b": (20, 0)}
    valid = [{"track_id": 1, "point": (0, 0)}, {"track_id": 2, "point": (20, 0)}]
    duplicate = [{"track_id": 1, "point": (0, 0)}, {"track_id": 1, "point": (20, 0)}]
    with pytest.raises(ValueError, match="Identifiants de piste invalides"):
        endpoint_continuity(ref, ref, duplicate if side == "start" else valid,
                            duplicate if side == "end" else valid, 5)
    assert endpoint_continuity(ref, ref, valid, valid, 5)["same_track_id"] == 2
