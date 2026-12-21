"""P2-309 (limite trouvée par P2-306) : tangage de la calibration automatique fixé par le bord PROCHE du bassin.

La ligne d'eau du bord opposé est une droite : la pose ne la contraint pas en rotation autour d'elle-même ; seule la
verticale du décor fixait ce tangage (~0,4° d'erreur avec zoom -> côté caméra ~0,42 m sur le banc). Le bord proche
(y = 0), quand il est visible et forme une droite cohérente, fixe désormais ce tangage. Mesuré (banc, zoom ×1,5) :
côté caméra 0,42 -> 0,10 m ; sans zoom 0,16 -> 0,11 m. Bord proche masqué (bandeau incrusté) : ignoré."""
import cv2
import numpy as np

from tests import synthetic_autocalib_video as sv
from tracking3d.autocalib import _near_edge_pixels, auto_calibrate


def _errors(track, truth):
    far, near = [], []
    for t in track.times[::5]:
        cam, ref = track.camera_at(t), truth(t)
        for x in np.arange(0.0, 25.1, 2.5):
            for y in (1.0, 19.0):
                uv = ref.project(np.array([[x, y, 0.0]]))
                if not (0 <= uv[0, 0] < sv.W_PX and 0 <= uv[0, 1] < sv.H_PX):
                    continue
                X = np.asarray(cam.backproject_to_height(uv, 0.0)).reshape(-1)[:2]
                (far if y > 10 else near).append(float(np.hypot(X[0] - x, X[1] - y)))
    return far, near


def test_near_edge_fixes_pitch_with_zoom(tmp_path):
    video = tmp_path / "zoom.mp4"
    truth = sv.render(video, duration_s=30.0, fps=5.0, zoom=0.5)
    track = auto_calibrate(video)
    far, near = _errors(track, truth)
    assert track.quality["bord_proche"] == "utilisé"
    assert max(near) < 0.2, max(near)               # mesuré 0,10 m (0,42 m avant P2-309)
    assert max(far) < 0.2, max(far)                 # mesuré 0,15 m
    assert abs(track.quality["camera_m"][2] - 7.0) <= 0.15


def test_hidden_near_edge_is_ignored(tmp_path):
    """Bandeau incrusté posé sur le bord proche : la limite de l'eau n'est plus le bord, elle est ignorée."""
    raw, video = tmp_path / "raw.mp4", tmp_path / "band.mp4"
    truth = sv.render(raw, duration_s=30.0, fps=5.0)
    cap = cv2.VideoCapture(str(raw))
    vw = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"mp4v"), 5.0, (sv.W_PX, sv.H_PX))
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frame[560:640, 100:1180] = (60, 40, 30)
        vw.write(frame)
    vw.release()
    cap.release()
    track = auto_calibrate(video)
    far, near = _errors(track, truth)
    assert track.quality["bord_proche"] != "utilisé"
    assert max(near) < 0.6 and max(far) < 0.3       # comme avant P2-309 (mesuré 0,20 / 0,10 m)


def test_no_near_edge_when_water_reaches_image_bottom():
    img = np.full((720, 1280, 3), (150, 150, 150), np.uint8)
    img[300:, :] = (165, 160, 40)                                  # eau jusqu'au bas de l'image
    assert _near_edge_pixels(img) == []
    img[650:, :] = (175, 180, 185)                                 # plage proche visible
    px = _near_edge_pixels(img)
    assert len(px) >= 600 and all(abs(y - 650) <= 1 for _, y in px)
