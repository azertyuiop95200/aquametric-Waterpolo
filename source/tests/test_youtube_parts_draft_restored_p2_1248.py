"""P2-1248 : liens YouTube des parties (page de codage) refusés par le serveur (lien non YouTube, doublon, vidéo
déjà codée retirée) — « Revenir au formulaire » rechargeait la page de codage avec le volet refermé et la liste
enregistrée d'avant : les liens tapés (sur téléphone) étaient perdus. Le volet est rouvert, la liste tapée et la case
« Retirer… » rétablies une seule fois, avec un avis sans « fichiers à choisir » (le formulaire n'a pas de fichier)."""
import os
import uuid
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import pytest

pytest.importorskip("fastapi")

STATIC = Path(__file__).resolve().parents[1] / "static"
TYPED = "https://www.youtube.com/watch?v=abc\nhttps://example.com/partie2\nhttps://www.youtube.com/watch?v=def"


def _client_and_match():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21248-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": "https://www.youtube.com/watch?v=abc"},
                    follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    return client, match_id


def _error_page(client, match_id):
    r = client.post(f"/matches/{match_id}/youtube/parts",
                    headers={"accept": "text/html", "referer": f"http://testserver/matches/{match_id}/codage"},
                    data={"links": TYPED}, follow_redirects=False)
    assert r.status_code == 400, r.text
    return r.text


def test_youtube_parts_form_is_marked_and_error_page_points_back_to_coding():
    client, match_id = _client_and_match()
    coding = client.get(f"/matches/{match_id}/codage").text
    tag = coding[coding.index('id="ytPartsSave"') - 120:]
    tag = tag[tag.index("<form"):]
    assert "data-form-draft" in tag[:tag.index(">")]
    assert "/static/form-draft.js" in coding
    html = _error_page(client, match_id)
    assert f'id="formErrorBack" href="/matches/{match_id}/codage"' in html
    assert 'sessionStorage.setItem("aquametric.formErrorBack"' in html


def test_back_to_coding_restores_the_typed_links_once():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright absent")
    client, match_id = _client_and_match()
    coding_path = f"/matches/{match_id}/codage"
    page_html = client.get(coding_path).text
    error_html = _error_page(client, match_id)
    posts = []

    def handle(route):
        req = route.request
        path = req.url.split("http://aqua.test", 1)[-1].split("?")[0]
        if path.startswith("/static/") and (STATIC / path[len("/static/"):]).is_file():
            return route.fulfill(body=(STATIC / path[len("/static/"):]).read_bytes(),
                                 content_type="application/javascript" if path.endswith(".js") else "text/css")
        if req.method == "POST" and path.endswith("/youtube/parts"):
            posts.append(path)
            return route.fulfill(status=400, body=error_html, content_type="text/html")
        if path == coding_path:
            return route.fulfill(body=page_html, content_type="text/html")
        if path.startswith("/api/"):
            return route.fulfill(status=404, body="{}", content_type="application/json")
        return route.fulfill(body="", content_type="text/plain")

    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:  # navigateur non installé sur la machine de test
            pytest.skip(f"chromium indisponible : {exc}")
        context = browser.new_context(**p.devices["iPhone 13"])
        page = context.new_page()
        page.route("**/*", handle)
        page.goto(f"http://aqua.test{coding_path}")
        page.wait_for_load_state("load")
        page.evaluate("document.getElementById('ytPartsForm').open = true")
        page.fill("#ytPartsSave textarea[name=links]", TYPED)
        page.check("#ytPartsSave input[name=force]")
        page.click("#ytPartsSave button[type=submit]")
        page.wait_for_selector("#formErrorBack")
        page.click("#formErrorBack")
        page.wait_for_load_state("load")
        page.wait_for_timeout(400)
        state = page.evaluate("""() => ({
            open: document.getElementById('ytPartsForm').open,
            links: document.querySelector('#ytPartsSave textarea[name=links]').value,
            force: document.querySelector('#ytPartsSave input[name=force]').checked,
            note: (document.querySelector('#ytPartsSave #formDraftRestored') || {}).textContent || ''})""")
        page.reload()
        page.wait_for_load_state("load")
        page.wait_for_timeout(200)
        after_reload = page.evaluate("[document.getElementById('ytPartsForm').open, "
                                     "document.querySelector('#ytPartsSave textarea[name=links]').value]")
        browser.close()
    assert posts == [f"/matches/{match_id}/youtube/parts"]
    assert state["open"] is True
    assert state["links"] == TYPED and state["force"] is True
    assert "Saisie de l’envoi précédent rétablie" in state["note"]
    assert "Fichiers" not in state["note"]
    assert after_reload[0] is False and after_reload[1] != TYPED  # rétabli une seule fois
