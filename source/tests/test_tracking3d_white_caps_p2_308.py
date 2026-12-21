"""P2-308 (banc P2-305) : détecteur de la page 3D (``tracking3d.detect.Detector``) — bonnets blancs perdus.

Sur le banc (caméra connue, 12 joueuses), 52 bonnets blancs vus sur 720 positions étaient manqués : un petit bonnet
blanc entouré d'eau prend la teinte turquoise à la compression (teinte ~90, saturation ~15-25), teinte exclue de la
plage « blanc ». Le blanc quasi pur (S <= 25, V >= 150) est désormais accepté dans cette teinte ; le blanc teinté plus
saturé (reflet turquoise de l'eau) reste exclu."""
import cv2
import numpy as np

from tests import synthetic_autocalib_video as sv
from tests import synthetic_pool_video as players
from tracking3d.colors import CAP_COLORS
from tracking3d.config import ColorRange, Config
from tracking3d.detect import Detector, color_mask


def _cfg():
    cfg = Config()
    cfg.team_a.cap = ColorRange(CAP_COLORS["bleu_fonce"])
    cfg.team_b.cap = ColorRange(CAP_COLORS["blanc"])
    return cfg


def test_white_caps_tinted_by_water_are_detected_on_bench(tmp_path):
    fps, duration = 2.0, 30.0
    gt = players.trajectories(duration, fps)
    video = tmp_path / "match.mp4"
    sv.render(video, duration_s=duration, fps=fps, players=gt)
    cap = cv2.VideoCapture(str(video))
    det = None
    visible = {"A": 0, "B": 0}
    hit = {"A": 0, "B": 0}
    wrong_team = false_pos = k = 0
    errors = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        cam = sv.camera_at(k / fps, duration)
        if det is None:
            det = Detector(cam, _cfg())
        else:
            det.set_camera_if_moved(cam)
        caps = [d for d in det.detect(frame) if d.cls in ("A", "B", "GK")]
        used = set()
        for (team, _n), pts in gt.items():
            _, x, y = pts[k]
            centre = np.array([x, y, 0.2])
            u, v = cam.project(centre[None])[0]
            r = float(cam.apparent_radius_px(centre, 0.11))
            if not (0 <= u < sv.W_PX and 0 <= v < sv.H_PX):
                continue
            visible[team] += 1
            dist, j = min(((float(np.hypot(c.u - u, c.v - v)), j) for j, c in enumerate(caps)), default=(1e9, -1))
            if dist < max(4.0, 1.5 * r):
                hit[team] += 1
                used.add(j)
                wrong_team += caps[j].cls != team
                errors.append(float(np.hypot(*(caps[j].X[:2] - [x, y]))))
        false_pos += len(caps) - len(used)
        k += 1
    cap.release()
    assert visible["B"] >= 300
    assert hit["B"] / visible["B"] >= 0.97          # mesuré 0,99 (0,86 avant P2-308)
    assert hit["A"] / visible["A"] >= 0.97          # bonnets foncés : inchangés (0,98)
    assert wrong_team == 0
    assert false_pos / k <= 0.3                     # mesuré 0,13 (0,6 avant : morceaux de bonnets blancs)
    assert float(np.median(errors)) < 0.05 and float(np.percentile(errors, 90)) < 0.12


def test_saturated_turquoise_glare_is_not_white():
    """Reflet turquoise de l'eau (blanc teinté, S ~ 40-60) : toujours hors de la plage « blanc »."""
    hsv = np.array([[[88, 45, 220], [90, 60, 200], [80, 30, 240], [90, 20, 230], [10, 40, 200]]], np.uint8)
    m = color_mask(hsv, ColorRange(CAP_COLORS["blanc"]))[0] > 0
    assert m.tolist() == [False, False, False, True, True]
