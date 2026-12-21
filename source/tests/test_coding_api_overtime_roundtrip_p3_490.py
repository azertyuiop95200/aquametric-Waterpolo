"""P3-490 : GET /api/matches/{id}/codage renvoie « duree_prolongation » vide quand aucune prolongation n'est réglée
(« = période » de la page de codage). Avant, la durée de la période était renvoyée : renvoyer tel quel le codage lu
(aller-retour GET → POST d'un client de l'API) enregistrait une prolongation de 8:00 que personne n'avait réglée, et
le rapport statistique affichait « Périodes de 8:00, prolongations de 8:00 (paramètre du codage) »."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def _client_and_match():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p3490-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    csv_text = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,4,tir,but\n1,6:00,B,5,tir,arret\n"
    r = client.post("/stats/import/new", files=[("files", ("m.csv", csv_text.encode(), "text/csv"))],
                    data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "B"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    return client, int(r.headers["location"].split("/")[2])


def _roundtrip(client, match_id):
    got = client.get(f"/api/matches/{match_id}/codage").json()
    keys = ("events", "equipes", "categorie", "duree_periode", "duree_prolongation", "longueur_terrain", "revision")
    r = client.post(f"/api/matches/{match_id}/codage", json={k: got[k] for k in keys})
    assert r.status_code == 200, r.text
    return got


def test_unset_overtime_stays_unset_after_roundtrip():
    client, match_id = _client_and_match()
    got = _roundtrip(client, match_id)
    assert got["duree_periode"] == 8 and got["duree_prolongation"] == ""
    again = client.get(f"/api/matches/{match_id}/codage").json()
    assert again["duree_prolongation"] == ""
    html = client.get(f"/matches/{match_id}/statistiques").text
    assert "prolongations de" not in html and "Périodes de 8:00" not in html


def test_set_overtime_is_returned_and_kept():
    client, match_id = _client_and_match()
    got = client.get(f"/api/matches/{match_id}/codage").json()
    got.update(duree_periode="7", duree_prolongation="3")
    keys = ("events", "equipes", "categorie", "duree_periode", "duree_prolongation", "longueur_terrain", "revision")
    assert client.post(f"/api/matches/{match_id}/codage", json={k: got[k] for k in keys}).status_code == 200
    got = _roundtrip(client, match_id)
    assert got["duree_periode"] == 7 and got["duree_prolongation"] == 3
    assert client.get(f"/api/matches/{match_id}/codage").json()["duree_prolongation"] == 3
    assert "prolongations de 3:00" in client.get(f"/matches/{match_id}/statistiques").text
