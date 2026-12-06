"""P2-123 : conversion des parties .avi / .mkv : partie et pourcentage dans le message du job."""
import shutil
import subprocess
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="ffmpeg requis")


class _DB:
    def __init__(self, fail=False):
        self.commits, self.rollbacks, self.fail = 0, 0, fail

    def commit(self):
        self.commits += 1
        if self.fail:
            raise RuntimeError("base indisponible")

    def rollback(self):
        self.rollbacks += 1


def _clip(path, codec):
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    "testsrc=size=320x180:rate=15:duration=2", "-c:v", codec, "-pix_fmt", "yuv420p", str(path)],
                   check=True)
    return path


def test_parts_conversion_reports_part_and_percent(tmp_path, monkeypatch):
    import services.video_convert as vc
    from video_action_routes import _convert_parts
    monkeypatch.setattr(vc, "PROGRESS_INTERVAL_S", 0.0)
    messages = []

    class Job(SimpleNamespace):
        def __setattr__(self, key, value):
            if key == "message":
                messages.append(value)
            super().__setattr__(key, value)
    mp4 = _clip(tmp_path / "q1.mp4", "libx264")
    avi = _clip(tmp_path / "q2.avi", "mpeg4")
    db = _DB()
    out = _convert_parts([mp4, avi], db, Job(message=""))
    assert out[0] == mp4 and out[1].suffix == ".mp4" and out[1].exists() and not avi.exists()
    assert messages[0] == "Conversion de la partie 2/2 (.avi) en .mp4 : 0 %."
    assert all(m.startswith("Conversion de la partie 2/2") for m in messages) and db.commits == len(messages)


def test_parts_conversion_survives_database_errors(tmp_path):
    from video_action_routes import _convert_parts
    avi = _clip(tmp_path / "q1.avi", "mpeg4")
    db = _DB(fail=True)
    out = _convert_parts([avi], db, SimpleNamespace(message=""))
    assert out[0].suffix == ".mp4" and db.rollbacks >= 1


def test_parts_conversion_without_job_is_unchanged(tmp_path):
    from video_action_routes import _convert_parts
    avi = _clip(tmp_path / "q1.avi", "mpeg4")
    assert _convert_parts([avi])[0].suffix == ".mp4"
