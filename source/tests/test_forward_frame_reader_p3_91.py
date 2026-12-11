"""P3-91 : scan_local_video lisait chaque échantillon par une recherche (set POS_MSEC) qui redécode depuis l'image clé
(93 % du temps mesuré). Les échantillons rapprochés sont lus en avançant : MÊMES images, beaucoup moins de recherches."""
import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")


def _video(path, seconds=12, fps=10):
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (160, 96))
    for i in range(seconds * fps):
        frame = np.zeros((96, 160, 3), np.uint8)
        frame[:, :, 0] = (i * 7) % 256
        cv2.putText(frame, str(i), (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (255, 255, 255), 2)
        writer.write(frame)
    writer.release()


class _Counting:
    def __init__(self, cap):
        self.cap, self.seeks = cap, 0

    def set(self, *a):
        self.seeks += 1
        return self.cap.set(*a)

    def __getattr__(self, name):
        return getattr(self.cap, name)


def test_forward_reader_returns_the_same_frames_as_seeking(tmp_path):
    from services.vision_baseline import _ForwardFrameReader
    from services.browser_capture_media import read_frame_at
    path = tmp_path / "v.mp4"
    _video(path)
    cap = _Counting(cv2.VideoCapture(str(path)))
    reader = _ForwardFrameReader(path, cap, 10.0)
    ref = cv2.VideoCapture(str(path))
    times = list(np.linspace(0.0, 11.5, 24)) + [6.05, 6.1, 3.0, 11.0, 0.0]  # retours en arrière compris
    for t in times:
        got = reader.read(float(t))
        want = read_frame_at(path, float(t), ref)
        assert got is not None and want is not None
        assert np.array_equal(got, want), t
    # 24 échantillons espacés de 0,5 s : 1 seule recherche ; puis 5 pour les retours en arrière / sauts > 4 s.
    assert cap.seeks == 6


def test_large_gaps_still_seek(tmp_path):
    from services.vision_baseline import _ForwardFrameReader, SEQUENTIAL_MAX_GAP_S
    path = tmp_path / "v.mp4"
    _video(path, seconds=12)
    cap = _Counting(cv2.VideoCapture(str(path)))
    reader = _ForwardFrameReader(path, cap, 10.0)
    step = SEQUENTIAL_MAX_GAP_S + 1.0
    for t in (0.0, step, 2 * step):
        assert reader.read(t) is not None
    assert cap.seeks == 3
