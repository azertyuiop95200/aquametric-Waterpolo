"""P1-521 : franges de compression (blocs de chrominance 2×2 du H.264) prises pour un ballon rose.

Avant : une vidéo réencodée en H.264 (toute vidéo réelle, et l'import qui convertit les codecs non lisibles, P2-413)
faisait apparaître des dizaines de taches « rose » de 1 à 4 pixels au bord des objets rouges ; le ballon jaune bien
visible était alors remplacé par « rose » (égalité ou victoire du rose selon la version de ffmpeg) et le suivi du
ballon cherchait la mauvaise couleur."""
import shutil

import cv2
import numpy as np
import pytest

from services.media import ffmpeg_executable
from tracking3d.autocolors import BALL_MIN_AREA, infer_colors, score_frame
from tracking3d.colors import BALL_COLORS, CAP_COLORS


def _pool_frame():
    hsv = np.zeros((540, 960, 3), np.uint8)
    hsv[:] = (90, 200, 180)                                  # eau
    return hsv


def _bgr(hsv):
    return cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)


def test_compression_specks_are_not_a_ball_but_a_real_ball_is():
    hsv = _pool_frame()
    for i in range(12):                                     # 12 franges roses de 2×2 pixels
        x, y = 100 + 60 * i, 300
        hsv[y:y + 2, x:x + 2] = (160, 120, 140)
    _caps, balls = score_frame(_bgr(hsv), CAP_COLORS, BALL_COLORS)
    assert balls["rose"] == 0
    hsv[200:205, 400:405] = (25, 220, 230)                  # ballon jaune de 5×5 pixels
    hsv[200:204, 600:604] = (160, 200, 200)                 # ballon rose de 4×4 pixels (16 px² ≥ seuil)
    _caps, balls = score_frame(_bgr(hsv), CAP_COLORS, BALL_COLORS)
    assert balls["jaune"] == 1 and balls["rose"] == 1
    assert 4 < BALL_MIN_AREA <= 16


@pytest.mark.skipif(not ffmpeg_executable(), reason="ffmpeg absent")
def test_yellow_ball_kept_after_h264_reencoding(tmp_path):
    from services.video_convert import convert_to_mp4
    from tests.test_tracking3d_v1 import _synth
    out = _synth(tmp_path, seconds=3)
    copy = tmp_path / "copie.mp4"
    shutil.copy(out / "video.mp4", copy)
    target, method = convert_to_mp4(copy)                   # vidéo synthétique MPEG-4 partie 2 → H.264
    assert method == "reencode"
    for video in (out / "video.mp4", target):
        res = infer_colors(video, CAP_COLORS, BALL_COLORS, 0.0, None)
        assert res["ball_color"] == "jaune", res["ball_scores"]
        assert res["ball_scores"]["jaune"] > 2 * max(1, res["ball_scores"]["rose"])
        assert {res["team_a_color"], res["team_b_color"]} == {"blanc", "bleu"}
