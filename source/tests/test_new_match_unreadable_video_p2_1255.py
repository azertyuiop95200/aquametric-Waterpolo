"""P2-1255 : « Nouvelle analyse » avec une vidéo illisible (export incomplet, faux .mp4) créait le match ; l'échec n'apparaissait
qu'après l'analyse en arrière-plan. Désormais refus immédiat : fichier nommé, aucun match créé, copies effacées."""
import os
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from db import SessionLocal
from main import app
from models import Match
from tests.tiny_video import tiny_mp4

FAKE = b"\x00\x00\x00\x18ftypmp42" + os.urandom(2048)


def _client(monkeypatch, calls):
    import video_action_routes
    monkeypatch.setattr(video_action_routes, "upload_analysis_background", lambda *a, **kw: calls.append(a))
    monkeypatch.setattr(video_action_routes, "upload_parts_background", lambda *a, **kw: calls.append(a))
    client = TestClient(app)
    assert client.post("/register", data={"name": "E", "email": f"p21255-{uuid.uuid4().hex[:10]}@example.com",
                                          "password": "password123"}, follow_redirects=False).status_code == 303
    return client


def _count():
    with SessionLocal() as db:
        return db.scalar(select(func.count(Match.id)))


def test_unreadable_single_video_creates_no_match(monkeypatch):
    from analysis_product_routes import UPLOAD_DIR
    calls = []
    client = _client(monkeypatch, calls)
    files_before, matches_before = set(os.listdir(UPLOAD_DIR)), _count()
    r = client.post("/matches", data={"team_name": f"E {uuid.uuid4().hex[:6]}", "opponent": "Adv", "video_url": ""},
                    files={"video_file": ("match.mp4", FAKE, "video/mp4")}, follow_redirects=False)
    assert r.status_code == 400, r.text
    assert "« match.mp4 »" in r.text and "Aucun match n’a été créé" in r.text
    assert calls == [] and _count() == matches_before
    assert set(os.listdir(UPLOAD_DIR)) - files_before == set()


def test_one_unreadable_part_is_named_and_nothing_is_created(monkeypatch):
    from analysis_product_routes import UPLOAD_DIR
    calls = []
    client = _client(monkeypatch, calls)
    files_before, matches_before = set(os.listdir(UPLOAD_DIR)), _count()
    r = client.post("/matches", data={"team_name": f"E {uuid.uuid4().hex[:6]}", "opponent": "Adv", "video_url": ""},
                    files=[("video_file", ("Q2.mp4", FAKE, "video/mp4")),
                           ("video_file", ("Q1.mp4", tiny_mp4(61), "video/mp4"))], follow_redirects=False)
    assert r.status_code == 400, r.text
    assert "« Q2.mp4 »" in r.text and "« Q1.mp4 »" not in r.text
    assert calls == [] and _count() == matches_before
    assert set(os.listdir(UPLOAD_DIR)) - files_before == set()


def test_readable_parts_still_create_the_match(monkeypatch):
    calls = []
    client = _client(monkeypatch, calls)
    r = client.post("/matches", data={"team_name": f"E {uuid.uuid4().hex[:6]}", "opponent": "Adv", "video_url": ""},
                    files=[("video_file", ("Q2.mp4", tiny_mp4(62), "video/mp4")),
                           ("video_file", ("Q1.mp4", tiny_mp4(61), "video/mp4"))], follow_redirects=False)
    assert r.status_code == 303, r.text
    assert len(calls) == 1 and calls[0][3] == ["Q1.mp4", "Q2.mp4"]
