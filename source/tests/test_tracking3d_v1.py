"""Tracking 3D : moteur (calibration, balistique, pipeline) et parcours web complet."""
import json
from types import SimpleNamespace

import numpy as np
import pytest

from tracking3d.ball3d import fit_flight, simulate
from tracking3d.camera import calibrate_from_points
from tracking3d.config import Config
from tracking3d.pipeline import run
from tracking3d.synthetic import generate, look_at


def _synth(tmp_path, seconds=8):
    out = tmp_path / "synth"
    generate(SimpleNamespace(out=str(out), seconds=seconds, fps=25, width=960, height=540, focal=615,
                             cam=[12.5, -13.0, 9.0], target=[12.5, 9.5, 0.0], seed=3))
    return out


def _fake_autocalib(monkeypatch, out, calls=None):
    """Calibration automatique simulée : la caméra synthétique, rendue sous forme de trajectoire
    (même interface que tracking3d.autocalib), sans aucun repère cliqué côté utilisatrice."""
    import tracking3d.autocalib as ac
    from scipy.spatial.transform import Rotation as Rot
    pts = json.loads((out / "calib_points.json").read_text())
    cam = calibrate_from_points(np.array(pts["image_points"], float), np.array(pts["pool_points"], float), (960, 540))

    def fake(video, start_s=0.0, end_s=None, length=25.0, width=20.0, progress=None, **kw):
        if calls is not None:
            calls.append((start_s, end_s, length, width))
        if progress:
            progress(50, "Calibration automatique")
        rv = Rot.from_matrix(cam.R).as_rotvec()
        return ac.CameraTrack(np.array([start_s, end_s or 60.0]), np.array([rv, rv]),
                              np.array([cam.K[0, 0]] * 2), np.asarray(cam.center, float), (960, 540),
                              {"methode": "automatique (test)", "erreur_deg": 0.1, "erreur_m_approx": 0.1})
    monkeypatch.setattr(ac, "auto_calibrate_long", fake)


def test_calibration_recovers_camera():
    cam = look_at([12.5, -13, 9], [12.5, 9.5, 0], 820, (1280, 720))
    pool = np.array([[0, 0], [25, 0], [25, 20], [0, 20], [2, 0], [23, 0], [5, 20], [20, 20], [12.5, 0], [12.5, 20]], float)
    img = cam.project(np.c_[pool, np.zeros(len(pool))]) + np.random.default_rng(0).normal(0, 0.8, (len(pool), 2))
    est = calibrate_from_points(img, pool, (1280, 720))
    assert abs(est.K[0, 0] - 820) / 820 < 0.03
    assert np.linalg.norm(est.center - cam.center) < 0.5
    assert est.reproj_error_px < 2


def test_calibration_rejects_collinear_points():
    with pytest.raises(RuntimeError):
        calibrate_from_points([[100, 200], [300, 200], [500, 200], [700, 200]],
                              [[0, 20], [5, 20], [10, 20], [15, 20]], (1280, 720))


def test_ballistic_flight_height_and_speed():
    cam = look_at([12.5, -13, 9], [12.5, 9.5, 0], 820, (1280, 720))
    p0, v0 = np.array([8.0, 6.0, 0.45]), np.array([9.0, 3.0, 5.0])
    frames = np.arange(0, 26)
    P = simulate(p0, v0, frames / 25)
    uv = cam.project(P) + np.random.default_rng(1).normal(0, 0.7, (len(P), 2))
    p_est, v_est, rms = fit_flight(cam, frames, uv, 25)
    est = simulate(p_est, v_est, frames / 25)
    assert abs(est[:, 2].max() - P[:, 2].max()) < 0.15
    assert abs(np.linalg.norm(v_est) - np.linalg.norm(v0)) * 3.6 < 3.0
    assert rms < 2


def test_pipeline_end_to_end_on_synthetic_clip(tmp_path):
    out = _synth(tmp_path)
    pts = json.loads((out / "calib_points.json").read_text())
    cam = calibrate_from_points(pts["image_points"], pts["pool_points"], tuple(pts["image_size"]))
    seen = []
    res = run(out / "video.mp4", cam, tmp_path / "res", Config(), overlay=False, ocr=False,
              log=lambda *a: None, progress=lambda p, m: seen.append(p))
    truth = json.loads((out / "verite.json").read_text())
    n_true = sum(1 for p in truth["players"].values() if any(p["present"]))
    assert abs(len(res["players"]) - n_true) <= 3
    assert seen[-1] == 100
    for name in ("joueuses.csv", "evenements.csv", "trajectoires.csv", "ballon.csv", "resume.json",
                 "scene3d.json", "cartes_chaleur.png"):
        assert (tmp_path / "res" / name).exists(), name
    scene = json.loads((tmp_path / "res" / "scene3d.json").read_text())
    assert scene["frames"] and scene["stats"]
    assert json.loads((tmp_path / "res" / "resume.json").read_text())["cote_attaque"].startswith("constant")  # P1-97
    # le ballon tenu est reconstruit près de la vérité
    B = np.array(truth["ball"]); st = np.array(truth["state"])
    m = (st == "tenu") & np.isfinite(res["ball3d"][:, 0])
    err = np.linalg.norm(res["ball3d"][m] - B[m], axis=1)
    assert np.median(err) < 0.5


# ---------------------------------------------------------------- parcours web
@pytest.fixture
def web(tmp_path, monkeypatch):
    from fastapi import FastAPI, Request
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session, sessionmaker
    from sqlalchemy.pool import StaticPool
    from starlette.middleware.sessions import SessionMiddleware
    from db import Base, get_db
    from models import User
    import tracking3d_routes as tr

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, future=True)
    monkeypatch.setattr(tr, "UPLOAD_ROOT", tmp_path / "uploads")
    monkeypatch.setattr(tr, "SESSION_FACTORY", factory)
    monkeypatch.setattr(tr, "RUN_SYNC", True)
    app = FastAPI()
    app.add_middleware(SessionMiddleware, secret_key="test-only")
    app.include_router(tr.router)

    def database():
        with Session(engine) as db:
            yield db
    app.dependency_overrides[get_db] = database

    @app.post("/test-login/{uid}")
    def login(uid: int, request: Request):
        request.session["user_id"] = uid
        return {}
    with Session(engine) as db:
        db.add_all([User(id=i, email=f"{i}@example.com", password_hash="unused") for i in (1, 2)])
        db.commit()
    client = TestClient(app)
    yield client, tmp_path
    engine.dispose()


def test_web_flow_upload_calibrate_analyse_report(web, tmp_path, monkeypatch):
    client, _ = web
    out = _synth(tmp_path, seconds=6)
    assert client.get("/tracking-3d").status_code == 200
    assert client.post("/tracking-3d/upload", files={"video": ("q1.mp4", b"x", "video/mp4")}).status_code == 401
    client.post("/test-login/1")
    r = client.post("/tracking-3d/upload", data={"title": "Test"},
                    files={"video": ("q1.mp4", (out / "video.mp4").read_bytes(), "video/mp4")}, follow_redirects=False)
    assert r.status_code == 303
    page = r.headers["location"]
    job_id = int(page.split("/")[3])
    html = client.get(page)
    assert html.status_code == 200 and "t3d-calib" in html.text
    assert client.get(f"/tracking-3d/jobs/{job_id}/files/frame.jpg").status_code == 200

    # aucune mesure manuelle : plus de route de repères cliqués, ni de clic dans la page
    assert client.post(f"/tracking-3d/jobs/{job_id}/calibration", json={"points": []}).status_code in (404, 405)
    assert "t3d-overlay" not in html.text and "t3d-points" not in html.text
    calls = []
    _fake_autocalib(monkeypatch, out, calls)

    bad = client.post(f"/tracking-3d/jobs/{job_id}/start", json={"team_a_color": "bleu", "team_b_color": "bleu"})
    assert bad.status_code == 400
    st = client.post(f"/tracking-3d/jobs/{job_id}/start", json={"start_s": 0, "end_s": 6, "ocr": False, "overlay": True,
                                                                      "halftime_s": 3})
    assert st.status_code == 200
    status = client.get(f"/tracking-3d/jobs/{job_id}/status").json()
    assert status["status"] == "done", status
    assert calls == [(0, 6, 25.0, 20.0)]
    assert list((tmp_path / "uploads").rglob("camera_track.json"))  # gardée pour relancer un segment
    rep = client.get(f"/tracking-3d/jobs/{job_id}")
    assert rep.status_code == 200 and "t3d-viewer" in rep.text and "Présence" in rep.text
    assert 'id="t3dTrackingCaveat"' in rep.text and "à vérifier" in rep.text   # P1-100
    assert 'id="t3dSide"' in rep.text and "inversé à la mi-temps (3 s de vidéo)" in rep.text   # P1-97
    scene = client.get(f"/tracking-3d/jobs/{job_id}/files/scene3d.json")
    assert scene.status_code == 200 and scene.json()["frames"]
    assert client.get(f"/tracking-3d/jobs/{job_id}/files/joueuses.csv").status_code == 200
    assert f'href="/tracking-3d/jobs/{job_id}/files/joueuses.csv?excel=1"' in rep.text   # P3-619
    xl = client.get(f"/tracking-3d/jobs/{job_id}/files/joueuses.csv?excel=1")
    assert xl.status_code == 200 and "_excel_job_" in xl.headers["content-disposition"]
    assert client.get(f"/tracking-3d/jobs/{job_id}/files/video_annotee_web.mp4").status_code == 200
    assert client.get(f"/tracking-3d/jobs/{job_id}/files/secret.txt").status_code == 404

    # isolation : une autre utilisatrice ne voit rien
    client.post("/test-login/2")
    assert client.get(f"/tracking-3d/jobs/{job_id}").status_code == 404
    assert client.get(f"/tracking-3d/jobs/{job_id}/files/scene3d.json").status_code == 404
    assert client.post(f"/tracking-3d/jobs/{job_id}/delete").status_code == 404
    client.post("/test-login/1")
    assert client.post(f"/tracking-3d/jobs/{job_id}/delete", follow_redirects=False).status_code == 303
    assert client.get(f"/tracking-3d/jobs/{job_id}/status").status_code == 404


def test_web_rejects_bad_inputs(web):
    client, _ = web
    client.post("/test-login/1")
    r = client.post("/tracking-3d/upload", files={"video": ("notes.txt", b"hello", "text/plain")})
    assert r.status_code == 400
    r = client.post("/tracking-3d/upload", files={"video": ("fake.mp4", b"not a video", "video/mp4")})
    assert r.status_code == 400


def test_demo_page_is_public(web):
    client, _ = web
    r = client.get("/tracking-3d/demo")
    assert r.status_code == 200
    assert "vidéo synthétique" in r.text and "/static/tracking3d/demo_scene3d.json" in r.text


# ---------------------------------------------------------------- chemins Gemini (lien YouTube)
def _gemini_on(monkeypatch):
    monkeypatch.setenv("AQUAMETRIC_VIDEO_ACTIONS", "1")
    monkeypatch.setenv("GEMINI_API_KEY", "fixture-not-a-real-key")


def _action(second, kind, side="for", cap=None):
    return {"second": round(second, 2), "event_type": kind, "side": side, "cap_number": cap, "confidence": 0.9,
            "evidence": "geste et issue visibles", "team_evidence": "couleur du bonnet visible",
            "identity_evidence": "numéro lisible" if cap else ""}


def _payload(actions):
    return {"scene": "water_polo", "actions": actions, "summary": "séquence de test",
            "observability": [{"family": "shooting", "status": "visible", "reason": "plan large"}]}


def test_youtube_path_requires_gemini(web, monkeypatch):
    client, _ = web
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    client.post("/test-login/1")
    r = client.post("/tracking-3d/new", data={"mode": "youtube", "youtube_url": "https://youtu.be/jEEIEG_NX58",
                                               "yt_start": "0", "yt_end": "2:00"})
    assert r.status_code == 409


def test_youtube_path_overlaps_and_resume_never_duplicate(web, monkeypatch):
    client, _ = web
    _gemini_on(monkeypatch)
    import services.video_action_provider as provider
    calls = []
    # actions réelles (temps absolus de la vidéo YouTube), dont une à 61 s : visible dans le contexte
    # de 2 s de deux séquences voisines, elle ne doit être comptée qu'une fois.
    truth = [(10.0, "pass_complete", "for", 7), (61.0, "shot_on_target", "for", 7), (95.0, "foul", "against", None),
             (130.0, "goal", "against", 4)]
    state = {"fail_once": True}

    def fake(url, clip_start, clip_end, *, team, opponent, timeout=90):
        calls.append((clip_start, clip_end))
        assert url == "https://www.youtube.com/watch?v=jEEIEG_NX58" and team == "Granville" and opponent == "Lille"
        if clip_start > 100 and state["fail_once"]:
            state["fail_once"] = False
            raise provider.VideoActionError("timeout", "Le moteur vidéo n’a pas répondu à temps pour cette séquence.")
        return _payload([_action(t - clip_start, k, s, c) for t, k, s, c in truth if clip_start <= t <= clip_end])
    monkeypatch.setattr(provider, "analyze_youtube_segment", fake)
    client.post("/test-login/1")
    r = client.post("/tracking-3d/new", data={"mode": "youtube", "title": "Match YT", "team_a_name": "Granville",
                                               "team_b_name": "Lille", "youtube_url": "youtu.be/jEEIEG_NX58?si=x",
                                               "yt_start": "0:00", "yt_end": "2:30"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].endswith(tuple("0123456789"))
    job_id = int(r.headers["location"].rstrip("/").split("/")[-1])
    st = client.get(f"/tracking-3d/jobs/{job_id}/status").json()
    assert st["mode"] == "youtube" and st["gemini"]["total"] == 3 and st["gemini"]["status"] == "partial"
    assert client.get(f"/tracking-3d/jobs/{job_id}/calibrate", follow_redirects=False).status_code == 303
    fusion = client.get(f"/tracking-3d/jobs/{job_id}/fusion.json").json()
    assert len(fusion["events"]) == 3                       # la séquence 120-150 a échoué
    n_calls = len(calls)
    assert client.post(f"/tracking-3d/jobs/{job_id}/gemini/resume", follow_redirects=False).status_code == 303
    assert len(calls) == n_calls + 1                         # seule la séquence manquante est relancée
    st = client.get(f"/tracking-3d/jobs/{job_id}/status").json()
    assert st["gemini"]["status"] == "complete"
    fusion = client.get(f"/tracking-3d/jobs/{job_id}/fusion.json").json()
    ev = fusion["events"]
    assert len(ev) == 4 and sorted(round(e["t_youtube"]) for e in ev) == [10, 61, 95, 130]
    assert all(e["source"] == "gemini" for e in ev)
    assert fusion["totals"]["Lille"]["buts"] == 1 and fusion["totals"]["Granville"]["tirs"] == 1
    page = client.get(f"/tracking-3d/jobs/{job_id}")
    assert page.status_code == 200 and "Gemini" in page.text and "t3d-viewer" not in page.text
    csv_text = client.get(f"/tracking-3d/jobs/{job_id}/fusion.csv").text
    assert csv_text.count("\n") == 5
    client.post("/test-login/2")
    assert client.get(f"/tracking-3d/jobs/{job_id}/fusion.json").status_code == 404


def test_both_sources_are_fused_without_double_counting(web, tmp_path, monkeypatch):
    client, _ = web
    _gemini_on(monkeypatch)
    out = _synth(tmp_path, seconds=10)
    truth = json.loads((out / "verite.json").read_text())
    fps = truth["fps"]
    kind = {"passe": "pass_complete", "tir": "shot_on_target", "perte/interception": "bad_pass"}
    offset = 100.0                         # le fichier commence à 1:40 de la vidéo YouTube
    gem = []
    for e in truth["events"]:
        team = truth["players"][e["de"]]["team"]
        gem.append((e["frame_debut"] / fps + offset, kind[e["type"]], "for" if team == "A" else "against",
                    truth["players"][e["de"]]["num"]))
    gem.append((offset + 4.2, "foul", "against", None))      # vue seulement par Gemini
    import services.video_action_provider as provider

    def fake(url, clip_start, clip_end, *, team, opponent, timeout=90):
        return _payload([_action(t - clip_start, k, s, c) for t, k, s, c in gem if clip_start <= t <= clip_end])
    monkeypatch.setattr(provider, "analyze_youtube_segment", fake)
    client.post("/test-login/1")
    r = client.post("/tracking-3d/new", data={"mode": "both", "title": "Les deux", "team_a_name": "Blancs",
                                               "team_b_name": "Bleus", "youtube_url": "https://www.youtube.com/watch?v=jEEIEG_NX58",
                                               "yt_start": "1:40", "yt_end": "1:50", "offset": "1:40"},
                    files={"video": ("q1.mp4", (out / "video.mp4").read_bytes(), "video/mp4")}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].endswith("/calibrate")
    job_id = int(r.headers["location"].split("/")[3])
    _fake_autocalib(monkeypatch, out)
    st = client.post(f"/tracking-3d/jobs/{job_id}/start", json={"start_s": 0, "end_s": 10, "ocr": False, "overlay": False,
                                                                 "team_a_name": "Blancs", "team_b_name": "Bleus"})
    assert st.status_code == 200
    status = client.get(f"/tracking-3d/jobs/{job_id}/status").json()
    assert status["status"] == "done" and status["gemini"]["status"] == "complete"
    fusion = client.get(f"/tracking-3d/jobs/{job_id}/fusion.json").json()
    c = fusion["counts"]
    assert fusion["alignment"]["offset"] == 100.0 and fusion["alignment"]["source"] == "manuel"
    assert c["fusionnees"] >= 1
    ev = fusion["events"]
    flights = [e for e in ev if e["compte"] and e["famille"] in ("pass", "loss", "shot")]
    # identité de non-double-comptage : chaque action réelle une seule fois
    assert len(flights) == c["tracking"] + (c["gemini"] - 1) - c["fusionnees"] - c["conflits"]
    assert sum(e["gemini_type"] == "foul" for e in ev if e["source"] == "gemini") == 1
    both = [e for e in ev if e["source"] == "both"]
    assert all(e["vitesse_kmh"] is not None and e["t_youtube"] is not None for e in both)
    page = client.get(f"/tracking-3d/jobs/{job_id}")
    assert page.status_code == 200 and "les deux" in page.text and "t3d-viewer" in page.text
    # décalage remis en automatique : la page reste valide
    assert client.post(f"/tracking-3d/jobs/{job_id}/offset", data={"offset": ""}, follow_redirects=False).status_code == 303
    assert client.get(f"/tracking-3d/jobs/{job_id}").status_code == 200


def test_auto_calibration_failure_stops_without_click_fallback(web, tmp_path, monkeypatch):
    import tracking3d.autocalib as ac
    client, _ = web
    out = _synth(tmp_path, seconds=3)

    def boom(*a, **k):
        raise ac.AutoCalibError("lignes du bassin introuvables.")
    monkeypatch.setattr(ac, "auto_calibrate_long", boom)
    client.post("/test-login/1")
    r = client.post("/tracking-3d/upload", data={"title": "Échec"},
                    files={"video": ("q1.mp4", (out / "video.mp4").read_bytes(), "video/mp4")}, follow_redirects=False)
    job_id = int(r.headers["location"].split("/")[3])
    assert client.post(f"/tracking-3d/jobs/{job_id}/start", json={"start_s": 0, "end_s": 3, "ocr": False,
                                                                  "overlay": False}).status_code == 200
    st = client.get(f"/tracking-3d/jobs/{job_id}/status").json()
    assert st["status"] == "error"
    assert "calibration automatique impossible" in st["message"] and "cliqu" not in st["message"]
    assert client.post(f"/tracking-3d/jobs/{job_id}/start", json={"pool_length": 5}).status_code == 422


def test_suivi_landmarks_come_from_auto_calibration(tmp_path, monkeypatch):
    """Suivi des matchs : les repères du bassin sont projetés depuis la caméra retrouvée automatiquement."""
    from analytics.pool import Pool, fit_homography
    from services.tracking_setup import auto_points, validate_calibration
    out = _synth(tmp_path, seconds=2)
    _fake_autocalib(monkeypatch, out)
    pool = Pool.for_category("femmes")
    key_s, points, quality = auto_points(out / "video.mp4", pool, 0.0, None, 2.0)
    assert len(points) >= 4 and quality["methode"].startswith("automatique")
    assert all(0 <= u <= 960 and 0 <= v <= 540 for u, v, _, _ in points)
    _, err = fit_homography([p[:2] for p in points], [p[2:] for p in points])
    assert err < 0.2
    cal = validate_calibration({"image_cle_s": key_s, "points": points}, pool, (960, 540), 2.0)
    assert cal["erreur_m"] < 0.2
