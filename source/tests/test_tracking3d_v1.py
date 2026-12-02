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


def test_web_flow_upload_calibrate_analyse_report(web, tmp_path):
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

    pts = json.loads((out / "calib_points.json").read_text())
    body = {"points": [{"u": u, "v": v, "x": x, "y": y} for (u, v), (x, y) in zip(pts["image_points"], pts["pool_points"])],
            "length": 25, "width": 20}
    cal = client.post(f"/tracking-3d/jobs/{job_id}/calibration", json=body)
    assert cal.status_code == 200 and cal.json()["ok"] and cal.json()["reproj_error_px"] < 3
    assert len(cal.json()["grid"]) == 12

    bad = client.post(f"/tracking-3d/jobs/{job_id}/start", json={"team_a_color": "bleu", "team_b_color": "bleu"})
    assert bad.status_code == 400
    st = client.post(f"/tracking-3d/jobs/{job_id}/start", json={"start_s": 0, "end_s": 6, "ocr": False, "overlay": True})
    assert st.status_code == 200
    status = client.get(f"/tracking-3d/jobs/{job_id}/status").json()
    assert status["status"] == "done", status
    rep = client.get(f"/tracking-3d/jobs/{job_id}")
    assert rep.status_code == 200 and "t3d-viewer" in rep.text and "Présence" in rep.text
    scene = client.get(f"/tracking-3d/jobs/{job_id}/files/scene3d.json")
    assert scene.status_code == 200 and scene.json()["frames"]
    assert client.get(f"/tracking-3d/jobs/{job_id}/files/joueuses.csv").status_code == 200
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
