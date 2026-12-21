"""P1-840 / P1-841 / P1-842 / P2-843 : gros envois anonymes, essais de mot de passe, disque plein, taille au choix."""
import errno
import shutil
import uuid
from collections import namedtuple
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import main
from services import login_throttle, upload_guard

BIG = b"x" * (upload_guard.BIG_BODY_BYTES + 10)
HTML = {"accept": "text/html", "sec-fetch-mode": "navigate"}
Usage = namedtuple("Usage", "total used free")


@pytest.fixture()
def client():
    with TestClient(main.app, follow_redirects=False) as c:
        yield c


def _account(client):
    email = f"guard-{uuid.uuid4().hex}@example.com"
    assert client.post("/register", data={"email": email, "password": "motdepasse1", "name": "G"}).status_code == 303
    return email


def _spy(monkeypatch):
    """Compte les fichiers réellement reçus par le lecteur de formulaire."""
    from starlette.formparsers import MultiPartParser
    calls = []
    original = MultiPartParser.parse

    async def parse(self):
        calls.append(1)
        return await original(self)
    monkeypatch.setattr(MultiPartParser, "parse", parse)
    return calls


def _video(data=BIG):
    return {"video_file": ("match.mp4", data, "video/mp4")}


@pytest.mark.parametrize("path", ["/matches", "/matches/1/video/attach", "/stats/import/new", "/tracking-3d/start"])
def test_big_anonymous_body_is_never_read(client, monkeypatch, path):
    calls = _spy(monkeypatch)
    r = client.post(path, data={"opponent": "Nice"}, files=_video())
    assert r.status_code == 303 and r.headers["location"].startswith("/login")
    assert not calls
    assert r.headers.get("x-content-type-options") == "nosniff"


def test_big_anonymous_body_without_announced_size_is_stopped(client):
    sent = []

    def body():
        yield b'--b\r\nContent-Disposition: form-data; name="video_file"; filename="a.mp4"\r\n\r\n'
        for _ in range(50):
            sent.append(1)
            yield b"x" * 200_000
        yield b"\r\n--b--\r\n"
    r = client.post("/matches", content=body(), headers={"content-type": "multipart/form-data; boundary=b"})
    assert r.status_code == 303 and r.headers["location"].startswith("/login")


def test_small_anonymous_forms_and_station_key_unchanged(client):
    assert client.post("/login", data={"email": "x@y.fr", "password": "z"}).status_code == 400
    r = client.post("/api/station/import", content=BIG, headers={"authorization": "Bearer non"})
    assert r.status_code == 401 and "location" not in r.headers  # refus de la clé, pas une page de connexion


def test_signed_in_big_upload_still_reaches_the_route(client, monkeypatch):
    calls = _spy(monkeypatch)
    _account(client)
    r = client.post("/matches", data={"opponent": "Nice", "team_name": "Nous"}, files={"video_file": ("a.exe", BIG, "video/mp4")})
    assert r.status_code == 400 and "Format vidéo non accepté" in r.json()["detail"] and calls


def test_disk_shortage_is_said_before_receiving(client, monkeypatch):
    _account(client)
    calls = _spy(monkeypatch)
    monkeypatch.setattr(upload_guard.shutil, "disk_usage", lambda p: Usage(10 ** 9, 10 ** 9, 50 * 1024 ** 2))
    r = client.post("/matches", data={"opponent": "Nice"}, files=_video(), headers=HTML)
    assert r.status_code == 507 and "Espace disque insuffisant" in r.text and "il en reste 50 Mo" in r.text
    assert "formErrorBack" in r.text and not calls
    r = client.post("/matches", data={"opponent": "Nice"}, files=_video())
    assert r.status_code == 507 and "Rien n’a été enregistré" in r.json()["detail"]


def test_shortage_counts_reception_and_copy(tmp_path, monkeypatch):
    monkeypatch.setattr(shutil, "disk_usage", lambda p: Usage(0, 0, 3 * 1024 ** 3))
    assert upload_guard.disk_shortage(1024 ** 3, tmp_path / "pas" / "encore", tmp_path) == ""
    assert "4,1 Go libres, il en reste 3,0 Go" in upload_guard.disk_shortage(2 * 1024 ** 3, tmp_path, tmp_path)

    def broken(_):
        raise OSError(errno.EIO, "x")
    monkeypatch.setattr(shutil, "disk_usage", broken)
    assert upload_guard.disk_shortage(10 ** 15, tmp_path, tmp_path) == ""


def test_disk_full_while_saving_leaves_no_partial_file(client, monkeypatch):
    import premium_ingest_routes as ingest
    _account(client)
    before = set(ingest.UPLOAD_DIR.iterdir())
    original = Path.open

    def full(self, mode="r", *a, **k):
        fh = original(self, mode, *a, **k)
        if self.parent == ingest.UPLOAD_DIR and "w" in mode:
            fh.close()
            raise OSError(errno.ENOSPC, "No space left on device")
        return fh
    monkeypatch.setattr(Path, "open", full)
    r = client.post("/matches", data={"opponent": "Nice", "team_name": "Nous"}, files=_video(b"1234"), headers=HTML)
    assert r.status_code == 507 and "Espace disque insuffisant" in r.text
    assert set(ingest.UPLOAD_DIR.iterdir()) == before


def test_disk_full_while_receiving_is_not_a_form_error(client, monkeypatch):
    from starlette.datastructures import UploadFile
    _account(client)

    async def write(self, data):
        raise OSError(errno.ENOSPC, "No space left on device")
    monkeypatch.setattr(UploadFile, "write", write)
    r = client.post("/matches", data={"opponent": "Nice", "team_name": "Nous"}, files=_video(b"1234"))
    assert r.status_code == 507 and "Espace disque insuffisant" in r.json()["detail"]


def test_password_attempts_limited_per_account_whatever_the_address(client):
    email = _account(client)
    client.post("/logout")
    codes = [client.post("/login", data={"email": email, "password": f"faux{i}"},
                         headers={"x-forwarded-for": f"10.0.{i}.1"}).status_code for i in range(login_throttle.MAX_FAILURES + 5)]
    assert codes == [400] * login_throttle.MAX_FAILURES + [429] * 5
    r = client.post("/login", data={"email": email.upper(), "password": "motdepasse1"}, headers={"x-forwarded-for": "10.9.9.9"})
    assert r.status_code == 429 and "réessaie dans 5 minutes" in r.text
    # Un autre compte n'est pas bloqué, et la fin de la fenêtre rend l'accès.
    assert client.post("/login", data={"email": "autre@example.com", "password": "x"},
                       headers={"x-forwarded-for": "10.9.9.8"}).status_code == 400
    login_throttle._failures[email] = type(login_throttle._failures[email])(
        t - login_throttle.WINDOW_SECONDS - 1 for t in login_throttle._failures[email])
    assert client.post("/login", data={"email": email, "password": "motdepasse1"},
                       headers={"x-forwarded-for": "10.9.9.7"}).status_code == 303
    assert email not in login_throttle._failures


def test_success_resets_and_memory_is_bounded(monkeypatch):
    monkeypatch.setattr(login_throttle, "_failures", {})
    monkeypatch.setattr(login_throttle, "MAX_ACCOUNTS", 50)
    for i in range(500):
        login_throttle.record_failure(f"a{i}@x.fr")
    assert len(login_throttle._failures) <= 50
    login_throttle.clear("a499@x.fr")
    assert login_throttle.wait_seconds("a499@x.fr") == 0


def test_every_video_field_announces_its_limit():
    root = Path(main.__file__).parent / "templates"
    for name, field in (("match_new.html", 'name="video_file"'), ("analysis_result_clean_v2.html", 'name="video_file"'),
                        ("tracking3d_index.html", 'name="video"')):
        text = (root / name).read_text(encoding="utf-8")
        inputs = [t for t in text.split("<input")[1:] if 'type="file"' in t.split(">")[0] and field in t]
        assert inputs and all("data-max-mb=" in t.split(">")[0] or "data-max-mb=" in t[:200] for t in inputs), name
        assert "/static/upload-size-check.js" in text
