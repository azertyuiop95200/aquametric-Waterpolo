"""P1-833 : Tracking 3D en 1080p sous l'hébergement gratuit (512 Mo) : 1 651 -> ~300 Mo mesurés, mêmes résultats."""
import os
import queue
import shutil
import subprocess
import sys

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import pytest

pytest.importorskip("cv2")

from services import media
from tests import synthetic_autocalib_video as av
from tests import synthetic_pool_video as pv


@pytest.fixture(scope="module")
def pool(tmp_path_factory):
    from tracking3d.autocalib import auto_calibrate_long
    path = tmp_path_factory.mktemp("p1833") / "pool.mp4"
    av.render(path, duration_s=8, fps=5, players=pv.trajectories(8, 5))
    return path, auto_calibrate_long(path, 0, 8)


def _run(pool, out, monkeypatch, small):
    from tracking3d import pipeline
    from tracking3d.config import Config
    monkeypatch.setenv("AQUAMETRIC_SMALL_SERVER", small)
    monkeypatch.setattr(pipeline.os, "cpu_count", lambda: 8)  # cœurs de la machine hôte, visibles du conteneur
    sizes, workers, alive = [], [], []
    real_queue, real_pool, warm = queue.Queue, pipeline.ThreadPoolExecutor, pipeline.Detector.warmup
    monkeypatch.setattr(pipeline.queue, "Queue", lambda maxsize: sizes.append(maxsize) or real_queue(maxsize=maxsize))
    monkeypatch.setattr(pipeline, "ThreadPoolExecutor",
                        lambda max_workers, **kw: workers.append(max_workers) or real_pool(max_workers=max_workers, **kw))
    monkeypatch.setattr(pipeline.Detector, "warmup",
                        lambda self, frames, cams=None: alive.append(isinstance(frames, list)) or warm(self, frames, cams))
    pipeline.run(pool[0], pool[1], out, Config(), overlay=False, ocr=False, log=lambda *a: None)
    return sizes, workers, alive


def test_one_frame_queue_and_worker_same_results(pool, tmp_path, monkeypatch):
    with monkeypatch.context() as m:
        big = _run(pool, tmp_path / "big", m, "0")
    with monkeypatch.context() as m:
        small = _run(pool, tmp_path / "small", m, "1")
    assert big[:2] == ([21], [7]) and small[:2] == ([2], [1])
    assert big[2] == small[2] == [False]  # échantillon lu au fil de l'eau, jamais 40 images gardées ensemble
    names = sorted(p.name for p in (tmp_path / "big").glob("*.csv"))
    assert "trajectoires.csv" in names
    for name in names:
        assert (tmp_path / "big" / name).read_bytes() == (tmp_path / "small" / name).read_bytes(), name


def test_warmup_counts_a_generator_like_a_list(pool):
    import cv2
    from tracking3d.config import Config
    from tracking3d.detect import Detector
    cap = cv2.VideoCapture(str(pool[0]))
    frames = [cap.read()[1] for _ in range(6)]
    cap.release()
    for f in frames:
        cv2.circle(f, (640, 420), 9, (0, 230, 255), -1)  # plot jaune fixe : jamais le ballon
    found = [Detector(pool[1].camera_at(0), Config()).warmup(src) for src in (frames, iter(frames))]
    assert found[0] == found[1] > 0


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="ffmpeg absent")
def test_annotated_video_reduced_only_on_a_small_server(monkeypatch, tmp_path):
    from tracking3d_routes import _transcode_for_web
    for small, width in (("0", "1920"), ("1", "1280")):
        monkeypatch.setenv("AQUAMETRIC_SMALL_SERVER", small)
        src, dst = tmp_path / f"{small}.avi", tmp_path / f"{small}.mp4"
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=1920x1080:r=5:d=1", "-c:v",
                        "mpeg4", str(src)], check=True)
        _transcode_for_web(src, dst)
        got = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width", "-of",
                              "csv=p=0", str(dst)], capture_output=True, text=True).stdout.strip().strip(",")
        assert got == width and not src.exists()


def test_allocator_tuned_only_on_a_small_server(monkeypatch):
    monkeypatch.setenv("AQUAMETRIC_SMALL_SERVER", "0")
    assert media.tune_allocator() is False
    if sys.platform == "linux":  # processus à part : réglage global
        code = "from services.media import tune_allocator as t; assert t() is True"
        subprocess.run([sys.executable, "-c", code], check=True, env={**os.environ, "AQUAMETRIC_SMALL_SERVER": "1"})
