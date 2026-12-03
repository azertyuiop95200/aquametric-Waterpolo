"""Contrôle de la calibration par le plan d'eau (R29) : une calibration juste n'est jamais dégradée, une
fenêtre fausse est corrigée ou déclarée non mesurable, et la trajectoire corrigée se recharge."""
import json
from types import SimpleNamespace

import numpy as np
from scipy.spatial.transform import Rotation as Rot

from tracking3d.autocalib import CameraTrack
from tracking3d.calib_check import CorrectedTrack, correct_track, load_track
from tracking3d.camera import calibrate_from_points
from tracking3d.synthetic import generate


def _setup(tmp_path):
    out = tmp_path / "synth"
    generate(SimpleNamespace(out=str(out), seconds=10, fps=25, width=960, height=540, focal=615,
                             cam=[12.5, -13.0, 9.0], target=[12.5, 9.5, 0.0], seed=3))
    pts = json.loads((out / "calib_points.json").read_text())
    cam = calibrate_from_points(np.array(pts["image_points"], float), np.array(pts["pool_points"], float), (960, 540))
    return out, cam


def _err(a, b):
    P = np.array([[x, y, 0] for x in np.linspace(0, 25, 6) for y in np.linspace(0, 20, 5)], float)
    return float(np.median(np.linalg.norm(a.project(P) - b.project(P), axis=1)))


def _track(cam, bad_deg):
    ts = np.linspace(0, 10, 7)
    ax = np.array([0.3, 1.0, 0.2]) / np.linalg.norm([0.3, 1.0, 0.2])
    rv = [Rot.from_matrix(Rot.from_rotvec(np.radians(bad_deg.get(i, 0.0)) * ax).as_matrix() @ cam.R).as_rotvec()
          for i in range(len(ts))]
    return CameraTrack(ts, np.array(rv), np.array([cam.K[0, 0]] * len(ts)), np.asarray(cam.center, float),
                       (960, 540), {"methode": "test"})


def test_good_calibration_is_left_untouched(tmp_path):
    out, cam = _setup(tmp_path)
    tr = _track(cam, {})
    ct = correct_track(tr, out / "video.mp4", step_s=1.0)
    import cv2
    diag = (cv2.__version__, ct.check, np.round(ct.errs, 1).tolist(), np.round(ct.ious, 3).tolist(),
            np.round(np.degrees(np.linalg.norm(ct.rotvecs, axis=1)), 2).tolist(), ct.center.tolist(),
            np.asarray(cam.center).tolist(), [round(_err(ct.camera_at(t), cam), 1) for t in ct.kt])
    for t in (1.0, 5.0, 8.5):
        assert _err(ct.camera_at(t), cam) < 0.5, diag
        assert ct.valid_at(t)
    assert ct.check["corrigees"] == 0
    assert "controle_eau" in ct.quality and ct.quality["methode"] == "test"


def test_wrong_window_is_fixed_or_rejected_and_reloads(tmp_path):
    out, cam = _setup(tmp_path)
    tr = _track(cam, {3: 8.0})                       # une image clé fausse de 8° au milieu (t = 5 s)
    ct = correct_track(tr, out / "video.mp4", step_s=0.5)
    before, after = _err(tr.camera_at(5.0), cam), _err(ct.camera_at(5.0), cam)
    assert before > 60
    assert after < 0.6 * before or not ct.valid_at(5.0)
    assert _err(ct.camera_at(0.5), cam) < 0.5        # loin de la fenêtre fausse : intact
    d = ct.to_dict()
    back = load_track(json.loads(json.dumps(d)))
    assert isinstance(back, CorrectedTrack)
    assert _err(back.camera_at(5.0), ct.camera_at(5.0)) < 1e-6
    assert back.valid_at(5.0) == ct.valid_at(5.0)
