"""P1-639 (banc synthétique, passage 361) : le bord clair sous un visage était détecté comme un 2e bonnet.

Mesuré sur `synthetic_pool_video` (6 + 6 joueuses, pas 0,5 s) : 7 images sur 48 avec 7 « joueuses » B, dont une
fantôme ~0,7 m devant une joueuse A → bloc B : profondeur 5,31 m (vérité 4,33), surface 30,9 m² (vérité 25,3),
« joueuses libres » 98 % (vérité 100 %)."""
import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")

from analytics import spatial
from analytics.pipeline import run
from analytics.pool import Pool
from services.local_object_tracking import _drop_chin_rims
from tests import synthetic_pool_video as sv

W, H = 1280, 720


def _head(u, v, bw, bh, colour="cap_dark"):
    return dict(kind="head", colour=colour, x=u / W, y=v / H,
                bbox=[(u - bw / 2) / W, (v - bh / 2) / H, (u + bw / 2) / W, (v + bh / 2) / H])


def test_small_rim_just_below_a_cap_is_dropped():
    cap, rim = _head(390, 600, 20, 21), _head(401, 616, 6, 6, "cap_light")
    assert _drop_chin_rims([rim, cap], W, H) == [cap]


def test_nearer_player_below_a_far_one_is_kept():
    """Une joueuse plus proche de la caméra (plus bas dans l'image) a un bonnet plus GRAND : elle reste comptée."""
    far, near = _head(400, 400, 12, 12), _head(404, 412, 18, 18, "cap_light")
    assert len(_drop_chin_rims([far, near], W, H)) == 2
    side = _head(440, 405, 6, 6)          # petit bonnet à côté (pas sous le visage) : gardé
    assert len(_drop_chin_rims([far, side], W, H)) == 2


@pytest.mark.parametrize("step", [0.2, 0.5])
def test_synthetic_match_counts_each_player_once_and_block_matches_truth(tmp_path, step):
    fps = 10
    video = tmp_path / "bassin.avi"
    gt = sv.render(video, duration_s=16.0, fps=fps)
    res = run(str(video), sv.calibration(), step_s=step)
    assert all(sum(p["team"] == T for p in f["players"]) <= 6 for f in res["frames"] for T in "AB")
    truth_frames = [{"t": f["t"], "players": [{"team": k[0], "x": v[int(round(f["t"] * fps))][1],
                                               "y": v[int(round(f["t"] * fps))][2]} for k, v in gt.items()]}
                    for f in res["frames"]]
    pool, att = Pool.for_category("femmes"), {"A": "droite", "B": "gauche"}
    est, tru = spatial.summarize_frames(res["frames"], pool, att), spatial.summarize_frames(truth_frames, pool, att)
    for T in "AB":
        for key in ("largeur", "profondeur", "surface"):
            assert est[T][key]["moy"] == pytest.approx(tru[T][key]["moy"], rel=0.05), (T, key)
        assert est[T]["libres_2m"] == pytest.approx(tru[T]["libres_2m"], abs=0.01)
