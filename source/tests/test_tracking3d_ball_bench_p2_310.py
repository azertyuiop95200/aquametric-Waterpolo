"""P2-310 (banc P2-305 avec ballon) : détection du ballon de la page 3D (``tracking3d.detect.Detector``).

Mesuré sur le banc (trépied qui panoramique, 12 joueuses, ballon jaune tenu / en vol / sur l'eau) : ~1,5 faux ballon
par image, tous des morceaux de la ligne d'eau jaune du bord opposé (trait fin morcelé par la compression). La carte
des objets jaunes fixes, tenue en pixels de l'image courante, ne les reconnaissait jamais dès que la caméra bouge."""
import cv2
import numpy as np

from tests import synthetic_autocalib_video as sv
from tests import synthetic_pool_video as players
from tracking3d.colors import CAP_COLORS
from tracking3d.config import ColorRange, Config
from tracking3d.detect import Detection, Detector


def _cfg():
    cfg = Config()
    cfg.team_a.cap = ColorRange(CAP_COLORS["bleu_fonce"])
    cfg.team_b.cap = ColorRange(CAP_COLORS["blanc"])
    return cfg


def test_ball_on_bench_without_lane_rope_false_positives(tmp_path):
    fps, duration = 10.0, 20.0
    gt = players.trajectories(duration, fps)
    ball, phase = sv.ball_trajectory(gt, duration, fps)
    video = tmp_path / "match.mp4"
    sv.render(video, duration_s=duration, fps=fps, players=gt, ball=ball)
    det = Detector(sv.camera_at(0.0, duration), _cfg())
    det.use_static_reference(sv.camera_at(duration / 2, duration))
    cap = cv2.VideoCapture(str(video))
    seen = {"main": [0, 0], "vol": [0, 0], "eau": [0, 0]}
    held_err, false_pos, k = [], 0, 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        cam = sv.camera_at(k / fps, duration)
        det.set_camera_if_moved(cam)
        balls = [d for d in det.detect(frame) if d.cls == "ball"]
        X = np.asarray(ball[k], float)
        u, v = cam.project(X[None])[0]
        if 0 <= u < sv.W_PX and 0 <= v < sv.H_PX:
            seen[phase[k]][0] += 1
            d = [float(np.hypot(b.u - u, b.v - v)) for b in balls]
            if d and min(d) < 6:
                seen[phase[k]][1] += 1
                false_pos += len(balls) - 1
                if phase[k] == "main":
                    held_err.append(float(np.hypot(*(balls[int(np.argmin(d))].X[:2] - X[:2]))))
            else:
                false_pos += len(balls)
        k += 1
    cap.release()
    assert seen["main"][0] >= 100 and seen["vol"][0] >= 60
    assert seen["main"][1] / seen["main"][0] >= 0.97           # mesuré 1,00
    assert seen["eau"][1] / seen["eau"][0] >= 0.9               # mesuré 1,00
    assert seen["vol"][1] / seen["vol"][0] >= 0.8               # mesuré 0,86 (vols hauts du côté opposé perdus)
    assert float(np.median(held_err)) < 0.05                    # ballon tenu : 0,02 m
    assert false_pos / k <= 0.25                                # mesuré 0,10 (1,46 avant P2-310)


def test_static_map_follows_world_position_when_camera_pans():
    """Objet jaune fixe du décor vu par une caméra qui panoramique : il se déplace à l'image, mais la carte tenue
    dans la caméra de référence le reconnaît (sans référence : jamais écarté)."""
    duration = 20.0
    X = np.array([4.8, 18.2, 0.45])

    def run(with_ref):
        det = Detector(sv.camera_at(0.0, duration), _cfg())
        if with_ref:
            det.use_static_reference(sv.camera_at(duration / 2, duration))
        kept = 0
        for k in range(400):
            cam = sv.camera_at(k / 20.0, duration)
            u, v = cam.project(X[None])[0]
            if not (0 <= u < sv.W_PX and 0 <= v < sv.H_PX):
                continue
            kept += len(det.filter_static([Detection("ball", float(u), float(v), 2.0, 1.0, X.copy())]))
        return kept

    kept_ref, kept_px = run(True), run(False)
    assert kept_ref < 200           # écarté après ~110-160 apparitions (décroissance de la carte)
    assert kept_px > 300            # l'objet change de case à chaque image : jamais reconnu
