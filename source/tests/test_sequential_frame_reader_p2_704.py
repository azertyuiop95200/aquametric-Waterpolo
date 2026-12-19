"""P2-704 (passage 388) : le suivi lit les images à des instants croissants sans repositionner le décodeur à chaque
image (``cap.set`` = 75 % du temps du suivi, 0,49 s par image sur une vidéo de 150 s). ``FrameReader`` doit renvoyer
EXACTEMENT la même image que l'ancien ``read_at`` (repositionnement à chaque appel), pour tous les pas d'analyse,
un départ non nul, un retour en arrière (image clé de calibration après le début) et un grand saut."""
import shutil
import subprocess

import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")

from analytics.pipeline import FrameReader, read_at


def _numbered_video(path, n=160, fps=25.0, fourcc="mp4v"):
    vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*fourcc), fps, (160, 96))
    rng = np.random.default_rng(3)
    for k in range(n):
        img = rng.integers(0, 255, (96, 160, 3), dtype=np.uint8)
        cv2.putText(img, str(k), (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 1.5, (255, 255, 255), 3)
        vw.write(img)
    vw.release()
    return path


def _times(start, step, end):
    out, t = [], start
    while t < end:
        out.append(t)
        t += step                    # même accumulation que ``pipeline.run`` (0,2 s : erreurs d'arrondi)
    return out


def _compare(path, sequence):
    ref, seq = cv2.VideoCapture(str(path)), cv2.VideoCapture(str(path))
    reader = FrameReader(seq)
    try:
        for t in sequence:
            a, b = read_at(ref, t), reader.read_at(t)
            assert (a is None) == (b is None), t
            if a is not None:
                assert np.array_equal(a, b), t
    finally:
        ref.release()
        seq.release()


@pytest.mark.parametrize("step", [0.2, 0.5, 1.0, 0.33])
def test_same_frames_as_seeking_reader(tmp_path, step):
    video = _numbered_video(tmp_path / "v.mp4")
    # image clé de calibration à 2,0 s puis analyse depuis 0,3 s (retour en arrière), jusqu'au-delà de la fin
    _compare(video, [2.0] + _times(0.3, step, 7.0))


def test_big_jump_and_backward_fall_back_to_seeking(tmp_path):
    video = _numbered_video(tmp_path / "v.mp4", n=200)
    FrameReader.MAX_SKIP_S, saved = 1.0, FrameReader.MAX_SKIP_S
    try:
        _compare(video, [0.0, 0.4, 3.0, 1.2, 1.24, 7.9, 0.0, 6.0])
    finally:
        FrameReader.MAX_SKIP_S = saved


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg absent")
def test_same_frames_on_h264_with_b_frames(tmp_path):
    src = _numbered_video(tmp_path / "src.avi", n=150, fourcc="MJPG")
    dst = tmp_path / "v.mp4"
    r = subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(src), "-c:v", "libx264", "-bf", "3",
                        "-g", "48", "-pix_fmt", "yuv420p", str(dst)], capture_output=True)
    if r.returncode != 0 or not dst.exists():
        pytest.skip("libx264 indisponible")
    _compare(dst, [1.5] + _times(0.0, 0.5, 6.5) + [5.9])


def test_reads_far_fewer_seeks(tmp_path):
    video = _numbered_video(tmp_path / "v.mp4", n=150)

    class Counting:
        def __init__(self, cap):
            self.cap, self.seeks = cap, 0

        def set(self, *a):
            self.seeks += 1
            return self.cap.set(*a)

        def __getattr__(self, name):
            return getattr(self.cap, name)

    cap = Counting(cv2.VideoCapture(str(video)))
    reader = FrameReader(cap)
    frames = [reader.read_at(t) for t in _times(0.0, 0.5, 5.9)]
    cap.cap.release()
    assert all(f is not None for f in frames)
    assert cap.seeks == 1, cap.seeks          # avant : un repositionnement par image (12)
