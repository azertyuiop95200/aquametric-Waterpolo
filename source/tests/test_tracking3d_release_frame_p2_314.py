"""P2-314 (banc P2-305 avec ballon, trépied qui panoramique) : instant du lâcher et vitesse des passes / tirs.

La fenêtre de vitesse de ``compute_possession`` regarde 2 images en avant : la possession s'arrêtait 1 à 2 images
AVANT le lâcher. Le vol ajusté par ``reconstruct_ball`` commençait alors ballon encore en main : erreur de
reprojection 13-28 px (au lieu de < 1 px), point de lâcher sous l'eau à ~0,8 m du vrai, vitesse surestimée de 3 à 9 %."""
import cv2
import numpy as np

from tests import synthetic_autocalib_video as sv
from tests import synthetic_pool_video as players_mod
from tracking3d.ball3d import compute_possession, reconstruct_ball, track_ball_2d
from tracking3d.colors import CAP_COLORS
from tracking3d.config import ColorRange, Config
from tracking3d.detect import Detector
from tracking3d.pipeline import _players_in_virtual, _to_virtual


def test_flights_start_at_the_release_frame_with_true_speed(tmp_path):
    fps, duration = 10.0, 20.0
    gt = players_mod.trajectories(duration, fps)
    ball, phase = sv.ball_trajectory(gt, duration, fps)
    video = tmp_path / "match.mp4"
    sv.render(video, duration_s=duration, fps=fps, players=gt, ball=ball)
    cfg = Config()
    cfg.team_a.cap = ColorRange(CAP_COLORS["bleu_fonce"])
    cfg.team_b.cap = ColorRange(CAP_COLORS["blanc"])
    n = int(duration * fps)
    cams = [sv.camera_at(k / fps, duration) for k in range(n)]
    vcam = sv.camera_at(duration / 2, duration)
    det = Detector(cams[0], cfg)
    det.use_static_reference(vcam)
    cap = cv2.VideoCapture(str(video))
    ball_dets = []
    for k in range(n):
        ok, frame = cap.read()
        assert ok
        det.set_camera_if_moved(cams[k])
        balls = [d for d in det.detect(frame) if d.cls == "ball"]
        ball_dets.append([b for b in (_to_virtual(d, cams[k], vcam) for d in balls) if b is not None])
    cap.release()
    ball2d = track_ball_2d(ball_dets, fps)
    players = {}
    for pid, key in enumerate(sorted(gt)):
        traj = np.array([[x, y] for _, x, y in gt[key]])
        pix = np.full((n, 3), np.nan)
        for k in range(n):
            c = np.array([traj[k, 0], traj[k, 1], cfg.cap_height_m])
            pix[k] = (*cams[k].project(c[None])[0], cams[k].apparent_radius_px(c, cfg.cap_radius_m))
        players[pid] = {"traj": traj, "pix": pix, "team": key[0], "cls": key[0]}
    virtual = _players_in_virtual(players, cams, vcam)
    holder = compute_possession(vcam, cfg, ball2d, virtual, fps)
    ph = np.array(phase)
    B = np.array(ball)
    held = ph == "main"
    truth = np.full(n, -1)
    for k in np.flatnonzero(held):
        truth[k] = int(np.argmin([np.hypot(*(players[p]["traj"][k] - B[k][:2])) for p in players]))
    assert (holder[held] == truth[held]).mean() >= 0.97          # mesuré 1,00 (avant : 0,92)

    _, _, flights = reconstruct_ball(vcam, cfg, ball2d, holder, virtual, fps)
    assert len(flights) == 7
    on_time, errs = 0, []
    for fl in flights:
        k0 = next(k for k in range(max(0, fl.f_start - 3), fl.f_end + 1) if ph[k] == "vol")   # 1re image en l'air
        on_time += fl.f_start == k0 - 1                           # le vol part de la dernière image en main
        v = (B[k0] - B[k0 - 1]) * fps
        v[2] += 0.5 * 9.81 / fps
        errs.append(abs(fl.speed_kmh - np.linalg.norm(v) * 3.6) / (np.linalg.norm(v) * 3.6))
        assert fl.rms_px < 3.0                                    # mesuré 0,3-1,6 (avant : 13-28 px)
        assert np.linalg.norm(fl.p0 - B[k0 - 1]) < 0.4             # point de lâcher (avant : ~0,8 m, sous l'eau)
    assert on_time == len(flights)                                # avant : 1 sur 7
    assert np.median(errs) < 0.03 and max(errs) < 0.06            # mesuré 1,6 % / 4,1 % (avant : 4,2 % / 9,3 %)
