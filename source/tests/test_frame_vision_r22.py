import json
import subprocess
from unittest.mock import patch

import httpx

from services.media import ffmpeg_executable


def _clip(tmp_path, seconds=12):
    path = tmp_path / "clip.mp4"
    subprocess.run([ffmpeg_executable(), "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    f"testsrc2=size=640x360:rate=8:duration={seconds}", "-pix_fmt", "yuv420p", str(path)],
                   check=True, timeout=60)
    return path


ANSWER = {"scene": "water_polo", "state": "in_play", "scoreboard": [{"second": 2, "team_score": 1, "opponent_score": 0}],
          "actions": [{"second": 4, "event_type": "goal", "side": "for", "confidence": 0.8,
                       "evidence": "ballon au fond du but sur deux vues", "team_evidence": "bonnet blanc"}],
          "observability": [], "summary": "but"}


def test_mosaics_layout_and_seconds(tmp_path):
    from services.frame_vision_provider import build_mosaics
    out = tmp_path / "m"; out.mkdir()
    mosaics = build_mosaics(_clip(tmp_path), out, step=2)
    assert len(mosaics) == 1 and mosaics[0][1][:3] == [0.0, 2.0, 4.0]


def test_frames_engine_falls_back_to_next_provider_on_quota(tmp_path, monkeypatch):
    import services.frame_vision_provider as fv
    monkeypatch.setenv("AQUAMETRIC_VISION_PROVIDERS", "nvidia,groq")
    monkeypatch.setenv("NVIDIA_API_KEY", "fake-n")
    monkeypatch.setenv("GROQ_API_KEY", "fake-g")
    fv._EXHAUSTED.clear()
    hosts = []

    def transport(request):
        hosts.append(request.url.host)
        body = json.loads(request.content)
        assert body["messages"][0]["content"][1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
        if request.url.host == "integrate.api.nvidia.com":
            return httpx.Response(429, json={"error": "rate limit per minute"})
        return httpx.Response(200, json={"choices": [{"message": {"content": "```json\n" + json.dumps(ANSWER) + "\n```"}}]})

    original = httpx.Client
    with patch("httpx.Client", side_effect=lambda **kw: original(transport=httpx.MockTransport(transport), **kw)):
        result = fv.analyze_frames(_clip(tmp_path), team="A", opponent="B", timeout=60)
    assert hosts == ["integrate.api.nvidia.com", "api.groq.com"]
    assert result["actions"][0]["event_type"] == "goal" and result["scoreboard"][0]["team_score"] == 1
    assert result["summary"].startswith("[groq · images]")


def test_segment_analysis_uses_frames_without_gemini(tmp_path, monkeypatch):
    import services.frame_vision_provider as fv
    import services.video_action_provider as vp
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("AQUAMETRIC_VIDEO_ACTIONS", "1")
    monkeypatch.setenv("AQUAMETRIC_VISION_PROVIDERS", "mistral")
    monkeypatch.setenv("MISTRAL_API_KEY", "fake-m")
    fv._EXHAUSTED.clear()
    assert vp.provider_configuration()["configured"]
    monkeypatch.setattr(fv, "_post", lambda provider, prompt, images, timeout: httpx.Response(
        200, json={"choices": [{"message": {"content": json.dumps(ANSWER)}}]}))
    result = vp.analyze_video_segment(_clip(tmp_path), team="A", opponent="B", timeout=60)
    assert result["actions"][0]["event_type"] == "goal"


def test_alias_key_name_is_accepted(monkeypatch):
    import services.frame_vision_provider as fv
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    monkeypatch.setenv("NVIDIA_KEY", "fake")
    monkeypatch.setenv("AQUAMETRIC_VISION_PROVIDERS", "nvidia")
    assert [p["name"] for p in fv.configured_providers()] == ["nvidia"]
