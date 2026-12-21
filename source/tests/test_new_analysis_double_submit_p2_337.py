"""P2-337 : double clic sur un bouton d'envoi de « Nouvelle analyse ».

Avant : aucun garde-fou ; deux clics rapprochés envoyaient deux formulaires → deux matchs identiques créés (et deux
analyses vidéo lancées pour un import). Après : un seul envoi par chargement de page (réinitialisé au retour arrière).
Formulaire réel dans Chromium, réponses du serveur retardées pour laisser le temps au 2ᵉ clic.
"""
import os
import time
import uuid
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import pytest
from fastapi.testclient import TestClient

from main import app


def _page_html():
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2337-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client.get("/matches/new").text


def _clicks(selector, prepare, clicks=2):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright absent")
    html = _page_html()
    js = (Path(__file__).resolve().parents[1] / "static" / "analysis-input-mobile.js").read_text(encoding="utf-8")
    posts = []

    def handle(route):
        req = route.request
        if req.url.endswith("/static/analysis-input-mobile.js"):
            return route.fulfill(body=js, content_type="application/javascript")
        if req.method == "POST":
            posts.append(req.url.split("http://aqua.test", 1)[-1])
            time.sleep(0.4)   # serveur lent (téléversement / création) : la page est encore affichée
            return route.fulfill(body="ok")
        if req.url == "http://aqua.test/matches/new":
            return route.fulfill(body=html, content_type="text/html")
        return route.fulfill(body="")
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:
            pytest.skip(f"chromium indisponible : {exc}")
        page = browser.new_page()
        page.route("**/*", handle)
        page.goto("http://aqua.test/matches/new")
        page.fill("input[name=opponent]", "Rivales")
        prepare(page)
        # clics espacés de 120 ms (vrai double clic), la page attend encore la réponse du 1ᵉʳ envoi
        page.evaluate("([sel, n]) => { for (let i = 0; i < n; i++) setTimeout(() => document.querySelector(sel).click(), 120 * i); }",
                      [selector, clicks])
        page.wait_for_timeout(1500)
        browser.close()
    return posts


def test_double_click_on_link_button_sends_one_form():
    posts = _clicks("#desktopAnalyzeSubmit", lambda page: page.fill("#desktopVideoUrl", "https://youtu.be/AAAAAAAAAAA"))
    assert posts == ["/analysis/url/create"]


def test_triple_click_on_stats_button_sends_one_form():
    def prepare(page):
        page.set_input_files("#statsFilesInput", files=[{"name": "ev.csv", "mimeType": "text/csv",
                                                          "buffer": b"periode,chrono,equipe,type,issue\n1,7:00,A,tir,but\n"}])
    posts = _clicks("#statsFilesSubmit", prepare, clicks=3)
    assert posts == ["/stats/import/new"]
