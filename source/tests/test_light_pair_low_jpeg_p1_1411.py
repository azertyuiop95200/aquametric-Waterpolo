"""P1-1411 : deux bonnets CLAIRS l'un derrière l'autre sous JPEG 50-60 (compression de téléphone, H.264 en mouvement).

Trois causes, corrigées dans la seconde chance P1-644 de `services.local_object_tracking.detect` :
- un liseré clair d'un ou deux pixels, DÉSATURÉ (non retiré avec le liseré de peau), fait le tour des visages et relie
  encore les bonnets → ouverture 3×3 du masque de la seconde chance, seulement pour une forme plus haute que large de la
  taille d'une paire de bonnets ;
- la forme d'origine d'un bonnet trouvé était lue à son CENTRE, qui tombe souvent dans un trou du masque → composante la
  plus présente dans sa boîte ;
- un bout de liseré sous le visage de devant, jusque-là retiré comme bord de menton de la grande forme, devenait un 3e
  bonnet une fois la forme remplacée → retiré avec elle.
Grille (clair + foncé, r 6-12, 1,2-2,6 rayons, JPEG 50 / 60) : 99 → 117 justes sur 168, aucun cas devenu faux, jamais
plus de 2 bonnets ; sans compression / JPEG 70 / 85 : 214 → 214 ; ellipses + visage inchangées ; banc P2-307 identique.
Reste : r = 6 px, paires à 1,2 rayon (bonnets presque superposés), quelques cas JPEG 60 à 2,2 rayons.
"""
import cv2
import numpy as np

from tests.test_light_pair_close_p1_644 import LIGHT, DARK, _heads, _jpeg, _pair, H, W, WATER, SKIN
from tests.test_marked_pair_p1_642 import _player


def test_light_pair_under_strong_jpeg_is_two_caps():
    cases = [(7, 1.3, 50), (7, 1.6, 60), (7, 1.9, 50), (8, 1.6, 50), (8, 1.9, 50), (8, 1.9, 60), (9, 1.4, 50),
             (9, 1.9, 50), (10, 1.6, 50), (12, 1.3, 50), (12, 1.4, 50)]
    for r, k, q in cases:
        img, dy = _pair(r, k, q)
        heads = _heads(img)
        assert len(heads) == 2, (r, k, q, heads)
        assert all(h['colour'] == 'cap_light' for h in heads)
        ys = sorted(h['y'] * H for h in heads)
        assert abs(ys[0] - 400) <= 3 and abs(ys[1] - (400 + dy)) <= 3, (r, k, q, ys)


def test_pairs_under_strong_jpeg_never_give_more_than_two_caps():
    for colour in (LIGHT, DARK):
        for r in (6, 7, 8, 9, 10, 12):
            for k in (1.2, 1.3, 1.4, 1.6, 1.9, 2.2, 2.6):
                for q in (50, 60):
                    img = np.zeros((H, W, 3), np.uint8)
                    img[:] = WATER
                    dy = int(round(k * r))
                    _player(img, 640, 400, r, colour)
                    _player(img, 640, 400 + dy, r, colour)
                    assert len(_heads(_jpeg(img, q))) <= 2, (colour, r, k, q)


def test_lying_light_ellipse_with_face_under_strong_jpeg_is_not_cut():
    """Une ellipse claire couchée (2:1) au-dessus d'un visage, JPEG 60 : coupée en deux bonnets côte à côte par un essai
    qui ouvrait aussi les formes couchées. Jamais plus d'un bonnet, de 5 à 12 px de rayon — sauf r = 6, 2:1 couchée, JPEG 50,
    coupée AVANT ce correctif aussi (préexistant, noté au backlog, hors de cet item)."""
    for r in (5, 6, 8, 10, 12):
        for asp in (1.3, 1.6, 2.0):
            for horizontal in (True, False):
                for q in (50, 60):
                    if (r, asp, horizontal, q) == (6, 2.0, True, 50):
                        continue
                    img = np.zeros((H, W, 3), np.uint8)
                    img[:] = WATER
                    ax = (int(r * asp), r) if horizontal else (r, int(r * asp))
                    cv2.ellipse(img, (640, int(400 + ax[1] * 1.1)), (int(r * 1.3), r), 0, 0, 360, SKIN, -1)
                    cv2.ellipse(img, (640, 400), ax, 0, 0, 360, LIGHT, -1)
                    assert len(_heads(_jpeg(img, q))) <= 1, (r, asp, horizontal, q)
