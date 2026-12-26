"""P2-1187 : bandeau « statistiques codées » de la page du match : « 15 actions codées » comptait les 5 tirs au but
(le rapport dit « 10 événements + 5 tirs au but ») ; la séance et son score sont maintenant dits à part."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

H = 'Periode,Chrono,Equipe,Bonnet,Action,Issue,Situation\n'
ROWS = ['1,7:00,A,5,tir,but,', '2,5:00,B,4,tir,but,', 'TAB,,A,5,tir,but,tirs_au_but', 'TAB,,B,4,tir,arret,tirs_au_but',
        'TAB,,A,7,tir,but,tirs_au_but']
PLAIN = ['1,7:00,A,5,tir,but,', '2,5:00,B,4,tir,but,']


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "P", "email": f"p1187-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _import(client, rows):
    r = client.post("/stats/import/new", files=[("files", ("m.csv", (H + "\n".join(rows) + "\n").encode(), "text/csv"))],
                    data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return r.headers["location"].split("/")[2]


def test_match_page_counts_shootout_apart():
    client = _client()
    mid = _import(client, ROWS)
    html = client.get(f"/matches/{mid}").text
    assert "2 actions codées + 3 tirs au but (2 – 0, hors score) · score codé" in html
    assert "5 actions codées" not in html


def test_without_shootout_unchanged():
    client = _client()
    mid = _import(client, PLAIN)
    html = client.get(f"/matches/{mid}").text
    assert "2 actions codées · score codé" in html and "tirs au but" not in html.split("STATISTIQUES CODÉES")[1][:400]


def test_notice_json_separates_shootout():
    from db import SessionLocal
    from models import Match
    from services.coded_stats_notice import coded_stats_json
    client = _client()
    mid = _import(client, ROWS)
    db = SessionLocal()
    try:
        data = coded_stats_json(db, db.get(Match, int(mid)))
    finally:
        db.close()
    assert data["actions"] == 2 and data["shootout_shots"] == 3 and data["shootout_goals"] == {"A": 2, "B": 0}
