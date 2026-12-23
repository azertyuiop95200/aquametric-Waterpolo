"""P2-1254 : « Importer la vidéo » d'un match enregistré par lien YouTube (ou sans vidéo) acceptait un fichier illisible
(export incomplet, faux .mp4) : l'analyse échouait en arrière-plan et il fallait ensuite le « remplacer ». Désormais refus
immédiat : fichier nommé, copies effacées, aucun job, le match garde son lien YouTube."""
import os
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select

from db import SessionLocal
from main import app
from models import AnalysisJob, Match
from tests.tiny_video import tiny_mp4

FAKE = b"\x00\x00\x00\x18ftypmp42" + os.urandom(2048)


def _youtube_match(monkeypatch, calls):
    import video_action_routes
    monkeypatch.setattr(video_action_routes, "upload_analysis_background", lambda *a, **kw: calls.append(a))
    monkeypatch.setattr(video_action_routes, "upload_parts_background", lambda *a, **kw: calls.append(a))
    client = TestClient(app)
    assert client.post("/register", data={"name": "E", "email": f"p21254-{uuid.uuid4().hex[:10]}@example.com",
                                          "password": "password123"}, follow_redirects=False).status_code == 303
    r = client.post("/analysis/url/create", data={"team_name": f"Eq {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                                                  "input_device": "phone"}, follow_redirects=False)
    return client, int(r.headers["location"].split("/matches/")[1].split("/")[0])


def _assert_untouched(match_id, files_before):
    from analysis_product_routes import UPLOAD_DIR
    assert set(os.listdir(UPLOAD_DIR)) - files_before == set()
    with SessionLocal() as db:
        match = db.get(Match, match_id)
        assert match.video_source != "upload" and not match.video_path
        assert db.scalars(select(AnalysisJob).where(AnalysisJob.match_id == match_id)).all() == []


def test_unreadable_single_file_is_refused_at_once(monkeypatch):
    from analysis_product_routes import UPLOAD_DIR
    calls = []
    client, match_id = _youtube_match(monkeypatch, calls)
    files_before = set(os.listdir(UPLOAD_DIR))
    r = client.post(f"/matches/{match_id}/video/attach", files={"video_file": ("match.mp4", FAKE, "video/mp4")},
                    follow_redirects=False)
    assert r.status_code == 400, r.text
    assert "« match.mp4 »" in r.text and "Rien n’a été importé" in r.text
    assert calls == []
    _assert_untouched(match_id, files_before)


def test_one_unreadable_part_among_several_is_named(monkeypatch):
    from analysis_product_routes import UPLOAD_DIR
    calls = []
    client, match_id = _youtube_match(monkeypatch, calls)
    files_before = set(os.listdir(UPLOAD_DIR))
    r = client.post(f"/matches/{match_id}/video/attach",
                    files=[("video_file", ("Q2.mp4", FAKE, "video/mp4")),
                           ("video_file", ("Q1.mp4", tiny_mp4(21), "video/mp4"))], follow_redirects=False)
    assert r.status_code == 400, r.text
    assert "« Q2.mp4 »" in r.text and "« Q1.mp4 »" not in r.text
    assert calls == []
    _assert_untouched(match_id, files_before)


def test_readable_file_is_still_attached(monkeypatch):
    calls = []
    client, match_id = _youtube_match(monkeypatch, calls)
    r = client.post(f"/matches/{match_id}/video/attach", files={"video_file": ("match.mp4", tiny_mp4(22), "video/mp4")},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    assert len(calls) == 1
    with SessionLocal() as db:
        assert db.get(Match, match_id).video_source == "upload"


def test_file_to_convert_with_a_video_stream_is_not_refused(monkeypatch, tmp_path):
    """Un fichier qu'OpenCV ne lit pas mais que l'import CONVERTIT (ffmpeg) n'est pas refusé s'il a une piste vidéo."""
    import services.video_convert as video_convert
    import services.video_readable as video_readable
    clip = tmp_path / "match.mkv"
    clip.write_bytes(FAKE)
    monkeypatch.setattr(video_readable, "video_decodes", lambda path: False)
    monkeypatch.setattr(video_convert, "probe_streams", lambda path: {"video": "mpeg2video"})
    assert video_readable.refused_at_import(clip) is False
    monkeypatch.setattr(video_convert, "probe_streams", lambda path: {})
    assert video_readable.refused_at_import(clip) is True
    fake_mp4 = tmp_path / "match.mp4"  # .mp4 sans piste vidéo connue : pas de conversion → refusé
    fake_mp4.write_bytes(FAKE)
    assert video_readable.refused_at_import(fake_mp4) is True
