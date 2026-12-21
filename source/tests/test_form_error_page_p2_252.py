"""P2-252 : un formulaire envoyé par le navigateur reçoit une page d'erreur lisible (pas du JSON brut),
les appels API / fetch gardent la réponse JSON."""
import uuid

from fastapi.testclient import TestClient

from main import app

NAV = {"sec-fetch-mode": "navigate", "accept": "text/html,application/xhtml+xml",
       "referer": "http://testserver/matches/new"}


def _client():
    client = TestClient(app)
    email = f"p2252-{uuid.uuid4().hex[:10]}@example.com"
    r = client.post("/register", data={"name": "E", "email": email, "password": "password123"}, follow_redirects=False)
    assert r.status_code == 303
    return client


def _create(client, headers=None):
    return client.post("/matches", data={"team_name": f"Eq {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                         "video_url": "javascript:alert(1)"}, headers=headers or {},
                       follow_redirects=False)


def test_browser_form_error_is_an_html_page_with_back_link():
    client = _client()
    r = _create(client, NAV)
    assert r.status_code == 400
    assert r.headers["content-type"].startswith("text/html")
    assert 'id="formError"' in r.text
    assert "Seuls les liens vidéo http/https sont acceptés." in r.text
    assert 'href="/matches/new"' in r.text and "Revenir au formulaire" in r.text
    assert '{"detail"' not in r.text


def test_api_and_fetch_errors_stay_json():
    client = _client()
    r = _create(client)
    assert r.status_code == 400 and r.json()["detail"].startswith("Seuls les liens")
    r = _create(client, {"sec-fetch-mode": "cors", "accept": "text/html"})
    assert r.status_code == 400 and "detail" in r.json()


def test_missing_page_and_foreign_referer():
    client = _client()
    r = client.get("/matches/987654", headers={"sec-fetch-mode": "navigate", "referer": "https://evil.example/x"})
    assert r.status_code == 404 and 'id="formError"' in r.text
    assert "introuvable" in r.text and "evil.example" not in r.text
    assert 'href="/matches/new"' in r.text


def test_validation_error_names_missing_field():
    client = _client()
    r = client.post("/matches", data={"team_name": "X"}, headers=NAV, follow_redirects=False)
    assert r.status_code in (400, 422)
    assert 'id="formError"' in r.text


def test_unauthenticated_navigation_still_redirects_to_login():
    r = TestClient(app).get("/matches/new", headers=NAV, follow_redirects=False)
    assert r.status_code == 303 and "/login" in r.headers["location"]
