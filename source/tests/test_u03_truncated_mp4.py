"""Synthetic regression: reject an MP4 whose declared box exceeds EOF."""
import io
import struct
import pytest
from fastapi import HTTPException, UploadFile
import analysis_input_routes_v2 as inputs


def test_truncated_mp4_rejected_and_removed(monkeypatch, tmp_path):
    monkeypatch.setattr(inputs, "UPLOAD_DIR", tmp_path)
    ftyp = struct.pack(">I4s4sI4s", 20, b"ftyp", b"isom", 0, b"isom")
    truncated = ftyp + struct.pack(">I4s", 128, b"mdat") + b"partial"
    upload = UploadFile(file=io.BytesIO(truncated), filename="truncated.mp4")
    with pytest.raises(HTTPException) as exc:
        inputs._save_upload(upload, 1, 1)
    assert exc.value.status_code == 400
    assert not list(tmp_path.iterdir())
