import json
import os
import pickle
import time

import numpy as np

from tracking3d import num_learn


def _pkl(d, players):
    (d / "resultats").mkdir(exist_ok=True)
    (d / "resultats" / "etape_ballon.pkl").write_bytes(pickle.dumps({"players": players, "f_start": 0, "stride": 2}))


def test_numbers_follow_tracks_after_new_analysis(tmp_path):
    n = 50
    pix = np.full((n, 3), np.nan); pix[10:40] = np.c_[np.linspace(100, 400, 30), np.full(30, 200.0), np.full(30, 12.0)]
    other = np.full((n, 3), np.nan); other[0:50] = (900.0, 500.0, 12.0)
    _pkl(tmp_path, {7: {"pix": pix}, 8: {"pix": other}})
    num_learn.record(tmp_path, [{"id": "7", "equipe": "CNM", "numero": 4}])
    assert num_learn.freeze_labels(tmp_path) == 1
    # nouvelle analyse : la même joueuse coupée en deux pistes de numéros internes différents
    a, b = np.full((n, 3), np.nan), np.full((n, 3), np.nan)
    a[10:25], b[25:40] = pix[10:25], pix[25:40]
    time.sleep(1.1)
    _pkl(tmp_path, {3: {"pix": other}, 21: {"pix": a}, 22: {"pix": b}})
    os.utime(tmp_path / "resultats" / "etape_ballon.pkl")
    lab = num_learn.labels(tmp_path)
    assert lab["21"]["numero"] == 4 and lab["22"]["numero"] == 4 and "3" not in lab
