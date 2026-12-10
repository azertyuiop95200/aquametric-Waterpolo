"""P2-218 : `/matches/{id}/report.json` d'un match créé depuis des fichiers de stats renvoie le codage (comme le bandeau
HTML P1-308) au lieu d'un seul « Score tagué —–— » ; inconnu = null ; aucun codage = clé nulle."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

from main import app

CSV = """periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2
1,7:30,A,4,tir,but,jeu_place,4,10,
1,6:55,B,7,tir,arret,jeu_place,6,8,
2,5:00,B,7,tir,but,jeu_place,5,10,
3,4:00,A,5,tir,but,contre_attaque,2,10,
4,3:00,A,3,perte,,,,,
"""


def _client():
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2218-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def test_report_json_points_to_coded_stats():
    client = _client()
    r = client.post("/stats/import/new", files=[("files", ("match.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "Rivales"},
                    follow_redirects=False)
    match_id = int(r.headers["location"].split("/")[2])
    coded = client.get(f"/matches/{match_id}/report.json").json()["coded_stats"]
    assert coded["actions"] == 5
    assert coded["score"] == {"A": 2, "B": 1}
    assert coded["report_url"] == f"/matches/{match_id}/statistiques"
    assert [(t["goals"], t["shots"]) for t in coded["shots_by_team"]] == [(2, 2), (1, 2)]


def test_report_json_without_coding_has_null_coded_stats():
    client = _client()
    r = client.post("/matches", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                      "video_url": "https://www.youtube.com/watch?v=AAAAAAAAAAA"},
                    follow_redirects=False)
    match_id = int(re.search(r"/matches/(\d+)", r.headers["location"]).group(1))
    assert client.get(f"/matches/{match_id}/report.json").json()["coded_stats"] is None


def test_performance_api_points_to_coded_stats():
    client = _client()
    r = client.post("/stats/import/new", files=[("files", ("match.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "Rivales"},
                    follow_redirects=False)
    match_id = int(r.headers["location"].split("/")[2])
    data = client.get(f"/api/matches/{match_id}/performance").json()
    assert data["team_performance"]["event_count"] == 0
    assert data["coded_stats"]["actions"] == 5 and data["coded_stats"]["score"] == {"A": 2, "B": 1}
