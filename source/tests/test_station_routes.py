"""Station d'analyse : le logiciel local envoie les résultats d'un match (jamais la vidéo) au compte en ligne."""
import json
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

from main import app

CSV = ("periode,chrono,equipe,joueur,type,issue,situation\n1,7:30,A,4,tir,but,jeu_place\n"
       "2,5:00,B,7,tir,but,penalty\n3,4:00,A,9,tir,but,superiorite\n")


def _client():
    client = TestClient(app)
    email = f"station-{uuid.uuid4().hex[:10]}@example.com"
    assert client.post("/register", data={"name": "Station", "email": email, "password": "password123"},
                       follow_redirects=False).status_code == 303
    return client


def _token(client):
    page = client.post("/station/tokens", data={"label": "PC du club"}).text   # redirection suivie : page /station
    token = re.search(r"<code>(aqs_[^<]+)</code>", page).group(1)
    assert token not in client.get("/station").text          # affichée une seule fois
    return token


def _payload(**extra):
    return dict({"station_key": "local-1-1700000000", "team_name": "Nice", "opponent": "Lille", "category": "Women",
                 "coding": {"csv": CSV, "team_a": "Nice", "team_b": "Lille", "category": "femmes"}}, **extra)


def test_online_import_with_station_key_creates_then_updates_one_match():
    online = _client()
    token = _token(online)
    anon = TestClient(app)
    assert anon.post("/api/station/import", json=_payload()).status_code == 401
    r = anon.post("/api/station/import", json=_payload(), headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["events"] == 3 and body["url"].endswith(f"/matches/{body['match_id']}/analysis/result")
    report = online.get(f"/matches/{body['match_id']}/statistiques").text
    assert "2 – 1" in report
    again = anon.post("/api/station/import", json=_payload(coding={"csv": CSV + "4,1:00,B,7,tir,but,jeu_place\n"}),
                      headers={"Authorization": f"Bearer {token}"}).json()
    assert again["match_id"] == body["match_id"] and again["events"] == 4      # même match mis à jour
    assert anon.post("/api/station/import", json={"station_key": "x", "opponent": "Lille"},
                     headers={"Authorization": f"Bearer {token}"}).status_code == 400    # rien à envoyer
    assert anon.post("/api/station/import", json=_payload(tracking={"frames": "x"}),
                     headers={"Authorization": f"Bearer {token}"}).status_code == 400
    other = _client()
    assert other.get(f"/matches/{body['match_id']}/analysis/result").status_code == 404
    token_id = re.search(r'/station/tokens/(\d+)/revoke', online.get("/station").text).group(1)
    online.post(f"/station/tokens/{token_id}/revoke")
    assert anon.post("/api/station/import", json=_payload(),
                     headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_local_software_sends_results_to_online_account(tmp_path, monkeypatch):
    online = _client()
    token = _token(online)
    local = _client()
    monkeypatch.setenv("AQUAMETRIC_LOCAL", "1")
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"secret_key": "x", "port": 8765}))
    monkeypatch.setenv("AQUAMETRIC_SETTINGS", str(settings))
    assert local.post("/station/config", data={"remote_url": "http://evil.example", "station_token": token}).status_code == 400
    assert local.post("/station/config", data={"remote_url": "https://site.example/", "station_token": token},
                      follow_redirects=False).status_code == 303
    assert json.loads(settings.read_text())["remote_url"] == "https://site.example"
    r = local.post("/stats/import/new", data={"team_name": "Nice", "category": "Women", "opponent": "Lille"},
                   files={"files": ("m.csv", CSV.encode(), "text/csv")}, follow_redirects=False)
    match_id = int(r.headers["location"].split("/")[2])
    assert f'/matches/{match_id}/station/send' in local.get(f"/matches/{match_id}/analysis/result").text
    sent = {}
    import httpx

    def fake_post(url, json=None, headers=None, timeout=None):     # le « site en ligne » = la même application
        sent["url"], sent["keys"] = url, sorted(json)
        resp = TestClient(app).post("/api/station/import", json=json, headers=headers)
        return httpx.Response(resp.status_code, json=resp.json(), headers={"content-type": "application/json"})
    monkeypatch.setattr(httpx, "post", fake_post)
    page = local.post(f"/matches/{match_id}/station/send").text     # redirection suivie : message sur /station
    assert sent["url"] == "https://site.example/api/station/import" and "coding" in sent["keys"]
    assert "video" not in " ".join(k for k in sent["keys"] if k != "video_url")
    assert "Envoyé : 3 événement(s) codé(s)" in page
    online_id = int(re.search(r"/matches/(\d+)/analysis/result", page).group(1))
    assert "2 – 1" in online.get(f"/matches/{online_id}/statistiques").text


def test_station_send_is_local_only():
    client = _client()
    assert client.post("/matches/1/station/send").status_code == 404
    assert 'id="stationTokens"' in client.get("/station").text and 'id="stationSend"' not in client.get("/station").text


def test_station_import_carries_period_and_pool_settings():
    """Match local de jeunes (4 x 7 min, chrono 6:45) sur un terrain de 25 m : réglages repris en ligne, pas recalculés
    sur 4 x 8 min / 30 m."""
    online = _client()
    token = _token(online)
    anon = TestClient(app)
    auth = {"Authorization": f"Bearer {token}"}
    csv = "periode,chrono,equipe,joueur,type,issue,situation\n1,6:45,A,4,tir,but,jeu_place\n"
    payload = _payload(category="Men", coding={"csv": csv, "team_a": "Nice", "team_b": "Lille", "category": "hommes"},
                       period_s=420, overtime_s=180, pool_length=25)
    r = anon.post("/api/station/import", json=payload, headers=auth)
    assert r.status_code == 200, r.text
    got = online.get(f"/api/matches/{r.json()['match_id']}/codage").json()
    assert got["duree_periode"] == 7 and got["duree_prolongation"] == 3 and got["longueur_terrain"] == 25.0
    report = online.get(f"/matches/{r.json()['match_id']}/statistiques").text
    assert "Périodes de 7:00" in report and "Terrain de 25 × 20 m (longueur réglée pour ce match)" in report
    assert anon.post("/api/station/import", json=dict(payload, pool_length=50), headers=auth).status_code == 400
    assert anon.post("/api/station/import", json=dict(payload, period_s=5000), headers=auth).status_code == 400
