"""P1-644 (suite, passage 524) : deux bonnets CLAIRS presque superposés (1,2 à 1,4 rayon d'écart dans l'image), JPEG 70-85.

Trois causes, corrigées dans `services.local_object_tracking.detect` :
- la forme claire mesurait 1,28 fois sa largeur : sous le seuil d'allongement (1,3) de la seconde chance P1-644, jamais
  retraitée → seconde chance ouverte dès 1,2 (elle ne remplace toujours la forme que si DEUX bonnets y sont trouvés) ;
- liseré retiré, le bonnet de devant perd ses bords (posé sur le visage de celle de derrière) : le col entre les deux
  sommets de la carte de distance n'est plus qu'à 0,98 × le petit sommet (seuil 0,9) → dans la seconde chance seulement,
  et pour une forme PLUS HAUTE QUE LARGE (deux joueuses l'une derrière l'autre dans la profondeur), un col à 0,99 suffit
  (une ellipse n'a qu'un sommet ; les ellipses couchées restent au seuil 0,9 : sinon une ellipse claire 2:1 était coupée) ;
- le bonnet de devant, rétréci, était pris pour le liseré du menton (P1-639 : « plus petit et juste sous un bonnet ») et
  retiré → deux morceaux d'une même forme coupée ne se retirent plus l'un l'autre.
Reste (non atteint) : r = 8 px, 1,3 rayon, JPEG 70 (un seul bonnet) ; r = 6 px (P1-643).
"""
import cv2
import numpy as np

from services.local_object_tracking import detect
from tests.test_marked_pair_p1_642 import WATER, H, W, SKIN, _player

LIGHT = (240, 240, 240)
DARK = (35, 20, 10)


def _jpeg(img, q):
    if q is None:
        return img
    ok, enc = cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, q])
    assert ok
    return cv2.imdecode(enc, 1)


def _heads(img):
    return [d for d in detect(img) if d['kind'] == 'head']


def _pair(r, k, q):
    img = np.zeros((H, W, 3), np.uint8)
    img[:] = WATER
    dy = int(round(k * r))
    _player(img, 640, 400, r, LIGHT)          # derrière, dessinée d'abord
    _player(img, 640, 400 + dy, r, LIGHT)     # devant
    return _jpeg(img, q), dy


def test_nearly_stacked_light_pair_is_two_caps():
    cases = [(7, 1.3, 70), (7, 1.3, 85), (8, 1.4, 70), (9, 1.2, 85), (9, 1.3, 70), (10, 1.2, None), (10, 1.2, 85),
             (10, 1.3, 70), (10, 1.3, 85), (10, 1.4, 70), (12, 1.2, 85)]
    for r, k, q in cases:
        img, dy = _pair(r, k, q)
        heads = _heads(img)
        assert len(heads) == 2, (r, k, q, heads)
        assert all(h['colour'] == 'cap_light' for h in heads)
        ys = sorted(h['y'] * H for h in heads)
        assert abs(ys[0] - 400) <= 3 and abs(ys[1] - (400 + dy)) <= 3, (r, k, q, ys)


def test_light_pairs_never_give_more_than_two_caps():
    for r in (6, 8, 10, 12):
        for k in (1.2, 1.3, 1.4, 1.6, 2.2):
            for q in (None, 70, 85):
                img, _ = _pair(r, k, q)
                assert len(_heads(img)) <= 2, (r, k, q)


def test_lying_and_standing_ellipses_with_face_stay_one_cap():
    """Une ellipse claire (bonnet vu de biais, reflet) au-dessus d'un visage ne devient jamais deux bonnets, couchée
    (2:1, cas coupé à tort par un premier essai) ou debout, compressée ou non."""
    for r in (5, 6, 8, 10, 12):
        for asp in (1.3, 1.6, 2.0):
            for horizontal in (True, False):
                for q in (None, 70, 85):
                    img = np.zeros((H, W, 3), np.uint8)
                    img[:] = WATER
                    ax = (int(r * asp), r) if horizontal else (r, int(r * asp))
                    cv2.ellipse(img, (640, int(400 + ax[1] * 1.1)), (int(r * 1.3), r), 0, 0, 360, SKIN, -1)
                    cv2.ellipse(img, (640, 400), ax, 0, 0, 360, LIGHT, -1)
                    assert len(_heads(_jpeg(img, q))) <= 1, (r, asp, horizontal, q)


def test_chin_rim_under_single_light_cap_still_dropped():
    """P1-639 inchangé : un bonnet clair seul, visage dessous, reste UN bonnet (le liseré du menton n'est pas une tête)."""
    for r in (6, 8, 10, 12, 14):
        for q in (None, 70, 85):
            img = np.zeros((H, W, 3), np.uint8)
            img[:] = WATER
            _player(img, 640, 400, r, LIGHT)
            heads = _heads(_jpeg(img, q))
            assert len(heads) == 1 and abs(heads[0]['y'] * H - 400) <= 4, (r, q, heads)
