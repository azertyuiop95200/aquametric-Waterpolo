"""Structural boundary regression; not a video decode or Q1 validation."""
import struct
from analysis_input_routes_v2 import _mp4_boxes_complete


def test_extended_uuid_box_boundary_and_retry(tmp_path):
    path = tmp_path / "segment.mp4"
    valid = struct.pack(">I4sQ", 1, b"uuid", 33) + bytes(16) + b"x"
    for payload, expected in ((valid, True), (valid[:-1], False),
                              (valid[:12], False), (valid[:32], False)):
        path.write_bytes(payload)
        assert _mp4_boxes_complete(path) is expected
    path.write_bytes(valid)
    assert _mp4_boxes_complete(path)
