"""P1-591 : durée de période (ou de prolongation) réglée hors de la liste de la page de codage (7 min 30 importée,
10 min…) gardée et sélectionnée. Avant, la liste déroulante n'avait que 8/7/6/5 min : aucune option sélectionnée, le
navigateur prenait la première (8 min) et le premier enregistrement du codage écrasait la vraie durée — chronos
recalculés sur 8 min, rapport faux, sans aucun message."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def _client_and_match(period):
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p1591-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    csv_text = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,4,tir,but\n1,6:00,B,5,tir,arret\n"
    r = client.post("/stats/import/new", files=[("files", ("m.csv", csv_text.encode(), "text/csv"))],
                    data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "B",
                          "duree_periode": period}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return client, int(r.headers["location"].split("/")[2])


def _selected(html, select_id):
    block = re.search(rf'<select id="{select_id}".*?</select>', html, re.S).group(0)
    chosen = re.findall(r'<option value="([^"]*)"[^>]*\bselected\b', block)
    assert len(chosen) == 1, block
    return chosen[0]


def test_imported_period_outside_list_survives_coding_save():
    client, match_id = _client_and_match("7:30")
    assert client.get(f"/api/matches/{match_id}/codage").json()["duree_periode"] == 7.5
    html = client.get(f"/matches/{match_id}/codage").text
    value = _selected(html, "perLen")
    assert "7 min 30 (réglée)" in html
    got = client.get(f"/api/matches/{match_id}/codage").json()
    # ce que la page envoie à l'enregistrement : la valeur de l'option sélectionnée
    r = client.post(f"/api/matches/{match_id}/codage", json={"events": got["events"], "equipes": got["equipes"],
                                                             "duree_periode": value, "duree_prolongation": "",
                                                             "revision": got["revision"]})
    assert r.status_code == 200, r.text
    assert client.get(f"/api/matches/{match_id}/codage").json()["duree_periode"] == 7.5


def test_listed_period_unchanged():
    client, match_id = _client_and_match("7")
    html = client.get(f"/matches/{match_id}/codage").text
    assert _selected(html, "perLen") == "7" and "(réglée)" not in html
    assert _selected(html, "otLen") == ""
