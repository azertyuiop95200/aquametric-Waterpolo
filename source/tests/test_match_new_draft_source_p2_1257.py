"""P2-1257 : « Nouvelle analyse » avec un fichier vidéo refusé (illisible, incomplet…) : « Revenir au formulaire »
rétablissait les équipes mais remettait la source sur « lien » (sélecteurs sans attribut name, non gardés) : le champ
fichier à rechoisir était masqué. La source choisie (ordinateur et téléphone) est désormais rétablie."""
import os
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from main import app

STATIC = Path(__file__).resolve().parents[1] / "static"
FAKE = b"\x00\x00\x00\x18ftypmp42" + os.urandom(2048)


def _client():
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21257-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _run(device: str):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright absent")
    client = _client()
    form_html = client.get("/matches/new").text
    r = client.post("/matches", headers={"accept": "text/html", "referer": "http://testserver/matches/new"},
                    data={"team_name": "Granville", "opponent": "Lille", "video_url": ""},
                    files={"video_file": ("match.mp4", FAKE, "video/mp4")}, follow_redirects=False)
    assert r.status_code == 400 and "« match.mp4 »" in r.text, r.text
    error_html = r.text
    posts = []

    def handle(route):
        req = route.request
        path = req.url.split("http://aqua.test", 1)[-1].split("?")[0]
        if path.startswith("/static/") and (STATIC / path[len("/static/"):]).is_file():
            return route.fulfill(body=(STATIC / path[len("/static/"):]).read_text(encoding="utf-8"),
                                 content_type="application/javascript" if path.endswith(".js") else "text/css")
        if req.method == "POST":
            posts.append(path)
            return route.fulfill(status=400, body=error_html, content_type="text/html")
        if path == "/matches/new":
            return route.fulfill(body=form_html, content_type="text/html")
        return route.fulfill(body="")

    source, file_input, submit = (("#phoneSource", "#phoneVideoFile", "#phoneAnalyzeSubmit") if device == "phone"
                                  else ("#desktopSource", "#desktopVideoFile", "#desktopFileSubmit"))
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:  # navigateur non installé sur la machine de test
            pytest.skip(f"chromium indisponible : {exc}")
        context = browser.new_context(**(p.devices["iPhone 13"] if device == "phone" else {"viewport": {"width": 1280, "height": 900}}))
        page = context.new_page()
        page.route("**/*", handle)
        page.goto("http://aqua.test/matches/new")
        page.wait_for_load_state("load")
        mode = page.query_selector(f'[data-analysis-mode="{device}"]')
        if mode and mode.get_attribute("aria-pressed") != "true":
            mode.click()
        page.fill("input[name=team_name]", "Granville")
        page.fill("input[name=opponent]", "Lille")
        page.select_option(source, "file")
        page.set_input_files(file_input, files=[{"name": "match.mp4", "mimeType": "video/mp4", "buffer": FAKE}])
        page.click(submit)
        page.wait_for_load_state("load")
        page.click("#formErrorBack")
        page.wait_for_load_state("load")
        page.wait_for_timeout(300)
        state = page.evaluate(f"""() => ({{
            team: document.querySelector('input[name=team_name]').value,
            source: document.querySelector('{source}').value,
            fileVisible: !!document.querySelector('{file_input}').offsetParent,
            fileEnabled: !document.querySelector('{file_input}').disabled}})""")
        browser.close()
    assert posts == ["/matches"]
    return state


@pytest.mark.parametrize("device", ["phone", "desktop"])
def test_back_after_refused_video_restores_the_file_source(device):
    state = _run(device)
    assert state["team"] == "Granville"
    assert state["source"] == "file"
    assert state["fileVisible"] and state["fileEnabled"]
