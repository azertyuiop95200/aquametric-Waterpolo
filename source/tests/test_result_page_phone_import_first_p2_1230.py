"""P2-1230 : page résultat d'un match YouTube ouverte sur téléphone (pas de partage d'onglet). Avant : bouton principal
« Analyser le lien (partage d’onglet, sur ordinateur) » / « Capturer la partie N », import du fichier replié et secondaire.
Maintenant : note ``#phoneCaptureNote`` affichée, volet ``#attachVideoDetails`` ouvert, bouton d'import principal, bouton de
capture secondaire marqué « (sur ordinateur) ». Sur ordinateur : rien ne change."""
import os
import uuid

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

LINKS = "\n".join(f"Q{q} https://youtu.be/abcdefghil{q}" for q in range(1, 3))


def _result_page(links, device="phone"):
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21230-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/analysis/url/create", data={"team_name": f"Caen {uuid.uuid4().hex[:6]}", "opponent": "Sète",
                                                  "video_url": links, "input_device": device}, follow_redirects=False)
    mid = int(r.headers["location"].split("/")[2])
    return mid, client.get(f"/matches/{mid}/analysis/result").text


def test_result_page_has_hidden_phone_note():
    _, page = _result_page("https://youtu.be/abcdefghil1")
    assert 'id="phoneCaptureNote" hidden' in page
    assert "P2-1230" in page


def _render(page_html, mid, secure, display_media):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright absent")
    origin = "http://localhost:9" if secure else "http://app.test"
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:
            pytest.skip(f"chromium indisponible : {exc}")
        page = browser.new_page()
        if not display_media:
            page.add_init_script("try{delete MediaDevices.prototype.getDisplayMedia}catch(e){}")
        page.route("**/*", lambda route: route.fulfill(body=page_html, content_type="text/html")
                   if "/analysis/result" in route.request.url else route.fulfill(body=""))
        page.goto(f"{origin}/matches/{mid}/analysis/result")
        state = page.evaluate("""() => ({
            note: !document.getElementById('phoneCaptureNote').hidden,
            open: document.getElementById('attachVideoDetails').open,
            capture: document.getElementById('captureTabLink').className + '|' + document.getElementById('captureTabLink').textContent,
            parts: [...document.querySelectorAll('#youtubeParts a[href*="browser-capture"]')].map(a => a.textContent),
            submit: document.querySelector('#attachMatchVideo button[type=submit]').className,
            noteBeforeButton: !!(document.getElementById('phoneCaptureNote').compareDocumentPosition(
                document.getElementById('captureTabLink')) & Node.DOCUMENT_POSITION_FOLLOWING),
        })""")
        browser.close()
    return state


def test_phone_puts_file_import_first():
    mid, page = _result_page(LINKS)
    s = _render(page, mid, secure=True, display_media=False)
    assert s["note"] and s["open"] and s["noteBeforeButton"]
    assert "secondary" in s["capture"] and "Capturer la partie 1 (sur ordinateur)" in s["capture"]
    assert "secondary" not in s["submit"]
    assert s["parts"] and all(t.endswith("(sur ordinateur)") for t in s["parts"])


def test_desktop_unchanged():
    mid, page = _result_page("https://youtu.be/abcdefghil1", device="desktop")
    s = _render(page, mid, secure=True, display_media=True)
    assert not s["note"] and not s["open"]
    assert "secondary" not in s["capture"].split("|")[0] and "partage d’onglet, sur ordinateur" in s["capture"]
    assert "secondary" in s["submit"]
    assert not any("ordinateur" in t for t in s["parts"])
