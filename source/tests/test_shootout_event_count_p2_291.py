"""P2-291 : « 22 événements codés » à côté d'une « Chronologie codée (26 événements) » : les tirs au but sont dits."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

from main import app

CSV = (b"periode,chrono,equipe,joueur,type,issue\n1,7:00,A,4,tir,but\n1,6:00,B,5,tir,but\n"
       b"TAB,,A,4,tir,but\nTAB,,B,5,tir,arret\n")


def test_event_counts_name_shootout_shots():
    client = TestClient(app)
    client.post("/register", data={"name": "S", "email": f"so-{uuid.uuid4().hex[:8]}@e.com", "password": "password123"})
    r = client.post("/stats/import/new", data={"team_name": "A", "opponent": "B"},
                    files={"files": ("j.csv", CSV, "text/csv")}, follow_redirects=False)
    mid = int(re.search(r"/matches/(\d+)", r.headers["location"]).group(1))
    html = client.get(f"/matches/{mid}/analysis/result").text
    assert "2 événements codés + 2 tirs au but." in html
    assert "Codage : 2 événements + 2 tirs au but" in html
    assert "Chronologie codée (4 événements)" in html
    stats = client.get(f"/matches/{mid}/statistiques").text
    assert "<td>2 (hors séance de tirs au but)</td>" in stats


def test_no_shootout_no_mention():
    client = TestClient(app)
    client.post("/register", data={"name": "S", "email": f"so-{uuid.uuid4().hex[:8]}@e.com", "password": "password123"})
    r = client.post("/stats/import/new", data={"team_name": "A", "opponent": "B"},
                    files={"files": ("j.csv", CSV.split(b"TAB")[0], "text/csv")}, follow_redirects=False)
    mid = int(re.search(r"/matches/(\d+)", r.headers["location"]).group(1))
    html = client.get(f"/matches/{mid}/analysis/result").text
    assert "2 événements codés." in html and "tirs au but" not in html.split("Codage :")[1][:80]
