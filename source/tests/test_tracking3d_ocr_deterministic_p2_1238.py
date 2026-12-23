"""P2-1238 : Tracking 3D — les lectures des numéros de bonnet ne dépendent plus du minutage des fils Tesseract.

Avant : à l'image k, le pipeline jugeait le numéro d'une piste « confirmé » (et arrêtait de le lire) d'après les
lectures DÉJÀ TERMINÉES par les fils OCR. Un Tesseract rapide confirmait tôt, un Tesseract lent laissait relire :
nombre de lectures, votes et identités différents d'une machine (ou d'une exécution) à l'autre.
Maintenant seules comptent les lectures lancées jusqu'à l'image k - ocr_lag, attendues si besoin."""
import os
import threading
import time

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import pytest

pytest.importorskip("cv2")

from tests import synthetic_autocalib_video as av
from tests import synthetic_pool_video as pv


@pytest.fixture(scope="module")
def pool(tmp_path_factory):
    from tracking3d.autocalib import auto_calibrate_long
    path = tmp_path_factory.mktemp("p21238") / "pool.mp4"
    av.render(path, duration_s=8, fps=5, players=pv.trajectories(8, 5))
    return path, auto_calibrate_long(path, 0, 8)


def _run(pool, out, delay_s):
    from tracking3d import pipeline
    from tracking3d.config import Config
    calls, lock = [], threading.Lock()

    def fake_read(frame, u, v, r, cls, roster):     # lecture déterministe, durée imposée (Tesseract rapide ou lent)
        if delay_s:
            time.sleep(delay_s)
        with lock:
            calls.append((round(float(u), 1), round(float(v), 1)))
        return (7, 0.9)

    cfg = Config()
    cfg.detect_workers = 1
    cfg.ocr_workers = 1
    cfg.ocr_min_cap_radius_px = 0.0
    real = pipeline.read_number
    pipeline.read_number = fake_read
    try:
        pipeline.run(pool[0], pool[1], out, cfg, overlay=False, ocr=True, log=lambda *a: None)
    finally:
        pipeline.read_number = real
    return sorted(calls)


def test_ocr_reads_and_outputs_do_not_depend_on_tesseract_speed(pool, tmp_path):
    fast = _run(pool, tmp_path / "fast", 0.0)
    slow = _run(pool, tmp_path / "slow", 0.08)
    assert len(fast) >= 4                     # des lectures ont bien eu lieu
    assert fast == slow                       # mêmes bonnets lus, même nombre de lectures
    names = sorted(p.name for p in (tmp_path / "fast").glob("*.csv"))
    assert "trajectoires.csv" in names
    for name in names:
        assert (tmp_path / "fast" / name).read_bytes() == (tmp_path / "slow" / name).read_bytes(), name
