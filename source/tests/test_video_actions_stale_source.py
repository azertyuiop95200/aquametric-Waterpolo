"""P1-62 : actions vidéo détectées sur une version antérieure de la vidéo importée signalées, jamais présentées comme à jour."""
import os
from types import SimpleNamespace

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from services.video_action_report import stale_source_message


def test_actions_from_previous_video_version_are_flagged():
    match = SimpleNamespace(video_source="upload", video_path="u1_t1_m3_parts_ab12.mp4")
    old = SimpleNamespace(source_kind="upload", source_path="/data/uploads/u1_t1_m3_q12.mp4")
    assert "version antérieure" in stale_source_message(match, old)
    same = SimpleNamespace(source_kind="upload", source_path="/data/uploads/u1_t1_m3_parts_ab12.mp4")
    assert stale_source_message(match, same) == ""
    capture = SimpleNamespace(source_kind="browser_capture", source_path="/x/capture.webm")
    assert stale_source_message(match, capture) == ""
    youtube = SimpleNamespace(video_source="youtube", video_path="")
    assert stale_source_message(youtube, old) == ""
