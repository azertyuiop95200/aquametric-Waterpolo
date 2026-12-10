"""P3-71 : page résultat et rapport portable — « score codé Granville 3 – 1 Rouen (? / 3 tirs) » : « ? » inexpliqué
et format différent du score. Maintenant « tirs ? – 3 (« ? » : non mesuré, seuls les buts sont codés) »."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

from main import app


def _match(client, csv):
    client.post("/register", data={"name": "C", "email": f"p371-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", csv.encode(), "text/csv"))],
                    data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "Adv"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].split("/")[2])


def test_unknown_shots_are_explained():
    client = TestClient(app)
    mid = _match(client, "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,4,tir,but\n1,6:00,A,5,tir,but\n"
                         "1,5:00,A,6,tir,but\n1,4:00,B,9,tir,arret\n2,4:00,B,9,tir,but\n2,3:00,B,8,tir,hors cadre\n")
    for path in ("/analysis/result", "/analysis/report.html"):
        page = client.get(f"/matches/{mid}{path}").text
        assert "tirs ? – 3 (« ? » : non mesuré, seuls les buts sont codés)" in page, path
        assert "? / 3 tirs" not in page


def test_known_shots_have_no_note():
    client = TestClient(app)
    mid = _match(client, "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,4,tir,but\n1,6:00,A,5,tir,arret\n"
                         "1,4:00,B,9,tir,arret\n")
    page = client.get(f"/matches/{mid}/analysis/result").text
    assert "tirs 2 – 1</span>" in page and "non mesuré, seuls" not in page
