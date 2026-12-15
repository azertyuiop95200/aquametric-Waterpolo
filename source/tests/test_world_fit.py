"""Calage du bassin sur le plan d'eau et les plots du bord (expérimental, R34)."""
import json
from types import SimpleNamespace

import numpy as np
from scipy.spatial.transform import Rotation as Rot

from tracking3d.autocalib import CameraTrack
from tracking3d.camera import calibrate_from_points
from tracking3d.synthetic import generate
from tracking3d.world_fit import find_markers, fit_track, sample_frames


def _setup(tmp_path):
    out = tmp_path / "s"
    generate(SimpleNamespace(out=str(out), seconds=6, fps=25, width=960, height=540, focal=615,
                             cam=[12.5, -13.0, 9.0], target=[12.5, 9.5, 0.0], seed=3))
    pts = json.loads((out / "calib_points.json").read_text())
    cam = calibrate_from_points(np.array(pts["image_points"], float), np.array(pts["pool_points"], float), (960, 540))
    return out, cam


def test_markers_found_along_both_edges(tmp_path):
    out, _ = _setup(tmp_path)
    (_, fr, _), = sample_frames(out / "video.mp4", [2.0])
    assert len(fr.markers) >= 10
    assert set(fr.markers[:, 2].astype(int)) >= {0, 1, 2}          # rouge, jaune, vert


def test_wrong_yaw_is_pulled_back_onto_the_pool(tmp_path):
    out, cam = _setup(tmp_path)
    P = np.array([[x, y, 0] for x in np.linspace(0, 25, 6) for y in np.linspace(0, 20, 5)], float)
    Rw = cam.R @ Rot.from_euler("z", 6, degrees=True).as_matrix()
    ts = np.linspace(0, 6, 4)
    tr = CameraTrack(ts, np.array([Rot.from_matrix(Rw).as_rotvec()] * 4), np.full(4, cam.K[0, 0]),
                     np.asarray(cam.center, float), (960, 540), {})
    before = np.median(np.linalg.norm(tr.camera_at(3).project(P) - cam.project(P), axis=1))
    new, q = fit_track(tr, out / "video.mp4", end_s=6, n_frames=10)
    after = np.median(np.linalg.norm(new.camera_at(3).project(P) - cam.project(P), axis=1))
    assert before > 50 and after < 0.25 * before and q["applique"]


def test_bench_measures_a_true_and_a_wrong_calibration(tmp_path):
    from tracking3d.bench import measure
    out, cam = _setup(tmp_path)
    ts = np.linspace(0, 6, 4)
    good = CameraTrack(ts, np.array([Rot.from_matrix(cam.R).as_rotvec()] * 4), np.full(4, cam.K[0, 0]),
                       np.asarray(cam.center, float), (960, 540), {"bassin": {"marges_eau_m": [2, 2, 1, 1]}})
    Rw = cam.R @ Rot.from_euler("z", 6, degrees=True).as_matrix()
    bad = CameraTrack(ts, np.array([Rot.from_matrix(Rw).as_rotvec()] * 4), np.full(4, cam.K[0, 0]),
                      np.asarray(cam.center, float), (960, 540), {"bassin": {"marges_eau_m": [2, 2, 1, 1]}})
    mg, mb = measure(good, out / "video.mp4", 0, 6, n=6), measure(bad, out / "video.mp4", 0, 6, n=6)
    assert mg["bonnes_pct"] == 100 and mg["bord_px_median"] < 2 and mg["plots_m_median"] < 0.3
    assert mb["bonnes_pct"] == 0 and mb["bord_px_median"] > 6
