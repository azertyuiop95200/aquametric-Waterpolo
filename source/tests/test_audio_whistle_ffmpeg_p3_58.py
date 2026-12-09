"""P3-58 : la détection de sifflets trouve aussi le ffmpeg d'imageio quand il n'est pas dans le PATH."""
import sys
import types

from services import audio_whistle


def test_imageio_ffmpeg_is_used_when_not_on_path(monkeypatch):
    monkeypatch.setattr(audio_whistle.shutil, "which", lambda name: None)
    monkeypatch.setitem(sys.modules, "imageio_ffmpeg", types.SimpleNamespace(get_ffmpeg_exe=lambda: "/opt/ff/ffmpeg"))
    seen = {}

    def fake_run(cmd, **kw):
        seen["cmd"] = cmd
        return types.SimpleNamespace(stdout=b"\x00\x00" * 10)

    monkeypatch.setattr(audio_whistle.subprocess, "run", fake_run)
    assert audio_whistle.ffmpeg_available()
    out = audio_whistle._pcm_from_video(audio_whistle.Path("m.mp4"))
    assert seen["cmd"][0] == "/opt/ff/ffmpeg" and out.size == 10


def test_no_ffmpeg_at_all(monkeypatch):
    monkeypatch.setattr(audio_whistle.shutil, "which", lambda name: None)
    monkeypatch.setitem(sys.modules, "imageio_ffmpeg", None)  # import échoue
    assert not audio_whistle.ffmpeg_available()
    assert audio_whistle._pcm_from_video(audio_whistle.Path("m.mp4")).size == 0
