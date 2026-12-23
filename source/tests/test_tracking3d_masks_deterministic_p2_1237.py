"""P2-1237 : Tracking 3D multi-fils — les masques d'une image ne dépendent plus des images qu'un fil a vues avant elle.

Avant : chaque fil appliquait `set_camera_if_moved` à SES images ; selon la répartition (ordonnancement des fils), une
image pouvait garder les masques d'une caméra plus ancienne (écart < 1 px du bassin) ou en recalculer : masques
différents de centaines de pixels, `trajectoires.csv` différent d'un octet entre 7 fils et 1 fil (test P1-833 instable).
Maintenant le fil principal choisit, dans l'ordre des images, la caméra qui porte les masques (`mask_planner`)."""
import os
import random
from concurrent.futures import ThreadPoolExecutor

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import numpy as np
import pytest

pytest.importorskip("cv2")

from tests import synthetic_autocalib_video as av
from tests import synthetic_pool_video as pv


@pytest.fixture(scope="module")
def pool(tmp_path_factory):
    from tracking3d.autocalib import auto_calibrate_long
    path = tmp_path_factory.mktemp("p21237") / "pool.mp4"
    av.render(path, duration_s=8, fps=5, players=pv.trajectories(8, 5))
    return path, auto_calibrate_long(path, 0, 8)


def _state(d):
    return d.cap_mask.copy(), d.water_mask.copy(), d.volume_mask.copy(), d._roi


def _same(a, b):
    return a[3] == b[3] and all(np.array_equal(x, y) for x, y in zip(a[:3], b[:3]))


def test_masks_of_a_frame_do_not_depend_on_the_split_between_threads(pool):
    from tracking3d.config import Config
    from tracking3d.detect import Detector
    cams = [pool[1].camera_at(k / 5) for k in range(40)]
    base = Detector(cams[0], Config())
    ref_d = base.clone()
    ref = {}
    for k in range(40):                     # un seul fil : l'ordre des images
        ref_d.set_camera_if_moved(cams[k])
        ref[k] = _state(ref_d)
    rng = random.Random(1237)
    for trial in range(60):
        n = 2 + trial % 6
        plan = base.mask_planner()
        mask_cams = [plan(c) for c in cams]  # décidé dans l'ordre des images (fil principal)
        clones = [base.clone() for _ in range(n)]
        for k in range(40):
            d = clones[rng.randrange(n)]
            d.use_masks_of(mask_cams[k], cams[k])
            assert d.cam is cams[k]
            assert _same(_state(d), ref[k]), (trial, k)


def _run(pool, out, workers):
    import hashlib
    import threading
    from tracking3d import pipeline
    from tracking3d.config import Config
    from tracking3d.detect import Detector
    seen, lock, raw = {}, threading.Lock(), Detector.detect_raw

    def spy(self, frame):              # masques réellement utilisés pour chaque image
        key = hashlib.sha1(frame.tobytes()).hexdigest()
        val = hashlib.sha1(self.cap_mask.tobytes() + self.water_mask.tobytes() + self.volume_mask.tobytes()
                           + repr(self._roi).encode()).hexdigest()
        with lock:
            seen[key] = val
        return raw(self, frame)
    cfg = Config()
    cfg.detect_workers = 1
    real = pipeline.ThreadPoolExecutor

    class RoundRobin:
        """`workers` fils, images distribuées à tour de rôle : une répartition imposée, différente de 1 fil."""
        def __init__(self, max_workers, **kw):
            self.pools = [real(max_workers=1) for _ in range(workers)]
            self.i = 0

        def submit(self, fn, *a):
            self.i += 1
            return self.pools[self.i % len(self.pools)].submit(fn, *a)

        def shutdown(self, *a, **kw):
            for p in self.pools:
                p.shutdown(*a, **kw)

    if workers > 1:
        pipeline.ThreadPoolExecutor = lambda max_workers, **kw: (RoundRobin(max_workers) if kw.get(
            "thread_name_prefix") == "t3d-detect" else real(max_workers=max_workers, **kw))
    Detector.detect_raw = spy
    try:
        pipeline.run(pool[0], pool[1], out, cfg, overlay=False, ocr=False, log=lambda *a: None)
    finally:
        pipeline.ThreadPoolExecutor = real
        Detector.detect_raw = raw
    return seen


@pytest.mark.parametrize("workers", [2, 7])
def test_pipeline_same_csv_whatever_the_split(pool, tmp_path, workers):
    one = _run(pool, tmp_path / "one", 1)
    many = _run(pool, tmp_path / "many", workers)
    assert len(one) > 20 and one == many    # mêmes masques pour chaque image, quelle que soit la répartition
    names = sorted(p.name for p in (tmp_path / "one").glob("*.csv"))
    assert "trajectoires.csv" in names
    for name in names:
        assert (tmp_path / "one" / name).read_bytes() == (tmp_path / "many" / name).read_bytes(), name
