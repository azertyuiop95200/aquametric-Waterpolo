"""P2-245 : page résultat, « Chronologie codée » — une exclusion ou une perte de balle sans situation codée affichait
« Jeu placé (6c6) » (valeur par défaut des tirs) ; la gardienne d'un arrêt codé seul n'apparaissait pas."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CSV = ("periode,chrono,equipe,joueur,type,issue,gardienne,situation\n"
       "1,7:30,A,4,tir,but,,\n1,6:55,A,7,exclusion,,,\n1,6:00,B,3,perte,,,\n"
       "2,5:00,B,,tir,arret,1,\n2,4:00,B,7,exclusion,,,superiorite\n")


def _page():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2245-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "B"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/")[2])
    html = client.get(f"/matches/{match_id}/analysis/result").text
    table = html.split("Chronologie codée", 1)[1].split("</table>", 1)[0]
    return [re.sub(r"<[^>]+>", "|", row) for row in table.split("<tr>")[2:]]


def test_situation_only_for_shots_or_coded_situations():
    rows = _page()
    assert "Jeu placé" in rows[0]  # tir sans situation saisie = jeu placé (règle du rapport)
    assert "Jeu placé" not in rows[1] and "Jeu placé" not in rows[2]  # exclusion, perte : non codée
    assert "Supériorité" in rows[4] or "6c5" in rows[4]  # situation codée gardée


def test_keeper_of_a_coded_save_is_shown():
    rows = _page()
    assert "gardienne #1" in rows[3]
