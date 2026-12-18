"""P1-644 : deux joueuses à bonnet CLAIR l'une derrière l'autre, image compressée (JPEG qualité 70-85) : 0 bonnet sur 2.

Le liseré clair autour des visages (chrominance sous-échantillonnée) reliait les deux bonnets et le visage de devant en
une seule forme trop grande pour y trouver un visage (rejetée), ou acceptée comme UN bonnet au milieu des deux. Mesuré
avant : 29 cas sur 30 faux (r = 6-10 px, écart 1,3-2,6 rayons, JPEG 70 et 85). Après : la paire est retrouvée pour
r = 8-10 px dès 1,6 rayon d'écart. Limites restantes (inchangées) : bonnets presque superposés (1,3 rayon) et petits
bonnets lointains (r = 6 px, fusion des bonnets de même couleur à moins de 17 px, voir P1-643).
"""
import cv2
import numpy as np

from services.local_object_tracking import detect
from tests.test_marked_pair_p1_642 import WATER, H, W, SKIN, _player

LIGHT = (240, 240, 240)


def _jpeg(img, q):
    ok, enc = cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, q])
    assert ok
    return cv2.imdecode(enc, 1)


def _heads(img):
    return [d for d in detect(img) if d['kind'] == 'head']


def test_light_pair_is_two_caps_under_jpeg():
    for r in (8, 10):
        for k in (1.6, 1.9, 2.2, 2.6):
            for q in (70, 85):
                img = np.zeros((H, W, 3), np.uint8)
                img[:] = WATER
                dy = int(round(k * r))
                _player(img, 640, 400, r, LIGHT)          # derrière, dessinée d'abord
                _player(img, 640, 400 + dy, r, LIGHT)     # devant
                heads = _heads(_jpeg(img, q))
                assert len(heads) == 2, (r, k, q, heads)
                assert all(h['colour'] == 'cap_light' for h in heads)
                ys = sorted(h['y'] * H for h in heads)
                assert abs(ys[0] - 400) <= 3 and abs(ys[1] - (400 + dy)) <= 3, (r, k, q, ys)


def test_single_light_cap_with_face_stays_one_under_jpeg():
    for r in (6, 8, 10, 12):
        for q in (70, 85):
            img = np.zeros((H, W, 3), np.uint8)
            img[:] = WATER
            _player(img, 640, 400, r, LIGHT)
            heads = _heads(_jpeg(img, q))
            assert len(heads) == 1 and abs(heads[0]['y'] * H - 400) <= 4, (r, q, heads)


def test_elongated_light_streak_without_face_is_not_turned_into_caps():
    """Un reflet / une bande claire allongée sans visage reste rejetée, même après retrait du liseré."""
    img = np.zeros((H, W, 3), np.uint8)
    img[:] = WATER
    cv2.ellipse(img, (640, 400), (8, 18), 0, 0, 360, LIGHT, -1)
    cv2.ellipse(img, (300, 400), (8, 18), 0, 0, 360, LIGHT, -1)
    cv2.ellipse(img, (300, 430), (10, 8), 0, 0, 360, SKIN, -1)     # visage SOUS une bande claire allongée
    for q in (None, 70, 85):
        heads = _heads(img if q is None else _jpeg(img, q))
        assert not any(abs(h['x'] * W - 640) < 20 for h in heads), (q, heads)
        assert len([h for h in heads if abs(h['x'] * W - 300) < 20]) <= 1, (q, heads)
