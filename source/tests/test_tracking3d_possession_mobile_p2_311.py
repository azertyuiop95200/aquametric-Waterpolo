"""P2-311 (banc P2-305 avec ballon, trépied qui panoramique) : possession du ballon de la page 3D.

Caméra mobile : ``tracking3d.pipeline`` suit le ballon dans une caméra virtuelle fixe, mais les positions à l'image
des joueuses (``pix``) restent celles de l'image courante. ``compute_possession`` comparait les deux : possession
reconnue sur ~3 % des images où le ballon est tenu. ``_players_in_virtual`` les ramène dans la même caméra."""
import cv2
import numpy as np

from tests import synthetic_autocalib_video as sv
from tests import synthetic_pool_video as players_mod
from tracking3d.ball3d import compute_possession, track_ball_2d
from tracking3d.colors import CAP_COLORS
from tracking3d.config import ColorRange, Config
from tracking3d.detect import Detector
from tracking3d.pipeline import _players_in_virtual, _to_virtual


def test_possession_with_panning_camera_compares_pixels_in_same_camera(tmp_path):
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
    vcam = sv.camera_at(duration / 2, duration)       # même centre optique (trépied)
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
    # joueuses comme les construit le pipeline : position terrain + position dans l'image COURANTE
    players = {}
    for pid, key in enumerate(sorted(gt)):
        traj = np.array([[x, y] for _, x, y in gt[key]])
        pix = np.full((n, 3), np.nan)
        for k in range(n):
            c = np.array([traj[k, 0], traj[k, 1], cfg.cap_height_m])
            pix[k] = (*cams[k].project(c[None])[0], cams[k].apparent_radius_px(c, cfg.cap_radius_m))
        players[pid] = {"traj": traj, "pix": pix, "team": key[0]}
    held = np.array(phase) == "main"
    truth = np.full(n, -1)
    for k in np.flatnonzero(held):
        truth[k] = int(np.argmin([np.hypot(*(players[p]["traj"][k] - ball[k][:2])) for p in players]))

    virtual = _players_in_virtual(players, cams, vcam)
    holder = compute_possession(vcam, cfg, ball2d, virtual, fps)
    assert (holder[held] == truth[held]).mean() >= 0.85            # mesuré 0,92
    assert (holder[np.array(phase) == "vol"] == -1).mean() >= 0.9   # personne ne tient un ballon en vol
    # les positions d'origine (incrustation vidéo) ne sont pas modifiées
    assert np.allclose(players[0]["pix"][5], virtual[0]["pix"][5]) is False
    before = compute_possession(vcam, cfg, ball2d, players, fps)
    assert (before[held] == truth[held]).mean() < 0.2               # le défaut corrigé (0,00-0,03 mesuré)
