"""P1-635 : longueur de terrain réglée contrôlée par la calibration automatique.

Une longueur fausse (30 m réglés pour un bassin de 25 m) déplaçait la caméra retrouvée de
~6 m (banc synthétique : y = -15 m au lieu de -9 m, hauteur 8,4 m au lieu de 7 m) et faussait positions, distances,
cartes et zones, alors que l'écart de calibration affiché restait petit (0,11 m) : rien ne le signalait. La ligne
d'eau du bord opposé (repères 0 / 2 / 5 m de chaque côté) s'ajuste nettement mieux à la bonne longueur ; la longueur
suspecte est SIGNALÉE (suivi, rapport statistique), jamais appliquée à la place de l'utilisateur."""
import numpy as np

from tests.test_tracking3d_v1 import web  # noqa: F401  (fixture)

from services.tracking_setup import pool_length_note
from tracking3d import autocalib


def _fake(errs):
    """solve(near, length=L) -> (M, C, zone, erreurs en degrés) avec une erreur fixée par longueur."""
    def solve(near, length=None):
        e = errs.get(length)
        return None if e is None else (None, None, 5.0, np.array([e, e]))
    return solve


def test_other_length_fitting_much_better_is_flagged():
    errs = {30.0: 0.24, 20.0: 0.71, 25.0: 0.04, 33.0: 0.34}
    out = autocalib._length_check(_fake(errs), _fake(errs)(None, 30.0), 30.0)
    assert out["longueur_suspecte_m"] == 25.0
    assert out["longueur_controle"]["reglee_m"] == 30.0
    assert out["longueur_controle"]["erreur_deg_par_longueur"][25.0] == 0.04


def test_right_length_or_small_gain_is_not_flagged():
    errs = {25.0: 0.04, 20.0: 0.71, 30.0: 0.24, 33.0: 0.34}
    assert "longueur_suspecte_m" not in autocalib._length_check(_fake(errs), _fake(errs)(None, 25.0), 25.0)
    # gain trop faible (bruit d'un vrai match) : pas d'alerte
    errs = {30.0: 0.10, 20.0: 0.5, 25.0: 0.04, 33.0: 0.3}
    assert "longueur_suspecte_m" not in autocalib._length_check(_fake(errs), _fake(errs)(None, 30.0), 30.0)
    # rien de mesurable : rien d'inventé
    assert autocalib._length_check(_fake({}), None, 30.0) == {}


def test_failing_alternative_never_breaks_calibration():
    def solve(near, length=None):
        if length != 30.0:
            raise RuntimeError("boom")
        return (None, None, 5.0, np.array([0.2]))
    out = autocalib._length_check(solve, solve(None, 30.0), 30.0)
    assert out["longueur_controle"]["erreur_deg_par_longueur"] == {30.0: 0.2} and "longueur_suspecte_m" not in out


def test_piecewise_track_needs_a_majority_of_windows():
    def piece(t0, sus):
        tr = autocalib.CameraTrack(np.array([t0, t0 + 1.0]), np.zeros((2, 3)), np.array([1000.0, 1000.0]),
                                   np.array([12.5, -9.0, 7.0]), (1280, 720), {"erreur_m_approx": 0.1})
        tr.quality["longueur_controle"] = {"reglee_m": 30.0}
        if sus:
            tr.quality["longueur_suspecte_m"] = sus
        return tr
    assert autocalib.PiecewiseTrack([piece(0, 25.0), piece(2, 25.0), piece(4, None)]).quality["longueur_suspecte_m"] == 25.0
    assert "longueur_suspecte_m" not in autocalib.PiecewiseTrack([piece(0, 25.0), piece(2, None)]).quality


def test_pool_length_note_single_and_parts():
    note = pool_length_note({"longueur_suspecte_m": 25.0}, 30.0)
    assert note and "25 m" in note and "30 m réglés" in note and "Coder le match" in note and "relancez le suivi" in note
    assert pool_length_note({}, 30.0) is None and pool_length_note(None, 25.0) is None
    assert pool_length_note({"longueur_suspecte_m": 25.0}, 25.0) is None
    parts = {"parties": [{"longueur_suspecte_m": 25.0}, {"longueur_suspecte_m": 25.0}, {"longueur_suspecte_m": None}]}
    assert "25 m" in pool_length_note(parts, 30.0)
    parts = {"parties": [{"longueur_suspecte_m": 25.0}, {"longueur_suspecte_m": None}]}
    assert pool_length_note(parts, 30.0) is None


def test_synthetic_pool_25m_read_as_30m_is_flagged(tmp_path):
    """Bout en bout, sans simulation : bassin synthétique de 25 m, terrain réglé à 30 m."""
    from analytics.pool import Pool
    from services.tracking_setup import auto_points
    from tests import synthetic_autocalib_video as sv
    video = tmp_path / "bassin.mp4"
    sv.render(video, duration_s=30.0, fps=5.0)
    _, _, q_men = auto_points(video, Pool(30.0, 20.0), 0.0, None, 30.0)
    assert q_men.get("longueur_suspecte_m") == 25.0, q_men.get("longueur_controle")
    _, _, q_women = auto_points(video, Pool(25.0, 20.0), 0.0, None, 30.0)
    assert "longueur_suspecte_m" not in q_women, q_women.get("longueur_controle")


def test_tracking3d_note_names_its_own_settings():
    from services.tracking_setup import POOL_LENGTH_FIX_T3D
    note = pool_length_note({"longueur_suspecte_m": 25.0, "longueur_controle": {}}, 30.0, POOL_LENGTH_FIX_T3D)
    assert "réglages de l'analyse Tracking 3D" in note and "Coder le match" not in note


def test_tracking3d_job_reports_suspect_length(web, tmp_path, monkeypatch):
    """Tâche Tracking 3D de bout en bout (calibration simulée qui signale 25 m, bassin réglé à 30 m) : l'avertissement
    suit « Analyse terminée » ; rien n'est signalé quand la longueur réglée est la bonne."""
    import json as _json

    import tracking3d.autocalib as ac
    from scipy.spatial.transform import Rotation as Rot

    from tests.test_tracking3d_v1 import _synth
    from tracking3d.camera import calibrate_from_points
    client, _ = web
    out = _synth(tmp_path, seconds=3)
    pts = _json.loads((out / "calib_points.json").read_text())
    cam = calibrate_from_points(np.array(pts["image_points"], float), np.array(pts["pool_points"], float), (960, 540))

    def fake(video, start_s=0.0, end_s=None, length=25.0, width=20.0, progress=None, **kw):
        rv = Rot.from_matrix(cam.R).as_rotvec()
        q = {"methode": "automatique (test)", "erreur_deg": 0.1, "erreur_m_approx": 0.1}
        if length != 25.0:
            q["longueur_suspecte_m"] = 25.0
        return ac.CameraTrack(np.array([start_s, end_s or 60.0]), np.array([rv, rv]), np.array([cam.K[0, 0]] * 2),
                              np.asarray(cam.center, float), (960, 540), q)
    monkeypatch.setattr(ac, "auto_calibrate_long", fake)
    monkeypatch.setenv("AQUAMETRIC_CALIB_CHECK", "0")
    client.post("/test-login/1")
    messages = {}
    for length in (30, 25):
        r = client.post("/tracking-3d/upload", data={"title": f"L{length}"},
                        files={"video": ("q1.mp4", (out / "video.mp4").read_bytes(), "video/mp4")},
                        follow_redirects=False)
        job_id = int(r.headers["location"].split("/")[3])
        assert client.post(f"/tracking-3d/jobs/{job_id}/start", json={"start_s": 0, "end_s": 3, "ocr": False,
                                                                      "overlay": False,
                                                                      "pool_length": length}).status_code == 200
        st = client.get(f"/tracking-3d/jobs/{job_id}/status").json()
        assert st["status"] == "done", st
        messages[length] = st["message"]
    assert messages[30].startswith("Analyse terminée") and "Longueur du terrain à vérifier" in messages[30]
    assert "25 m qu'aux 30 m réglés" in messages[30] and "réglages de l'analyse Tracking 3D" in messages[30]
    assert "Longueur du terrain" not in messages[25]
