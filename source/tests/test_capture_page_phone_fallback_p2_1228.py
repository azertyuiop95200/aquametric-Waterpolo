"""P2-1228 : page de capture d'un lien YouTube ouverte sur téléphone / tablette (pas de partage d'onglet). Avant : seulement
« Utilise un navigateur desktop compatible ou l’import vidéo », sans lien pour reprendre sur ordinateur ni pour importer le fichier
du match. Maintenant : bloc ``#captureUnsupported`` (copier le lien de la page, lien vers l'import du fichier qui ouvre
``#attachVideoDetails`` sur la page résultat)."""
import os
import uuid

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

LINKS = "\n".join(f"Q{q} https://youtu.be/abcdefghij{q}" for q in range(1, 3))


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21228-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _match(client, links="https://youtu.be/abcdefghij1"):
    r = client.post("/analysis/url/create", data={"team_name": f"Caen {uuid.uuid4().hex[:6]}", "opponent": "Sète",
                                                  "video_url": links, "input_device": "phone"}, follow_redirects=False)
    assert r.status_code == 303
    return int(r.headers["location"].split("/")[2])


def test_capture_page_has_actionable_phone_fallback():
    client = _client()
    mid = _match(client)
    page = client.get(f"/matches/{mid}/analysis/browser-capture").text
    assert 'id="captureUnsupported" hidden' in page  # caché tant que le navigateur sait partager un onglet
    assert 'id="copyCaptureLink"' in page
    assert f'id="importMatchFileLink" href="/matches/{mid}/analysis/result#attachVideoDetails"' in page
    assert "navigateur desktop compatible" not in page
    # Le lien d'import mène bien à un formulaire d'import du fichier du match, qui s'ouvre sur cette ancre.
    result = client.get(f"/matches/{mid}/analysis/result").text
    assert 'id="attachVideoDetails"' in result and 'id="attachMatchVideo"' in result
    assert "location.hash==='#attachVideoDetails'" in result
    # Match en plusieurs liens : le bloc est aussi sur la page d'une partie (le lien copié garde ?partie=).
    multi = _match(client, LINKS)
    assert 'id="captureUnsupported"' in client.get(f"/matches/{multi}/analysis/browser-capture?partie=1").text


def test_phone_fallback_shown_in_browser_without_tab_sharing():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright absent")
    client = _client()
    mid = _match(client)
    capture = client.get(f"/matches/{mid}/analysis/browser-capture").text
    result = client.get(f"/matches/{mid}/analysis/result").text
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:
            pytest.skip(f"chromium indisponible : {exc}")
        page = browser.new_page()
        # Téléphone : aucune API de partage d'écran.
        page.add_init_script("try{delete MediaDevices.prototype.getDisplayMedia}catch(e){}")

        def handle(route):
            url = route.request.url
            if url.startswith(f"http://app.test/matches/{mid}/analysis/browser-capture"):
                route.fulfill(body=capture, content_type="text/html")
            elif url.startswith(f"http://app.test/matches/{mid}/analysis/result"):
                route.fulfill(body=result, content_type="text/html")
            else:
                route.fulfill(body="")
        page.route("**/*", handle)
        page.goto(f"http://app.test/matches/{mid}/analysis/browser-capture")
        page.wait_for_selector("#captureUnsupported:not([hidden])")
        assert page.is_disabled("#startCapture")
        assert "ordinateur" in page.inner_text("#permissionState")
        page.click("#copyCaptureLink")
        page.wait_for_function("document.getElementById('copyCaptureState').textContent.length>0")
        state = page.inner_text("#copyCaptureState")
        assert "ordinateur" in state
        page.click("#importMatchFileLink")
        page.wait_for_url("**/analysis/result#attachVideoDetails")
        page.wait_for_function("document.getElementById('attachVideoDetails').open===true")
        browser.close()
