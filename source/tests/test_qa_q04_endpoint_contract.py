"""Synthetic negative contract: malformed endpoint records must not certify identity."""
import pytest
from services.detection_evaluation import endpoint_continuity

@pytest.mark.parametrize("record", [{}, {"track_id": 1}, {"point": (0, 0)}])
def test_incomplete_endpoint_record_rejected(record):
    # Existing API rejects malformed records, currently via KeyError.
    with pytest.raises((KeyError, ValueError)):
        endpoint_continuity({"a": (0, 0)}, {"a": (0, 0)}, [record], [], 5)

def test_missing_endpoint_not_identity_confirmation():
    result = endpoint_continuity({"a": (0, 0)}, {"a": (0, 0)},
                                 [{"track_id": 1, "point": (0, 0)}], [], 5)
    assert result["missing_endpoint"] == 1
    assert result["same_track_id"] == 0
    assert result["endpoint_retention"] is None
