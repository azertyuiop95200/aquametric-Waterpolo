"""P1-342 (+ banc P2-305) : chaîne réelle de la page Suivi vidéo, calibration automatique puis suivi, sur vidéo
synthétique à vérité connue (caméra qui panoramique, joueuses)."""
import numpy as np

from analytics.pool import Pool
from services.tracking_setup import auto_points
from tests import synthetic_autocalib_video as sv


def test_full_chain_auto_calibration_then_tracking_under_panning(tmp_path):
    """Chaîne réelle de la page Suivi (P0-10) sans aucune simulation : calibration automatique, puis
    ``analytics.pipeline.run`` sous panoramique avec la correction de hauteur de tête par défaut.

    P1-342 : la couleur du bonnet était lue sur une zone fixe de 6 px, plus large qu'un bonnet lointain : 13 % des
    joueuses vues étaient mises dans la mauvaise équipe (séparation des couleurs 6 au lieu de 21)."""
    from analytics.head_height import DEFAULT_HEAD_HEIGHT_M
    from analytics.pipeline import run
    from tests import synthetic_pool_video as players

    fps, duration = 5.0, 30.0
    gt = players.trajectories(duration, fps)
    video = tmp_path / "match.mp4"
    sv.render(video, duration_s=duration, fps=fps, players=gt)
    pool = Pool.for_category("Women")
    key_s, points, _ = auto_points(video, pool, 0.0, None, duration)
    res = run(str(video), {"categorie": "femmes", "image_cle_s": key_s, "points": points,
                           "attaque": {"A": "droite", "B": "gauche"}, "hauteur_tete_m": DEFAULT_HEAD_HEIGHT_M},
              step_s=0.4)
    errors, team_ok = [], []
    for frame in res["frames"]:
        truth = [(k[0], v[int(round(frame["t"] * fps))][1], v[int(round(frame["t"] * fps))][2]) for k, v in gt.items()]
        for p in frame["players"]:
            d, j = min((float(np.hypot(p["x"] - x, p["y"] - y)), j) for j, (_, x, y) in enumerate(truth))
            errors.append(d)
            team_ok.append(truth[j][0] == p["team"])
    assert res["quality"]["images_perdues"] == 0 and len(errors) >= 800  # P2-307 : 900 (382 avant)
    assert np.median(errors) < 0.35 and np.percentile(errors, 90) < 0.5  # mesuré 0,22 / 0,32 m avec les lointaines (P2-307) ; 0,21 / 0,28 sans
    assert np.mean(team_ok) >= 0.95                                       # mesuré 0,99 (0,87 avant P1-342)
    assert res["quality"]["moy_joueuses_par_image"] >= 11.5                  # P2-307 : 12,0 (5,1 avant : bonnets lointains rejetés)
