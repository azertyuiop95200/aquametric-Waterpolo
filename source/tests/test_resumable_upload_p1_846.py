"""P1-846 : vidéo envoyée par morceaux, reprise après coupure, puis rattachée au match par le formulaire habituel."""
import os
import shutil
import subprocess
import time
import uuid
from collections import namedtuple
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import main
import premium_ingest_routes as ingest
import video_action_routes
from db import SessionLocal
from models import Match
from services import resumable_upload as store

HTML = {"accept": "text/html", "sec-fetch-mode": "navigate"}


@pytest.fixture()
def client(monkeypatch, tmp_path):
    uploads = tmp_path / "up"
    uploads.mkdir()
    monkeypatch.setattr(ingest, "UPLOAD_DIR", uploads)
    calls = []
    monkeypatch.setattr(video_action_routes, "upload_analysis_background", lambda *a, **k: calls.append(("une", a)))
    monkeypatch.setattr(video_action_routes, "upload_parts_background", lambda *a, **k: calls.append(("parties", a)))
    with TestClient(main.app, follow_redirects=False) as c:
        c.uploads, c.calls = uploads, calls
        _account(c)
        yield c


def _account(c):
    c.cookies.clear()
    assert c.post("/register", data={"email": f"envoi-{uuid.uuid4().hex}@example.com", "password": "motdepasse1",
                                     "name": "E"}).status_code == 303


def _video(tmp_path, name="match.mp4", color="blue"):
    path = tmp_path / name
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color={color}:s=160x90:r=5:d=1", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", str(path)], check=True)
    return path.read_bytes()


def _begin(c, name, data, modified=5):
    return c.post("/api/envois", json={"name": name, "size": len(data), "modified": modified})


def _put(c, key, offset, data):
    return c.put(f"/api/envois/{key}?offset={offset}", content=data)


def _send(c, name, data, step=700):
    key = _begin(c, name, data).json()["id"]
    for at in range(0, len(data), step):
        assert _put(c, key, at, data[at:at + step]).status_code == 200
    return key


def _create(c, **extra):
    return c.post("/matches", data={"team_name": "Granville", "opponent": "Sète", "category": "Women", **extra}, headers=HTML)


def _match(response):
    with SessionLocal() as db:
        return db.get(Match, int(response.headers["location"].split("/")[2]))


def test_interrupted_upload_resumes_and_creates_the_match(client, tmp_path):
    data = _video(tmp_path)
    first = _begin(client, "Q1.mp4", data).json()
    assert first["received"] == 0
    assert _put(client, first["id"], 0, data[:1000]).json()["received"] == 1000
    # page rechargée, même fichier rechoisi : la suite part de 1000, pas de 0
    again = _begin(client, "Q1.mp4", data).json()
    assert (again["id"], again["received"]) == (first["id"], 1000)
    assert _put(client, first["id"], 1000, data[1000:]).status_code == 200
    response = _create(client, video_envois=first["id"])
    assert response.status_code == 303
    match = _match(response)
    assert match.video_source == "upload"
    assert (client.uploads / match.video_path).read_bytes() == data
    assert [kind for kind, _ in client.calls] == ["une"]
    assert not list(client.uploads.glob(".envois/*/*"))  # déplacé, aucune seconde copie


def test_same_chunk_sent_twice_is_not_written_twice(client):
    data = b"abcdefghij"
    key = _begin(client, "m.mp4", data).json()["id"]
    assert _put(client, key, 0, data[:4]).status_code == 200
    twice = _put(client, key, 0, data[:4])  # réponse perdue par le réseau, morceau renvoyé
    assert twice.status_code == 409 and twice.json()["received"] == 4
    hole = _put(client, key, 8, data[8:])
    assert hole.status_code == 409 and hole.json()["received"] == 4
    assert _put(client, key, 4, data[4:]).json()["received"] == 10
    assert _put(client, key, 10, b"x").status_code == 400
    part = next(client.uploads.glob(".envois/*/*.part"))
    assert part.read_bytes() == data


def test_several_parts_and_a_small_file_keep_the_natural_order(client, tmp_path):
    ten, two, one = (_video(tmp_path, color=c) for c in ("red", "green", "blue"))
    keys = [_send(client, "Q10.mp4", ten), _send(client, "Q2.mp4", two)]
    response = client.post("/matches", data={"team_name": "Granville", "opponent": "Sète", "video_envois": keys},
                           files={"video_file": ("Q1.mp4", one, "video/mp4")}, headers=HTML)
    assert response.status_code == 303
    kind, args = client.calls[0]
    assert kind == "parties" and args[3] == ["Q1.mp4", "Q2.mp4", "Q10.mp4"]
    assert [(client.uploads / name).read_bytes() for name in args[2]] == [one, two, ten]


def test_attach_and_append_accept_a_resumed_file(client, tmp_path, monkeypatch):
    added = []
    monkeypatch.setattr(video_action_routes, "append_parts_background", lambda *a, **k: added.append(a))
    match_id = int(_create(client).headers["location"].split("/")[2])
    first = _send(client, "Q1.mp4", _video(tmp_path))
    done = client.post(f"/matches/{match_id}/video/attach", data={"video_envois": first}, headers=HTML)
    assert done.status_code == 303 and client.calls
    from models import AnalysisJob
    with SessionLocal() as db:
        for job in db.query(AnalysisJob).filter_by(match_id=match_id):
            job.status = "complete"
        db.commit()
    second = _send(client, "Q2.mp4", _video(tmp_path, color="red"))
    done = client.post(f"/matches/{match_id}/video/append", data={"video_envois": second}, headers=HTML)
    assert done.status_code == 303, done.text
    assert added[0][3] == ["Q2.mp4"]


def test_incomplete_or_unknown_upload_never_creates_a_match(client):
    key = _begin(client, "m.mp4", b"0123456789").json()["id"]
    _put(client, key, 0, b"01234")
    with SessionLocal() as db:
        before = db.query(Match).count()
    half = _create(client, video_envois=key)
    assert half.status_code == 400 and "50 %" in half.text
    assert _create(client, video_envois="0" * 40).status_code == 404
    assert _create(client, video_envois="../../etc/passwd").status_code == 404
    with SessionLocal() as db:
        assert db.query(Match).count() == before
    assert _begin(client, "m.mp4", b"0123456789").json()["received"] == 5  # l'envoi commencé reste repris


def test_refused_duplicate_parts_do_not_have_to_be_sent_again(client, tmp_path):
    data = _video(tmp_path)
    keys = [_send(client, "Q1.mp4", data), _send(client, "Q2.mp4", data)]
    refused = _create(client, video_envois=keys)
    assert refused.status_code == 400 and "en double" in refused.text
    assert not list(client.uploads.glob("*.mp4"))
    assert _begin(client, "Q1.mp4", data).json()["received"] == len(data)
    kept = _create(client, video_envois=keys[0])  # doublon retiré : aucun nouvel envoi
    assert kept.status_code == 303
    assert (client.uploads / _match(kept).video_path).read_bytes() == data


def test_used_upload_cannot_create_a_second_match(client, tmp_path):
    key = _send(client, "m.mp4", _video(tmp_path))
    assert _create(client, video_envois=key).status_code == 303
    assert _create(client, video_envois=key).status_code == 404


def test_another_account_or_a_visitor_cannot_use_an_upload(client):
    key = _begin(client, "m.mp4", b"0123456789").json()["id"]
    _account(client)
    assert _put(client, key, 0, b"0").status_code == 404
    assert _create(client, video_envois=key).status_code == 404
    client.cookies.clear()
    assert _begin(client, "m.mp4", b"0123456789").status_code in {303, 401}
    assert _put(client, key, 0, b"0").status_code in {303, 401}
    assert next(client.uploads.glob(".envois/*/*.part")).stat().st_size == 0


def test_refused_before_sending_anything(client, monkeypatch):
    assert "Format vidéo" in _begin(client, "notes.pdf", b"x").json()["detail"]
    assert _begin(client, "m.mp4", b"").status_code == 400
    big = client.post("/api/envois", json={"name": "m.mp4", "size": ingest.MAX_UPLOAD_BYTES + 1})
    assert big.status_code == 413
    Usage = namedtuple("Usage", "total used free")
    monkeypatch.setattr(shutil, "disk_usage", lambda _p: Usage(1, 1, 150 * 1024 ** 2))
    full = client.post("/api/envois", json={"name": "m.mp4", "size": 200 * 1024 ** 2})
    assert full.status_code == 507 and "Espace disque insuffisant" in full.json()["detail"]
    assert not list(client.uploads.glob(".envois/*/*"))


def test_chunk_too_big_is_refused(client, monkeypatch):
    monkeypatch.setattr(store, "MAX_CHUNK_BYTES", 10)
    key = _begin(client, "m.mp4", b"x" * 50).json()["id"]
    assert _put(client, key, 0, b"x" * 11).status_code == 413


def test_disk_full_during_a_chunk_leaves_no_half_written_chunk(client, monkeypatch):
    import errno
    key = _begin(client, "m.mp4", b"0123456789").json()["id"]
    _put(client, key, 0, b"0123")
    original = Path.open

    class Full:
        def __init__(self, path): self.out = original(path, "ab")
        def __enter__(self): return self
        def __exit__(self, *a): self.out.close()
        def write(self, data):
            self.out.write(data[:2]); self.out.flush()
            raise OSError(errno.ENOSPC, "No space left on device")
    monkeypatch.setattr(Path, "open", lambda self, mode="r", *a, **k: Full(self) if mode == "ab" else original(self, mode, *a, **k))
    failed = _put(client, key, 4, b"4567")
    monkeypatch.setattr(Path, "open", original)
    assert failed.status_code == 507
    assert _begin(client, "m.mp4", b"0123456789").json()["received"] == 4


def test_abandoned_uploads_are_purged_and_bounded(client, monkeypatch):
    old = _begin(client, "vieux.mp4", b"0123456789").json()["id"]
    part = next(client.uploads.glob(f".envois/*/{old}.part"))
    os.utime(part, (time.time() - store.KEEP_S - 10,) * 2)
    _begin(client, "neuf.mp4", b"0123456789")
    assert not part.exists() and not part.with_suffix(".json").exists()
    monkeypatch.setattr(store, "MAX_PENDING", 3)
    for n in range(6):
        _begin(client, f"p{n}.mp4", b"0123456789")
    assert len(list(client.uploads.glob(".envois/*/*.part"))) == 3


def test_upload_scripts_are_on_every_page_that_imports_a_match_video(client):
    page = client.get("/matches/new").text
    match_id = int(_create(client).headers["location"].split("/")[2])
    result = client.get(f"/matches/{match_id}/analysis/result").text
    assert 'id="attachMatchVideo"' in result
    for html in (page, result):  # page résultat : le contrôle de taille (P2-843) n'y était chargé que pendant une analyse
        assert "/static/upload-size-check.js" in html and "/static/resumable-upload.js" in html


def test_browser_survives_network_cuts_and_sends_the_exact_file(client, tmp_path):
    """Vrai navigateur (si présent) et vrai serveur : coupures réseau pendant l'envoi, match créé avec le fichier exact."""
    import socket
    import threading
    sync_api = pytest.importorskip("playwright.sync_api")
    uvicorn = pytest.importorskip("uvicorn")
    video = tmp_path / "Q1.mp4"
    data = _video(tmp_path) + os.urandom(21 * 1024 ** 2)  # octets après la vidéo : ignorés par ffmpeg
    video.write_bytes(data)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(main.app, port=port, log_level="error", lifespan="off"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    end = time.monotonic() + 20
    while not server.started and time.monotonic() < end:
        time.sleep(0.05)
    puts, errors, base = [], [], f"http://127.0.0.1:{port}"

    def handle(route):
        puts.append(route.request.url)
        return route.abort() if len(puts) in (2, 4) else route.continue_()
    try:
        with sync_api.sync_playwright() as p:
            try:
                browser = p.chromium.launch()
            except Exception as exc:
                pytest.skip(f"chromium indisponible : {exc}")
            context = browser.new_context()
            context.add_cookies([{"name": c.name, "value": c.value, "url": base} for c in client.cookies.jar])
            page = context.new_page()
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.route("**/api/envois/*", handle)
            page.goto(base + "/matches/new")
            page.fill("input[name=team_name]", "Granville")
            page.fill("input[name=opponent]", "Sète")
            page.select_option("#desktopSource", "file")
            page.set_input_files("#desktopVideoFile", str(video))
            page.click("#desktopFileSubmit")
            page.wait_for_url(lambda url: url.rstrip("/").split("/matches/")[-1].split("/")[0].isdigit(), timeout=60000)
            match_id = int(page.url.split("/matches/")[1].split("/")[0])
            browser.close()
    finally:
        server.should_exit = True
        thread.join(10)
    assert not errors
    assert len(puts) == 8  # 6 morceaux + 2 coupés : rien d'envoyé deux fois
    with SessionLocal() as db:
        stored = db.get(Match, match_id).video_path
    assert (client.uploads / stored).read_bytes() == data


def test_tracking3d_form_accepts_a_resumed_file(client, tmp_path, monkeypatch):
    """P2-848 : formulaire Tracking 3D, même envoi par morceaux ; fichier déplacé, doublons toujours refusés."""
    import tracking3d_routes as t3d
    monkeypatch.setattr(t3d, "UPLOAD_ROOT", client.uploads / "tracking3d")
    data = _video(tmp_path)
    form = {"mode": "tracking", "title": "M", "team_a_name": "Blancs", "team_b_name": "Bleus"}
    done = client.post("/tracking-3d/new", data={**form, "video_envois": _send(client, "Q1.mp4", data)})
    assert done.status_code == 303 and done.headers["location"].endswith("/calibrate"), done.text
    stored = list((client.uploads / "tracking3d").glob("*/video.mp4"))
    assert [p.read_bytes() for p in stored] == [data]
    assert not list(client.uploads.glob(".envois/*/*"))
    assert client.post("/tracking-3d/new", data={**form, "video_envois": "0" * 40}).status_code == 404
    monkeypatch.setenv("AQUAMETRIC_LOCAL", "1")
    keys = [_send(client, "Q1.mp4", data), _send(client, "Q2.mp4", data)]
    twice = client.post("/tracking-3d/new", data={**form, "video_envois": keys})
    assert twice.status_code == 400 and "double" in twice.text
    assert _begin(client, "Q1.mp4", data).json()["received"] == len(data)  # pas à renvoyer
    page = client.get("/tracking-3d").text
    assert page.index("resumable-upload.js") < page.index("tracking3d.js")
