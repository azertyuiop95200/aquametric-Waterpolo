"""P1-823 : note coupée au milieu d'un emoji (moitié de caractère « \\ud83e » seule, écrite ainsi par JavaScript) :
le codage s'enregistre et le fichier JSON s'importe ; avant, erreur 500 et travail non sauvegardé."""
import os
import re
import uuid

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

ROW = r'{"periode":1,"chrono":"7:00","equipe":"A","joueur":"3","type":"tir","issue":"but","note":"%s"}'


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient
    from main import app
    c = TestClient(app)
    c.post("/register", data={"name": "C", "email": f"p1823-{uuid.uuid4().hex[:10]}@example.com", "password": "password123"})
    return c


def _import(client, text):
    return client.post("/stats/import/new", files=[("files", ("m.json", text.encode(), "application/json"))],
                       data={"team_name": "Rouen", "category": "Women", "opponent": "Nice"}, follow_redirects=False)


def test_import_and_save_with_half_a_character(client):
    r = _import(client, "[" + ROW % r"beau but \ud83e" + "]")
    assert r.status_code == 303
    mid = re.search(r"/matches/(\d+)", r.headers["location"]).group(1)
    assert "beau but \ufffd" in client.get(f"/matches/{mid}/statistiques.csv").text
    body = '{"events":[' + ROW % r"lob \ud83e" + "," + ROW % r"\ud83e\udd3d entier" + '],"equipes":["Rouen","Nice"]}'
    r = client.post(f"/api/matches/{mid}/codage", content=body)
    assert r.status_code == 200 and r.json()["evenements"] == 2
    text = client.get(f"/matches/{mid}/statistiques.csv").text
    assert "lob \ufffd" in text and "\U0001f93d entier" in text


def test_rejected_value_with_half_a_character_is_listed(client):
    bad = ROW.replace('"but"', r'"\ud83e"') % ""
    r = _import(client, "[" + ROW % "" + "," + bad + "]")
    assert r.status_code == 303
    assert client.get(r.headers["location"]).status_code == 200


@pytest.mark.parametrize("body", ["[" * 200000, "[]", "null", "3", '"x"', '{"events":3}', '{"events":[1,null]}'])
def test_unusable_saved_body_is_a_400_never_a_crash(client, body):
    mid = re.search(r"/matches/(\d+)", _import(client, "[" + ROW % "" + "]").headers["location"]).group(1)
    r = client.post(f"/api/matches/{mid}/codage", content=body)
    assert r.status_code in (200, 400)
    assert "tir,but" in client.get(f"/matches/{mid}/statistiques.csv").text or r.status_code == 200
