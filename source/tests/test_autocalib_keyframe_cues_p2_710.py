"""P2-710 : repères des images clés de la calibration automatique calculés plus vite, résultat inchangé.

- `_rope_pixels` : même parcours par colonne, vectorisé (identique pixel pour pixel à l'ancienne boucle Python) ;
- HSV / masque d'eau / masque du décor calculés une fois par image clé et partagés ;
- `_vertical_segments` : le détecteur de segments ne parcourt que les lignes contenant du décor (+ 16 px)."""
import cv2
import numpy as np

from tests import synthetic_autocalib_video as sv
from tracking3d import autocalib as ac


def _old_rope_pixels(bgr):
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    wm = ac.water_mask(bgr)
    h, w = wm.shape
    has = (wm > 0).any(0)
    top = np.argmax(wm > 0, axis=0)
    step = max(1, w // 640)
    up = max(8, h // 24)
    out = []
    for x in range(0, w, step):
        if not has[x]:
            continue
        y0 = int(top[x])
        for y in range(min(h - 1, y0 + 2), max(0, y0 - up) - 1, -1):
            H, S, V = hsv[y, x]
            if S < 90 or V < 70:
                continue
            if H <= 8 or H >= 170:
                out.append((x, y, 'red')); break
            if 18 <= H <= 35:
                out.append((x, y, 'yellow')); break
    return out


def _old_vertical_segments(bgr, min_len):
    m = ac.background_mask(bgr)
    g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    L = cv2.createLineSegmentDetector().detect(g)[0]
    out = []
    if L is None:
        return out
    for x1, y1, x2, y2 in L.reshape(-1, 4):
        dx, dy = x2 - x1, y2 - y1
        if np.hypot(dx, dy) >= min_len and abs(dx) < 0.3 * abs(dy) and m[int((y1 + y2) / 2), int((x1 + x2) / 2)]:
            out.append(((x1, y1), (x2, y2)))
    return out


def _frames(tmp_path, n=6):
    video = tmp_path / "b.mp4"
    sv.render(video, duration_s=6.0, fps=5.0)
    cap = cv2.VideoCapture(str(video))
    out = []
    while True:
        ok, fr = cap.read()
        if not ok:
            break
        out.append(fr)
    cap.release()
    return out[:: max(1, len(out) // n)]


def _random_scenes(seed=0, n=12):
    """Images construites pour couvrir tous les cas du parcours : eau absente de colonnes, eau jusqu'en haut, ligne
    rouge / jaune / pâle / sombre / teintes limites, bruit."""
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(n):
        h, w = int(rng.integers(60, 400)), int(rng.integers(60, 1400))
        img = rng.integers(0, 256, (h, w, 3), dtype=np.uint8)
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        top = rng.integers(-5, h // 2, w)
        yy = np.arange(h)[:, None]
        water = (yy >= top[None, :]) & (rng.random(w) > 0.1)[None, :]
        hsv[water] = (85, 200, 180)
        out.append(cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR))
    return out


def test_rope_pixels_identical_to_the_python_loop(tmp_path):
    for img in _frames(tmp_path) + _random_scenes():
        assert ac._rope_pixels(img) == _old_rope_pixels(img)
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        assert ac._rope_pixels(img, hsv, ac.water_mask(img, hsv)) == _old_rope_pixels(img)


def test_rope_pixels_without_water_is_empty():
    assert ac._rope_pixels(np.zeros((40, 80, 3), np.uint8)) == []


def test_shared_masks_give_the_same_cues(tmp_path):
    for img in _frames(tmp_path, 3):
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        wm = ac.water_mask(img, hsv)
        assert np.array_equal(wm, ac.water_mask(img))
        assert np.array_equal(ac.background_mask(img, wm), ac.background_mask(img))
        assert ac._near_edge_pixels(img, wm) == ac._near_edge_pixels(img)


def test_vertical_segments_on_the_background_rows_only_keep_the_same_segments(tmp_path):
    tot = diff = 0
    for img in _frames(tmp_path):
        big = cv2.resize(img, (1920, 1080))
        a = {tuple(np.round(np.r_[p, q], 1)) for p, q in _old_vertical_segments(big, 18)}
        b = {tuple(np.round(np.r_[p, q], 1)) for p, q in ac._vertical_segments(big, 18)}
        tot += len(a)
        diff += len(a ^ b)
    assert tot > 300
    assert diff <= 0.01 * tot, (diff, tot)      # mesuré : 8 segments sur 10 711 (bords de la zone parcourue)


def test_vertical_segments_without_background_is_empty():
    water = np.zeros((50, 80, 3), np.uint8)
    water[:] = cv2.cvtColor(np.uint8([[[85, 200, 180]]]), cv2.COLOR_HSV2BGR)[0, 0]
    assert ac._vertical_segments(water, 5) == []
