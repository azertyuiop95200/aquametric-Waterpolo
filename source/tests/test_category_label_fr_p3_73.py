"""P3-73 : la catégorie enregistrée (« Women ») s'affiche en français sur la page résultat, la page de
capture d'onglet et le rapport portable."""
import uuid

from fastapi.testclient import TestClient

from main import app


def test_category_shown_in_french_on_result_capture_and_portable():
    client = TestClient(app)
    assert client.post("/register", data={"name": "E", "email": f"p373-{uuid.uuid4().hex[:8]}@example.com",
                                          "password": "password123"}, follow_redirects=False).status_code == 303
    r = client.post("/analysis/url/create", data={"team_name": f"Eq {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "category": "Women", "input_device": "desktop",
                                                  "video_url": "https://www.youtube.com/watch?v=abcdefghijk"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    result = client.get(f"/matches/{match_id}/analysis/result").text
    assert '<span class="chip">Féminin</span>' in result
    capture = client.get(f"/matches/{match_id}/analysis/browser-capture").text
    assert "· Féminin." in capture and "· Women." not in capture
    portable = client.get(f"/matches/{match_id}/analysis/report.html").text
    assert "· Féminin</p>" in portable


def test_capture_scope_label_in_french_p3_75():
    client = TestClient(app)
    assert client.post("/register", data={"name": "E", "email": f"p375-{uuid.uuid4().hex[:8]}@example.com",
                                          "password": "password123"}, follow_redirects=False).status_code == 303
    r = client.post("/analysis/url/create", data={"team_name": f"Eq {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "input_device": "desktop",
                                                  "video_url": "https://www.youtube.com/watch?v=abcdefghijk"},
                    follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    for mode, label in [("auto", "automatique"), ("manual", "plage horaire précise"),
                        ("multiple", "plusieurs matchs, plage à choisir")]:
        page = client.get(f"/matches/{match_id}/analysis/browser-capture", params={"scope_mode": mode}).text
        assert f"Portée : {label}." in page and "Portée: " not in page
