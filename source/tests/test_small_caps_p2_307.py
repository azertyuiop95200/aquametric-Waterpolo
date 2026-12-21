"""P2-307 (banc P2-305) : bonnets lointains de 3-4 px de rayon rejetés par la détection des têtes.

Le visage était cherché dans une fenêtre fixe de 18 px (720p) autour du bonnet : pour une joueuse lointaine, quelques
pixels de peau noyés dans l'eau (< 4,5 %) → bonnet rejeté. Sur la chaîne calibration auto + suivi, 5 joueuses vues
sur 12. Le visage est désormais cherché aussi juste sous le bonnet, en proportion de la taille du bonnet."""
import cv2
import numpy as np

from services.local_object_tracking import detect
from tests import synthetic_autocalib_video as sv
from tests import synthetic_pool_video as players


def _recall_and_false_positives(path, gt, fps, duration):
    cap = cv2.VideoCapture(str(path))
    visible = hit = false_pos = 0
    radii_hit = []
    k = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        cam = sv.camera_at(k / fps, duration)
        heads = [d for d in detect(frame) if d["kind"] == "head"]
        used = set()
        for pts in gt.values():
            _, x, y = pts[k]
            centre = np.array([x, y, 0.2])
            u, v = cam.project(centre[None])[0]
            r = float(cam.apparent_radius_px(centre, 0.11))
            if not (0 <= u < sv.W_PX and 0 <= v < sv.H_PX):
                continue
            visible += 1
            d, j = min(((float(np.hypot(h["x"] * sv.W_PX - u, h["y"] * sv.H_PX - v)), j)
                        for j, h in enumerate(heads)), default=(1e9, -1))
            if d < max(4.0, 1.5 * r):
                hit += 1
                used.add(j)
                radii_hit.append(r)
        false_pos += len(heads) - len(used)
        k += 1
    cap.release()
    return hit / visible, false_pos / max(k, 1), radii_hit, visible


def test_far_small_caps_are_detected_without_more_false_positives(tmp_path):
    fps, duration = 2.0, 30.0
    gt = players.trajectories(duration, fps)
    video = tmp_path / "match.mp4"
    sv.render(video, duration_s=duration, fps=fps, players=gt)
    recall, fp_per_frame, radii, visible = _recall_and_false_positives(video, gt, fps, duration)
    assert visible >= 600
    assert recall >= 0.95                 # mesuré 0,98 (0,38 avant P2-307)
    assert min(radii) < 3.5               # les bonnets de ~3 px de rayon sont bien vus
    assert fp_per_frame <= 1.6            # mesuré 1,52 (1,67 avant : pas de fausses têtes en plus)


def test_small_dark_blob_without_face_is_still_rejected():
    """Une petite tache sombre sur l'eau, sans visage dessous, reste rejetée (pas de tête inventée)."""
    img = np.zeros((720, 1280, 3), np.uint8)
    img[:] = (165, 160, 40)                                   # eau turquoise
    cv2.circle(img, (640, 360), 4, (35, 20, 10), -1)          # tache sombre isolée
    cv2.circle(img, (300, 400), 4, (240, 240, 240), -1)       # reflet blanc isolé
    assert [d for d in detect(img) if d["kind"] == "head"] == []
    cv2.ellipse(img, (640, 368), (5, 4), 0, 0, 360, (120, 160, 220), -1)   # visage sous le bonnet sombre
    heads = [d for d in detect(img) if d["kind"] == "head"]
    assert len(heads) == 1 and abs(heads[0]["x"] * 1280 - 640) < 3
