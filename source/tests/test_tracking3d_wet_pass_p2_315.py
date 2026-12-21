"""P2-315 (banc P2-305 avec ballon, chaîne ``tracking3d.pipeline.run`` complète sous panoramique) : ballon retombé
sur l'eau puis ramassé.

Avant : un vol qui finit sur l'eau (P2-312 : sans receveuse) restait un « vol » sans suite, même quand une joueuse
ramasse le ballon juste à côté : la passe « mouillée » vers une coéquipière n'était pas une passe, et le ballon perdu
ramassé par une adversaire n'était pas une perte (banc : 5 pertes comptées sur 7)."""
import json

import numpy as np
from scipy.spatial.transform import Rotation as Rot

from tests import synthetic_autocalib_video as sv
from tests import synthetic_pool_video as players_mod
from tracking3d.autocalib import CameraTrack
from tracking3d.ball3d import Flight, classify_flights
from tracking3d.colors import CAP_COLORS
from tracking3d.config import ColorRange, Config

ORDER = [("B", 0), ("A", 2), ("B", 3), ("A", 5), ("B", 4), ("A", 1), ("B", 1), ("A", 4)]   # cf. sv.ball_trajectory


def _cfg():
    cfg = Config()
    cfg.team_a.cap = ColorRange(CAP_COLORS["bleu_fonce"])
    cfg.team_b.cap = ColorRange(CAP_COLORS["blanc"])
    return cfg


def test_full_pipeline_counts_ball_picked_up_from_the_water(tmp_path):
    from tracking3d.pipeline import run

    fps, duration = 10.0, 20.0
    gt = players_mod.trajectories(duration, fps)
    ball, _ = sv.ball_trajectory(gt, duration, fps)
    video = tmp_path / "match.mp4"
    sv.render(video, duration_s=duration, fps=fps, players=gt, ball=ball)
    ts = np.arange(0.0, duration + 0.01, 0.5)
    cams = [sv.camera_at(t, duration) for t in ts]
    track = CameraTrack(ts, np.array([Rot.from_matrix(c.R).as_rotvec() for c in cams]),
                        np.array([c.K[0, 0] for c in cams]), np.asarray(cams[0].center, float),
                        tuple(cams[0].image_size), {"erreur_deg": 0.1})
    res = run(video, track, tmp_path / "res", _cfg(), overlay=False, ocr=False, log=lambda *a: None)
    # identité vérité terrain de chaque joueuse suivie (trajectoire la plus proche)
    ident = {}
    for p in res["players"].values():
        tr = np.asarray(p["traj"], float)
        ok = np.isfinite(tr[:, 0])
        ident[p["label"]] = min(gt, key=lambda key: np.mean([np.hypot(tr[k, 0] - gt[key][k][1], tr[k, 1] - gt[key][k][2])
                                                             for k in np.flatnonzero(ok)]))
    ev = res["events"]
    assert len(ev) == 7
    for i, e in enumerate(ev):
        assert ident[e["de"]] == ORDER[i]
        if i < 6:
            assert ident[e["vers"]] == ORDER[i + 1]                              # avant : « vers » vide (2 vols)
        else:   # la vidéo finit ballon posé sur l'eau à 0,7 m d'une autre joueuse de la même équipe que la visée
            assert ident[e["vers"]][0] == ORDER[i + 1][0]
        assert e["type"] == "perte/interception"                                  # avant : « vol » (2 vols)
    assert [e["ramasse_sur_l_eau"] for e in ev] == [True, False, False, True, False, False, False]
    summary = json.loads((tmp_path / "res" / "resume.json").read_text(encoding="utf-8"))
    assert summary["nb_pertes"] == 7 and summary["nb_passes"] == 0 and summary["nb_tirs"] == 0   # avant : 5 pertes


def test_wet_pass_to_teammate_is_a_pass_and_shots_stay_shots():
    cfg = _cfg()
    L, W = cfg.pool.length, cfg.pool.width
    players = {0: {"team": "A", "cls": "A"}, 1: {"team": "A", "cls": "A"}, 2: {"team": "B", "cls": "B"}}
    gx = L if cfg.team_a.defends_left_goal else 0.0
    toward = 1.0 if gx > L / 2 else -1.0
    # passe dans l'eau au milieu du bassin, ramassée par une coéquipière
    wet = Flight(0, 10, np.array([L / 2, 5.0, 0.45]), np.array([0.0, 6.0, 4.5]), 0.5, 0, None)
    wet.extra["ramasse_par"] = 1
    # tir retombé dans l'eau devant le but, ramassé par une coéquipière (rebond) : reste un tir
    p0 = np.array([gx - toward * 6.0, W / 2, 0.45])
    shot = Flight(20, 26, p0, np.array([toward * 9.0, 0.0, 2.0]), 0.5, 0, None)
    shot.extra["ramasse_par"] = 1
    # vol sur l'eau que personne ne ramasse près du point d'arrivée : reste un « vol » sans receveuse
    lone = Flight(40, 50, np.array([L / 2, 5.0, 0.45]), np.array([0.0, 6.0, 4.5]), 0.5, 2, None)
    ev = classify_flights([wet, shot, lone], players, cfg, 10.0)
    assert (ev[0]["type"], ev[0]["vers"], ev[0]["ramasse_sur_l_eau"]) == ("passe", 1, True)
    assert (ev[1]["type"], ev[1]["vers"], ev[1]["ramasse_sur_l_eau"]) == ("tir", None, False)
    assert (ev[2]["type"], ev[2]["vers"], ev[2]["ramasse_sur_l_eau"]) == ("vol", None, False)
