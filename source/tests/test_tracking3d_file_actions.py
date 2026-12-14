"""Chemin « fichier » : les actions sont qualifiées par Gemini à partir du FICHIER (sans lien YouTube)
et donnent le même rapport (totaux, événements, CSV) que le chemin YouTube."""
import json

from tests.test_tracking3d_v1 import _action, _gemini_on, _payload, _synth, web  # noqa: F401


def _upload(client, out, **extra):
    data = {"mode": "tracking", "title": "Fichier", "team_a_name": "Granville", "team_b_name": "Lille", **extra}
    return client.post("/tracking-3d/new", data=data,
                       files={"video": ("q1.mp4", (out / "video.mp4").read_bytes(), "video/mp4")}, follow_redirects=False)


def test_file_path_qualifies_actions_with_gemini(web, tmp_path, monkeypatch):
    client, _ = web
    _gemini_on(monkeypatch)
    out = _synth(tmp_path, seconds=8)
    import services.video_action_provider as provider
    import services.video_action_runner as runner
    encoded, sent = [], []

    def fake_encode(source, target, segment, timeout):
        encoded.append((segment["clip_start"], segment["clip_end"]))
        target.write_bytes(b"x")

    def fake_analyze(path, *, team, opponent, timeout=75):
        sent.append(path)
        assert team == "Granville" and opponent == "Lille"
        return _payload([_action(2.0, "goal", "for", 7), _action(5.5, "foul", "against", None)])
    monkeypatch.setattr(runner, "encode_segment", fake_encode)
    monkeypatch.setattr(provider, "analyze_video_segment", fake_analyze)
    client.post("/test-login/1")
    r = _upload(client, out, file_actions="1")
    assert r.status_code == 303 and r.headers["location"].endswith("/calibrate")
    job_id = int(r.headers["location"].split("/")[3])
    st = client.get(f"/tracking-3d/jobs/{job_id}/status").json()
    assert st["mode"] == "tracking" and st["gemini"]["status"] == "complete" and st["gemini"]["total"] == 1
    assert encoded and encoded[0][0] == 0.0 and sent
    fusion = client.get(f"/tracking-3d/jobs/{job_id}/fusion.json").json()
    assert fusion["alignment"]["offset"] == 0.0 and fusion["alignment"]["source"] == "même fichier"
    assert [round(e["t_fichier"]) for e in fusion["events"]] == [2, 6]
    assert fusion["totals"]["Granville"]["buts"] == 1
    page = client.get(f"/tracking-3d/jobs/{job_id}")
    assert page.status_code == 200 and "actions du fichier" in page.text


def test_file_path_without_option_keeps_tracking_only(web, tmp_path, monkeypatch):
    client, _ = web
    _gemini_on(monkeypatch)
    out = _synth(tmp_path, seconds=4)
    client.post("/test-login/1")
    r = _upload(client, out)
    job_id = int(r.headers["location"].split("/")[3])
    assert client.get(f"/tracking-3d/jobs/{job_id}/status").json()["gemini"] is None


def test_file_option_ignored_when_gemini_not_configured(web, tmp_path, monkeypatch):
    client, _ = web
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    out = _synth(tmp_path, seconds=4)
    client.post("/test-login/1")
    r = _upload(client, out, file_actions="1")
    assert r.status_code == 303
    job_id = int(r.headers["location"].split("/")[3])
    assert client.get(f"/tracking-3d/jobs/{job_id}/status").json()["gemini"] is None


# --- chemin « fichier · actions » : sans tracking 3D ---------------------------------------------------------

def _fake_gemini(monkeypatch, sent=None):
    import services.video_action_provider as provider
    import services.video_action_runner as runner
    monkeypatch.setattr(runner, "encode_segment", lambda source, target, segment, timeout: target.write_bytes(b"x"))

    def fake_analyze(path, *, team, opponent, timeout=75):
        if sent is not None:
            sent.append(path)
        return _payload([_action(1.0, "goal", "for", 4), _action(3.0, "shot_on_target", "against", None)])
    monkeypatch.setattr(provider, "analyze_video_segment", fake_analyze)


def test_actions_mode_reports_without_tracking(web, tmp_path, monkeypatch):
    client, _ = web
    _gemini_on(monkeypatch)
    _fake_gemini(monkeypatch)
    out = _synth(tmp_path, seconds=6)
    client.post("/test-login/1")
    r = _upload(client, out, mode="actions")
    assert r.status_code == 303 and not r.headers["location"].endswith("/calibrate")
    job_id = int(r.headers["location"].split("/")[3])
    st = client.get(f"/tracking-3d/jobs/{job_id}/status").json()
    assert st["mode"] == "actions" and st["status"] == "gemini_only" and st["gemini"]["status"] == "complete"
    fusion = client.get(f"/tracking-3d/jobs/{job_id}/fusion.json").json()
    assert fusion["totals"]["Granville"]["buts"] == 1 and len(fusion["events"]) == 2
    page = client.get(f"/tracking-3d/jobs/{job_id}")
    assert page.status_code == 200 and "actions du fichier" in page.text
    # pas de réglages ni de tracking pour ce chemin
    assert client.get(f"/tracking-3d/jobs/{job_id}/calibrate", follow_redirects=False).status_code == 303
    r = client.post(f"/tracking-3d/jobs/{job_id}/start", json={"team_a_name": "Granville", "team_a_color": "blanc",
                                                               "team_b_name": "Lille", "team_b_color": "bleu"})
    assert r.status_code == 409


def test_actions_mode_takes_several_files_in_name_order(web, tmp_path, monkeypatch):
    client, _ = web
    _gemini_on(monkeypatch)
    _fake_gemini(monkeypatch)
    a, b = _synth(tmp_path / "a", seconds=4), _synth(tmp_path / "b", seconds=5)
    client.post("/test-login/1")
    files = [("video", ("Q10.mp4", (b / "video.mp4").read_bytes(), "video/mp4")),
             ("video", ("Q2.mp4", (a / "video.mp4").read_bytes(), "video/mp4"))]
    r = client.post("/tracking-3d/new", data={"mode": "actions", "title": "CNM", "team_a_name": "Granville",
                                              "team_b_name": "CNM"}, files=files, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/tracking-3d?actions=2")
    index = client.get("/tracking-3d")
    assert index.status_code == 200 and "Q2.mp4" in index.text and "Q10.mp4" in index.text


def test_actions_mode_requires_gemini(web, tmp_path, monkeypatch):
    client, _ = web
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    out = _synth(tmp_path, seconds=4)
    client.post("/test-login/1")
    assert _upload(client, out, mode="actions").status_code == 409


def test_detector_kernel_bounded_for_absurd_calibration(monkeypatch):
    """Quart-temps du match GWP–CNM : calibration aberrante -> noyau de 1,9 Po demandé à OpenCV (OutOfMemoryError)."""
    from tracking3d.camera import Camera
    from tracking3d.config import Config
    from tracking3d.detect import Detector
    from tracking3d.synthetic import look_at
    cfg = Config()
    cam = look_at([12.5, -8.0, 5.0], [12.5, 10.0, 0.0], 1400, (1280, 720))
    for absurd in (2.8e15, float("inf"), float("nan")):
        monkeypatch.setattr(Camera, "apparent_radius_px", lambda self, p, r, v=absurd: v)
        det = Detector(cam, cfg)
        assert det.close_kernel is None or det.close_kernel.shape[0] <= 43


def test_local_settings_gemini_key_enables_actions(tmp_path):
    from aquametric_local import local_environment
    env = local_environment(tmp_path, {"secret_key": "x", "gemini_api_key": " cle "})
    assert env["GEMINI_API_KEY"] == "cle" and env["AQUAMETRIC_VIDEO_ACTIONS"] == "1"
    assert "GEMINI_API_KEY" not in local_environment(tmp_path, {"secret_key": "x"})


def test_interrupted_local_upload_leaves_no_orphan_video(web, tmp_path, monkeypatch):
    """Logiciel local, 4 fichiers de plusieurs Go : un envoi interrompu laissait la vidéo à moitié copiée (2,3 Go)."""
    import tracking3d_routes as tr
    client, _ = web
    monkeypatch.setenv("AQUAMETRIC_LOCAL", "1")
    calls = []

    async def broken_store(video, d):
        d.mkdir(parents=True, exist_ok=True)
        (d / "video.mp4").write_bytes(b"partiel")
        calls.append(d)
        raise RuntimeError("client disconnected")
    monkeypatch.setattr(tr, "_store_video", broken_store)
    outs = [_synth(tmp_path / f"q{i}", seconds=2 + i) for i in (1, 2)]
    client.post("/test-login/1")
    files = [("video", (f"Q{i}.mp4", (o / "video.mp4").read_bytes(), "video/mp4")) for i, o in zip((1, 2), outs)]
    try:
        r = client.post("/tracking-3d/new", data={"mode": "tracking", "team_a_name": "Granville",
                                                  "team_b_name": "CNM"}, files=files)
        assert r.status_code >= 500
    except RuntimeError:
        pass
    assert calls and not any(d.exists() for d in calls)
