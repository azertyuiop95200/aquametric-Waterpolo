"""P2-221 : la durée d'un lien YouTube UNIQUE n'était jamais relevée (seulement pour plusieurs liens).
Conséquences : P1-318 signalait toujours les instants codés sur le lien après import d'un fichier, même de la même
durée ; P1-225 ne retirait jamais un instant au-delà de la fin du lien. La page « Coder le match » relève maintenant
la durée du lecteur pour un lien unique (liste d'une seule partie) ; le comportement « lien unique » reste inchangé."""
import os
import shutil
import subprocess
import uuid

import pytest
from tests.tiny_video import tiny_mp4

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CSV = ("periode,chrono,equipe,joueur,type,issue,video_s\n"
       "1,7:30,A,4,tir,but,1\n1,6:55,B,5,tir,arret,3\n")


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2221-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _no_analysis(monkeypatch):
    import services.complete_analysis_runner as complete
    import services.deep_analysis_sequences as sequences
    monkeypatch.setattr(complete, "run_complete_analysis", lambda *a, **kw: None)
    monkeypatch.setattr(sequences, "materialize_deep_sequence_pack", lambda *a, **kw: None)


def _youtube_match(client):
    r = client.post("/analysis/url/create", data={
        "team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv", "video_url": "https://youtu.be/AAAAAAAAAAA",
        "input_device": "phone"}, follow_redirects=False)
    return int(r.headers["location"].split("/matches/")[1].split("/")[0])


def _import(client, match_id, text):
    return client.post(f"/matches/{match_id}/codage/import", files={"files": ("ev.csv", text.encode(), "text/csv")},
                       data={"mode": "remplacer"}, headers={"accept": "application/json"}).json()


def _match(match_id):
    from db import SessionLocal
    from models import Match
    db = SessionLocal()
    try:
        return db, db.get(Match, match_id)
    except Exception:
        db.close()
        raise


def test_single_link_duration_is_recorded_and_single_link_behaviour_kept():
    client = _client()
    match_id = _youtube_match(client)
    assert client.post(f"/api/matches/{match_id}/youtube/parts/2/duration", json={"duration_s": 10}).status_code == 404
    assert client.post(f"/api/matches/{match_id}/youtube/parts/1/duration", json={"duration_s": 0}).status_code == 400
    r = client.post(f"/api/matches/{match_id}/youtube/parts/1/duration", json={"duration_s": 1800.25})
    assert r.status_code == 200 and r.json()["parties"] == 1
    import match_stats_routes as msr
    db, match = _match(match_id)
    try:
        assert msr._video_duration(match, db) == 1800.25
        assert msr._part_count(match, db) == 0 and msr._part_offsets(match, db) == []
        assert msr.video_link_prefix(db, match) == f"/matches/{match_id}#t="
        assert msr._coding_youtube_id(match, db) == "AAAAAAAAAAA"
    finally:
        db.close()
    # Pas de bloc « plusieurs parties » sur les pages pour un lien unique.
    assert 'id="youtubeParts"' not in client.get(f"/matches/{match_id}/analysis/result").text
    coding = client.get(f"/matches/{match_id}/codage").text
    assert 'id="ytParts"' not in coding and "PARTS.push({video_id:YT_ID" in coding
    # Nouvelle lecture : la liste reste d'une seule partie.
    client.post(f"/api/matches/{match_id}/youtube/parts/1/duration", json={"duration_s": 1801})
    db, match = _match(match_id)
    try:
        parts = msr._youtube_parts(db, match_id)
        assert len(parts) == 1 and parts[0]["video_id"] == "AAAAAAAAAAA" and parts[0]["duration_s"] == 1801.0
    finally:
        db.close()


def test_instant_beyond_single_link_end_is_removed_as_to_check():
    client = _client()
    match_id = _youtube_match(client)
    client.post(f"/api/matches/{match_id}/youtube/parts/1/duration", json={"duration_s": 60})
    out = _import(client, match_id, CSV.replace(",3\n", ",500\n"))
    assert out["evenements"] == 2  # l'action est gardée, seul son instant (au-delà de la fin du lien) est retiré
    import match_stats_routes as msr
    db, match = _match(match_id)
    try:
        rows = msr._rows(msr._coding(db, match_id).csv_text)
    finally:
        db.close()
    assert not any(str(r.get("video_s") or "") == "500" for r in rows)


def test_attach_after_import_refuses_new_link_duration(monkeypatch):
    _no_analysis(monkeypatch)
    client = _client()
    match_id = _youtube_match(client)
    client.post(f"/matches/{match_id}/video/attach", files={"video_file": ("m.mp4", tiny_mp4(35), "video/mp4")})
    assert client.post(f"/api/matches/{match_id}/youtube/parts/1/duration",
                       json={"duration_s": 60}).status_code == 409


def test_same_duration_single_link_is_not_flagged_after_attach(monkeypatch, tmp_path):
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg requis")
    _no_analysis(monkeypatch)
    clip = tmp_path / "m.mp4"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    "testsrc=size=160x90:rate=10:duration=4", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(clip)],
                   check=True)

    def run(duration):
        client = _client()
        match_id = _youtube_match(client)
        if duration:
            client.post(f"/api/matches/{match_id}/youtube/parts/1/duration", json={"duration_s": duration})
        _import(client, match_id, CSV)
        client.post(f"/matches/{match_id}/video/attach", files={"video_file": ("m.mp4", clip.read_bytes(), "video/mp4")})
        return client.get(f"/matches/{match_id}/analysis/result").text
    assert 'id="youtubeTimebaseNotice"' not in run(4.0)  # même vidéo : rien à signaler
    assert 'id="youtubeTimebaseNotice"' in run(30.0)  # durées différentes : à vérifier
    assert 'id="youtubeTimebaseNotice"' in run(None)  # durée jamais relevée : prudence


def test_coding_page_posts_single_link_duration_in_chromium():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright absent")
    from tests.test_coding_seek_uncalibrated_part_p2_220 import STUB
    client = _client()
    match_id = _youtube_match(client)
    html = client.get(f"/matches/{match_id}/codage").text
    posted = []

    def handle(route):
        url = route.request.url
        if "iframe_api" in url:
            return route.fulfill(body=STUB, content_type="text/javascript")
        if url == "http://aqua.test/codage":
            return route.fulfill(body=html, content_type="text/html")
        if "/youtube/parts/" in url:
            posted.append((url, route.request.post_data))
            return route.fulfill(body="{}", content_type="application/json")
        return route.fulfill(body="")
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:
            pytest.skip(f"chromium indisponible : {exc}")
        page = browser.new_page()
        page.route("**/*", handle)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto("http://aqua.test/codage")
        page.wait_for_timeout(300)
        page.evaluate("window.__yt.t=12")
        page.wait_for_timeout(300)
        assert not posted  # durée encore inconnue (0) : rien envoyé
        page.evaluate("window.__yt.d=1799.5")
        page.wait_for_timeout(600)
        now = page.evaluate("document.querySelector('#v') ? 1 : 0")
        browser.close()
    assert not errors, errors
    assert len(posted) == 1, posted  # une seule fois (durée déjà notée ensuite)
    assert posted[0][0].endswith(f"/api/matches/{match_id}/youtube/parts/1/duration")
    assert '"duration_s":1799.5' in posted[0][1]
    assert now == 1


def test_capture_page_notes_single_link_duration_once():
    import match_stats_routes as msr
    client = _client()
    match_id = _youtube_match(client)
    base = f"/matches/{match_id}/analysis/browser-capture"
    page = client.get(base).text
    assert "window.__ytPartDuration=d" in page and "youtube_part_duration" in page
    assert "f.append('youtube_part'," not in page  # lien unique : pas de numéro de partie
    client.post(base + "/session", data={"source_duration_seconds": "600", "youtube_part_duration": "0"})
    db, _ = _match(match_id)
    try:
        assert msr._youtube_parts(db, match_id) == []  # durée inconnue : rien noté
    finally:
        db.close()
    client.post(base + "/session", data={"source_duration_seconds": "600", "scope_mode": "manual",
                                         "analysis_scope_end_second": "600", "youtube_part_duration": "2400"})
    client.post(base + "/session", data={"source_duration_seconds": "600", "youtube_part_duration": "100"})
    db, match = _match(match_id)
    try:
        parts = msr._youtube_parts(db, match_id)
        assert len(parts) == 1 and parts[0]["duration_s"] == 2400  # jamais écrasée
        assert msr._video_duration(match, db) == 2400
    finally:
        db.close()
