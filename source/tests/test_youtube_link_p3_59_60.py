"""P3-59 / P3-60 : réponse Gemini mal formée classée « réponse non conforme » ; variantes d'adresse YouTube."""
import pytest

from tracking3d.youtube import YouTubeLinkError, normalize_youtube_url, relativize_seconds


def test_watch_with_trailing_slash_and_fqdn_host_accepted():
    want = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    assert normalize_youtube_url("https://www.youtube.com/watch/?v=dQw4w9WgXcQ") == want
    assert normalize_youtube_url("https://youtube.com./watch?v=dQw4w9WgXcQ&t=30") == want
    with pytest.raises(YouTubeLinkError):
        normalize_youtube_url("https://www.youtube.com/watchlater?v=dQw4w9WgXcQ")
    with pytest.raises(YouTubeLinkError):
        normalize_youtube_url("https://youtube.com.evil.example/watch?v=dQw4w9WgXcQ")


def test_non_object_actions_do_not_crash_relativization():
    assert relativize_seconds({"actions": "x"}, 0, 62) == {"actions": "x"}
    out = relativize_seconds({"actions": ["x", {"second": 70}]}, 30, 92)
    assert out["actions"][0] == "x" and out["actions"][1]["second"] == 40.0
    # un booléen n'est pas un instant
    assert relativize_seconds({"actions": [{"second": True}]}, 0, 62)["actions"][0]["second"] is True


def test_schema_rejects_non_object_action():
    pytest.importorskip("pydantic")
    from services.video_action_schema import SegmentObservation
    with pytest.raises(ValueError):
        SegmentObservation.model_validate({"scene": "water_polo", "actions": ["x"], "observability": [],
                                           "summary": ""})
