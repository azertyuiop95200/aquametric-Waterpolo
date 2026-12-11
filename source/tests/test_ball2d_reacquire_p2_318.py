"""P2-318 : ballon revu ailleurs (sorti du champ, caché, passe non détectée).

``track_ball_2d`` rejetait tout candidat hors de la fenêtre de prédiction pendant 5 images : un ballon réapparu
ailleurs et revu à la même place image après image restait « absent » 0,2–0,5 s (possession et vols de la page 3D
amputés). Revu 3 images de suite au même endroit, il est repris et les 2 images précédentes sont remplies ; un faux
candidat isolé ou qui saute d'un endroit à l'autre reste ignoré."""
from types import SimpleNamespace as C

import numpy as np

from tracking3d.ball3d import track_ball_2d


def _c(u, v, score=0.9):
    return C(u=float(u), v=float(v), r_px=6.0, score=score)


def test_ball_seen_elsewhere_three_frames_in_a_row_is_reacquired_with_backfill():
    dets = [[_c(100 + 5 * f, 300)] for f in range(10)]          # ballon tenu / mené
    dets += [[] for _ in range(3)]                               # sorti du champ
    dets += [[_c(900 + f, 500)] for f in range(10)]              # revu ailleurs, tenu
    out = track_ball_2d(dets, 25.0)
    assert np.isfinite(out[13:, 0]).all()
    assert abs(out[13, 0] - 900) < 1 and abs(out[13, 1] - 500) < 1


def test_isolated_or_jumping_false_candidates_are_still_ignored():
    dets = []
    for f in range(20):
        cands = [_c(100 + 5 * f, 300)]
        if f in (5, 6, 7):                                       # faux candidat qui saute à chaque image
            cands = [_c(100 + 5 * f, 300, 0.5)] if f == 6 else []
            cands.append(_c(600 + 200 * (f - 5), 100, 0.95))
        dets.append(cands)
    out = track_ball_2d(dets, 25.0)
    assert np.isfinite(out[:, 0]).sum() >= 18
    assert (np.abs(out[np.isfinite(out[:, 0]), 1] - 300) < 1).all()
