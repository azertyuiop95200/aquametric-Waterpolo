"""P2-219 : nouvelle analyse depuis des fichiers de stats AVEC le lien YouTube du match saisi dans le même formulaire.
Le lien (et les autres parties) était ignoré en silence par /stats/import/new : match sans vidéo, pas de lecteur pour
revoir les actions codées. Il est enregistré avant l'import (la colonne « partie » est lue) ; lien invalide = refus,
rien n'est créé."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from db import SessionLocal
from main import app
from models import Match

CSV = ("periode,chrono,equipe,joueur,type,issue,partie,video_s\n1,7:30,A,4,tir,but,1,40\n"
       "3,4:00,B,9,tir,but,2,50\n")


def _client():
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2219-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _post(client, **extra):
    data = {"team_name": "Granville", "category": "Women", "opponent": "Rivales", **extra}
    return client.post("/stats/import/new", files=[("files", ("ev.csv", CSV.encode(), "text/csv"))], data=data,
                       follow_redirects=False)


def test_youtube_links_entered_with_stats_files_are_kept_on_the_match():
    client = _client()
    r = _post(client, video_url="youtu.be/AAAAAAAAAAA", extra_video_urls="https://youtu.be/BBBBBBBBBBB (partie 2)")
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/")[2])
    with SessionLocal() as db:
        match = db.get(Match, match_id)
        assert match.video_source == "youtube" and "AAAAAAAAAAA" in match.video_url and not match.video_path
    coding = client.get(f"/matches/{match_id}/codage").text
    assert 'data-youtube-id="AAAAAAAAAAA"' in coding and "Partie 2" in coding
    # partie 2 existante mais non calée (durée de la partie 1 non relevée) : événement gardé (P1-317)
    assert client.get(f"/matches/{match_id}/report.json").json()["coded_stats"]["score"] == {"A": 1, "B": 1}


def test_stats_files_without_link_still_create_a_match_without_video():
    client = _client()
    r = _post(client)
    assert r.status_code == 303
    with SessionLocal() as db:
        match = db.get(Match, int(r.headers["location"].split("/")[2]))
        assert match.video_source == "none" and match.video_url == ""


def test_invalid_link_is_refused_and_nothing_is_created():
    client = _client()
    with SessionLocal() as db:
        before = db.scalar(select(func.count(Match.id)))
    assert _post(client, video_url="pas un lien").status_code == 400
    assert _post(client, extra_video_urls="https://youtu.be/BBBBBBBBBBB").status_code == 400
    assert _post(client, video_url="https://youtu.be/AAAAAAAAAAA",
                 extra_video_urls="https://example.com/x.mp4").status_code == 400
    with SessionLocal() as db:
        assert db.scalar(select(func.count(Match.id))) == before


def _browser_submit(accept: bool):
    """Formulaire réel dans Chromium : lien YouTube + fichier de stats choisis, clic sur « Analyser sur ordinateur »."""
    import pytest
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright absent")
    from pathlib import Path
    html = _client().get("/matches/new").text
    js = (Path(__file__).resolve().parents[1] / "static" / "analysis-input-mobile.js").read_text(encoding="utf-8")
    posts = []

    def handle(route):
        req = route.request
        if req.url.endswith("/static/analysis-input-mobile.js"):
            return route.fulfill(body=js, content_type="application/javascript")
        if req.method == "POST":
            posts.append((req.url.split("http://aqua.test", 1)[-1], req.headers.get("content-type", "")))
            return route.fulfill(body="ok")
        if req.url == "http://aqua.test/matches/new":
            return route.fulfill(body=html, content_type="text/html")
        return route.fulfill(body="")
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:  # navigateur non installé sur la machine de test
            pytest.skip(f"chromium indisponible : {exc}")
        page = browser.new_page()
        page.route("**/*", handle)
        page.goto("http://aqua.test/matches/new")
        page.fill("input[name=opponent]", "Rivales")
        page.fill("#desktopVideoUrl", "https://youtu.be/AAAAAAAAAAA")
        page.set_input_files("#statsFilesInput", files=[{"name": "ev.csv", "mimeType": "text/csv",
                                                          "buffer": CSV.encode()}])
        page.on("dialog", lambda d: d.accept() if accept else d.dismiss())
        page.click("#desktopAnalyzeSubmit")
        page.wait_for_timeout(800)
        browser.close()
    return posts


def test_link_button_with_chosen_stats_files_sends_them_after_confirmation():
    posts = _browser_submit(accept=True)
    assert len(posts) == 1 and posts[0][0] == "/stats/import/new" and posts[0][1].startswith("multipart/form-data")


def test_link_button_without_confirmation_saves_the_link_alone():
    posts = _browser_submit(accept=False)
    assert len(posts) == 1 and posts[0][0] == "/analysis/url/create"
