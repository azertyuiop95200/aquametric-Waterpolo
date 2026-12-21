"""Pipeline de suivi (vidéo -> mètres -> pistes -> distances) mesuré sur une vidéo SYNTHÉTIQUE à vérité connue.

Garde-fou de non-régression : la chaîne ne doit pas créer d'erreur systématique (calibration, compensation de
caméra, attribution d'équipe, liaison des pistes, lissage). Ce n'est pas une mesure de précision sur un vrai match.
"""
import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")

from analytics import spatial
from analytics.pipeline import drop_static_tracks, link_tracks, run
from tests import synthetic_pool_video as sv


def _evaluate(res, gt, fps):
    errors, team_ok, missed = [], [], 0
    for frame in res["frames"]:
        i = int(round(frame["t"] * fps))
        truth = [(k[0], v[i][1], v[i][2]) for k, v in gt.items()]
        seen = set()
        for p in frame["players"]:
            d, j = min((np.hypot(p["x"] - x, p["y"] - y), j) for j, (_, x, y) in enumerate(truth))
            errors.append(d); team_ok.append(truth[j][0] == p["team"]); seen.add(j)
        missed += len(truth) - len(seen)
    return np.array(errors), float(np.mean(team_ok)), missed


@pytest.mark.parametrize("pan", [0.0, 15.0])
def test_synthetic_match_positions_teams_tracks_and_distances(tmp_path, pan):
    fps, duration = 10, 8.0
    video = tmp_path / "bassin.avi"
    gt = sv.render(video, duration_s=duration, fps=fps, pan_px_per_s=pan)
    res = run(str(video), sv.calibration(), step_s=0.2)
    errors, team_acc, missed = _evaluate(res, gt, fps)
    expected = len(gt) * len(res["frames"])
    assert res["quality"]["images_perdues"] == 0
    assert missed <= 0.1 * expected                       # ≥ 90 % des joueuses vues
    assert np.median(errors) < 0.2 and team_acc >= 0.95   # positions en mètres et équipes justes
    long_tracks = [t for t in res["tracks"].values() if len(t["points"]) >= 0.8 * len(res["frames"])]
    assert len(long_tracks) >= 10                         # pistes continues malgré de courtes absences
    physics = spatial.track_physics({i: t for i, t in enumerate(long_tracks)})
    real = sorted(sv.ground_truth_distance(v[::2]) for v in gt.values())
    estimated = sorted(p["distance_m"] for p in physics.values())
    # Chaque distance estimée d'une piste longue est proche d'une distance réelle (± 15 %).
    assert all(min(abs(e - r) / r for r in real) <= 0.15 for e in estimated)


def test_smoothing_keeps_track_ends_in_place():
    """Le lissage ne tire plus les extrémités vers (0, 0) : une piste immobile parcourt 0 m."""
    pts = [(i * 0.2, 12.0, 8.0) for i in range(10)]
    phys = spatial.track_physics({1: {"team": "A", "points": pts}})[1]
    assert phys["distance_m"] == pytest.approx(0.0) and phys["rejets"] == 0


def test_link_tracks_bridges_short_gaps_and_keeps_teams_apart():
    frames = [{"t": 0.0, "players": [{"team": "A", "x": 5.0, "y": 5.0}, {"team": "B", "x": 5.3, "y": 5.0}]},
              {"t": 0.2, "players": [{"team": "B", "x": 5.3, "y": 5.1}]},                       # A masquée
              {"t": 0.4, "players": [{"team": "A", "x": 5.2, "y": 5.0}, {"team": "B", "x": 5.3, "y": 5.2}]},
              {"t": 2.0, "players": [{"team": "A", "x": 5.2, "y": 5.0}]}]                       # absence trop longue
    tracks = link_tracks(frames)
    assert sorted(len(t["points"]) for t in tracks.values()) == [1, 2, 3]
    assert {t["team"] for t in tracks.values() if len(t["points"]) == 3} == {"B"}


def test_link_tracks_tolerates_one_missed_image_at_half_second_step():
    """P1-106 : au pas de 0,5 s (page Suivi), une image manquée (écart 1,0 s) ne coupe plus la piste ; une absence de
    2 images (1,5 s) la coupe toujours."""
    xs = {0.0: 5.0, 0.5: 5.4, 1.5: 6.2, 2.0: 6.6, 3.5: 7.8}       # 1,0 absente ; 2,5 et 3,0 absentes
    frames = [{"t": t, "players": [{"team": "A", "x": x, "y": 8.0}]} for t, x in xs.items()]
    tracks = link_tracks(frames)
    assert sorted(len(t["points"]) for t in tracks.values()) == [1, 4]
    assert sorted(len(t["points"]) for t in link_tracks(frames, step_s=0.5).values()) == [1, 4]


def test_static_objects_are_removed():
    frames = [{"t": i * 0.5, "players": [{"team": "A", "x": 3.0, "y": 19.9}, {"team": "B", "x": 10 + 0.3 * i, "y": 8.0}]}
              for i in range(14)]
    frames2, tracks, removed = drop_static_tracks(frames, link_tracks(frames))
    assert removed == 1 and len(tracks) == 1
    assert all(len(f["players"]) == 1 and f["players"][0]["team"] == "B" for f in frames2)


def test_goalkeeper_flag_requires_being_in_front_of_the_goal():
    """P1-108 : près de la ligne de but ET devant le but = gardienne ; dans le coin (aile) = joueuse de champ."""
    from analytics.pipeline import is_goalkeeper_position
    from analytics.pool import Pool
    pool = Pool(25.0, 20.0)
    assert is_goalkeeper_position(pool, 0.8, 10.5) and is_goalkeeper_position(pool, 24.3, 8.0)
    assert not is_goalkeeper_position(pool, 0.8, 2.0)      # coin, bord proche
    assert not is_goalkeeper_position(pool, 24.5, 18.0)    # coin, bord opposé
    assert not is_goalkeeper_position(pool, 3.0, 10.0)     # devant le but mais à 3 m
