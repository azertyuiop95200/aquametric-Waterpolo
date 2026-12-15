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
    # bassin de synthèse : 29 m d'eau, lignes de but à 2 m des bords ; repère du bassin = bord de l'eau
    new, q = fit_track(tr, out / "video.mp4", L=29.0, end_s=6, n_frames=10)
    after = np.median(np.linalg.norm(new.camera_at(3).project(P + [2.0, 0, 0]) - cam.project(P), axis=1))
    assert before > 50 and after < 0.25 * before and q["applique"]
    # bassin de synthèse peu réaliste (2 m d'eau derrière les buts, plot rouge possible sur la ligne de but) :
    # seule la ligne de but bien visible est vérifiée
    assert abs(q["lignes_de_but_m"][0] - 2.0) < 0.6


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


def test_repair_fixes_a_short_wrong_stretch_and_reloads(tmp_path):
    from tracking3d.calib_check import load_track
    from tracking3d.world_fit import repair_track
    out, cam = _setup(tmp_path)
    ts = np.linspace(0, 6, 13)
    bad = {5, 6, 7}                                    # 2,5 à 3,5 s : décroché de 7°
    rv = [Rot.from_matrix(cam.R @ (Rot.from_euler("z", 7, degrees=True).as_matrix() if i in bad else np.eye(3))).as_rotvec()
          for i in range(len(ts))]
    tr = CameraTrack(ts, np.array(rv), np.full(len(ts), cam.K[0, 0]), np.asarray(cam.center, float), (960, 540),
                     {"bassin": {"marges_eau_m": [2, 2, 1, 1]}})
    P = np.array([[x, y, 0] for x in np.linspace(0, 25, 6) for y in np.linspace(0, 20, 5)], float)
    err = lambda c: np.median(np.linalg.norm(c.project(P) - cam.project(P), axis=1))
    fixed, q = repair_track(tr, out / "video.mp4", start_s=0, end_s=6, step_s=0.5)
    assert err(tr.camera_at(3.0)) > 50 and err(fixed.camera_at(3.0)) < 10 and q["corrigees"] >= 2
    assert err(fixed.camera_at(0.5)) < 1.0
    back = load_track(json.loads(json.dumps(fixed.to_dict())))
    assert abs(err(back.camera_at(3.0)) - err(fixed.camera_at(3.0))) < 1e-6


def test_one_window_far_off_is_rescued_alone(tmp_path):
    from tracking3d.autocalib import PiecewiseTrack
    out, cam = _setup(tmp_path)
    P = np.array([[x, y, 0] for x in np.linspace(0, 25, 6) for y in np.linspace(0, 20, 5)], float)
    rv_ok = Rot.from_matrix(cam.R).as_rotvec()
    rv_bad = Rot.from_matrix(cam.R @ Rot.from_euler("z", 14, degrees=True).as_matrix()).as_rotvec()
    C = np.asarray(cam.center, float) + [2.0, 0, 0]
    p1 = CameraTrack(np.linspace(0, 3, 4), np.array([rv_ok] * 4), np.full(4, cam.K[0, 0]), C, (960, 540), {})
    p2 = CameraTrack(np.linspace(3, 6, 4), np.array([rv_bad] * 4), np.full(4, cam.K[0, 0]), C, (960, 540), {})
    tr = PiecewiseTrack([p1, p2])
    new, q = fit_track(tr, out / "video.mp4", L=29.0, end_s=6, n_frames=16)
    err = np.median(np.linalg.norm(new.camera_at(5.0).project(P + [2.0, 0, 0]) - cam.project(P), axis=1))
    assert err < 10, err


def test_repair_finds_a_frame_from_scratch_when_far_off(tmp_path):
    from tracking3d.world_fit import repair_track
    out, cam = _setup(tmp_path)
    ts = np.linspace(0, 6, 13)
    rv = [Rot.from_matrix(cam.R @ Rot.from_euler("z", 25, degrees=True).as_matrix()).as_rotvec()] * len(ts)
    tr = CameraTrack(ts, np.array(rv), np.full(len(ts), cam.K[0, 0] * 1.2), np.asarray(cam.center, float), (960, 540),
                     {"bassin": {"marges_eau_m": [2, 2, 1, 1]}})
    P = np.array([[x, y, 0] for x in np.linspace(0, 25, 6) for y in np.linspace(0, 20, 5)], float)
    err = lambda c: np.median(np.linalg.norm(c.project(P) - cam.project(P), axis=1))
    fixed, q = repair_track(tr, out / "video.mp4", start_s=0, end_s=6, step_s=1.0)
    assert err(tr.camera_at(2.25)) > 100 and err(fixed.camera_at(2.25)) < 10, (err(fixed.camera_at(2.25)), q)


def test_match_geometry_from_another_quarter_is_kept(tmp_path):
    out, cam = _setup(tmp_path)
    Rw = cam.R @ Rot.from_euler("z", 6, degrees=True).as_matrix()
    C = np.asarray(cam.center, float) + [2.0, 0, 0]
    tr = CameraTrack(np.linspace(0, 6, 4), np.array([Rot.from_matrix(Rw).as_rotvec()] * 4), np.full(4, cam.K[0, 0]),
                     C + [0.5, -0.5, 0.3], (960, 540), {})
    geo = {"center": C.tolist(), "goals": [2.0, 27.0], "margins": [0, 0, 1.0, 1.0]}
    new, q = fit_track(tr, out / "video.mp4", L=29.0, end_s=6, n_frames=10, center_hint=geo)
    assert abs(q["lignes_de_but_m"][0] - 2.0) < 0.05 and abs(q["lignes_de_but_m"][1] - 27.0) < 0.05
    assert np.linalg.norm(np.asarray(new.center) - C) < 0.1 and q["ecart_bord_px"] < 3


def test_keyframe_calibration_from_match_geometry_alone(tmp_path):
    from tracking3d.world_fit import keyframe_calibrate
    out, cam = _setup(tmp_path)
    C = np.asarray(cam.center, float) + [2.0, 0, 0]
    geo = {"center": C.tolist(), "goals": [2.0, 27.0], "margins": [0, 0, 1.0, 1.0], "focal": float(cam.K[0, 0]) * 1.1}
    tr = keyframe_calibrate(out / "video.mp4", 29.0, 20.0, geo, 0.0, 6.0)
    P = np.array([[x, y, 0] for x in np.linspace(0, 25, 6) for y in np.linspace(0, 20, 5)], float)
    for t in (1.0, 3.3, 5.0):
        err = np.median(np.linalg.norm(tr.camera_at(t).project(P + [2.0, 0, 0]) - cam.project(P), axis=1))
        assert err < 6 and tr.valid_at(t), (t, err)
    from tracking3d.calib_check import load_track
    back = load_track(json.loads(json.dumps(tr.to_dict())))
    assert np.allclose(back.camera_at(3.3).R, tr.camera_at(3.3).R) and back.valid_at(3.3)


def test_cone_map_is_learned_from_a_good_calibration(tmp_path):
    from tracking3d.world_fit import learn_cone_map
    out, cam = _setup(tmp_path)
    tr = CameraTrack(np.linspace(0, 6, 4), np.array([Rot.from_matrix(cam.R).as_rotvec()] * 4), np.full(4, cam.K[0, 0]),
                     np.asarray(cam.center, float), (960, 540), {"bassin": {"marges_eau_m": [2, 2, 1, 1]}})
    cmap = learn_cone_map(tr, out / "video.mp4", 25.0, 20.0, 0.0, 6.0, n=12)
    red = sorted(cmap["0"].get("far", []) + cmap["0"].get("near", []))
    assert any(abs(x - 2.0) < 0.4 for x in red) and any(abs(x - 23.0) < 0.4 for x in red), cmap


def test_lens_distortion_is_estimated(tmp_path):
    import cv2
    from tracking3d.world_fit import undistort_points, undistort_image
    out, cam = _setup(tmp_path)
    k1 = -0.12                     # barillet d'un grand angle
    cap = cv2.VideoCapture(str(out / "video.mp4"))
    w, h = int(cap.get(3)), int(cap.get(4))
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
    src = undistort_points(np.stack([xs.ravel(), ys.ravel()], -1), k1, w, h).astype(np.float32)
    mx, my = src[:, 0].reshape(h, w), src[:, 1].reshape(h, w)
    vw = cv2.VideoWriter(str(tmp_path / "dist.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), 25, (w, h))
    while True:
        ok, fr = cap.read()
        if not ok:
            break
        vw.write(cv2.remap(fr, mx, my, cv2.INTER_LINEAR))
    vw.release()
    C = np.asarray(cam.center, float) + [2.0, 0, 0]
    tr = CameraTrack(np.linspace(0, 6, 4), np.array([Rot.from_matrix(cam.R).as_rotvec()] * 4),
                     np.full(4, cam.K[0, 0]), C, (960, 540), {})
    new, q = fit_track(tr, tmp_path / "dist.mp4", L=29.0, end_s=6, n_frames=10)
    assert abs(q["distorsion_k1"] - k1) < 0.05, q
    # l'image redressée revient à l'image d'origine
    fr = cv2.imread(str(out / "frame_check.png")) if (out / "frame_check.png").exists() else None
    if fr is None:
        cap = cv2.VideoCapture(str(out / "video.mp4")); _, fr = cap.read()
    back = undistort_image(cv2.remap(fr, mx, my, cv2.INTER_LINEAR), k1)
    assert np.median(np.abs(back[100:-100, 150:-150].astype(int) - fr[100:-100, 150:-150].astype(int))) < 6
