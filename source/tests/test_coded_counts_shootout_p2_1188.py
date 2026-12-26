"""P2-1188 : listes de matchs (tableau de bord, « Vos matchs », historique, équipe, bibliothèque) : « 5 actions codées »
comptait la séance de tirs au but ; même règle que le bandeau P2-1187 : « 2 actions codées + 3 tirs au but »."""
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
    client.post("/register", data={"name": "P", "email": f"p1188-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _import(client, rows):
    r = client.post("/stats/import/new", files=[("files", ("m.csv", (H + "\n".join(rows) + "\n").encode(), "text/csv"))],
                    data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return r.headers["location"].split("/")[2]


def test_lists_count_shootout_apart():
    client = _client()
    _import(client, ROWS)
    for url in ("/matches", "/dashboard", "/analysis-history"):
        html = client.get(url).text
        assert "2 actions codées + 3 tirs au but" in html, url
        assert "5 actions codées" not in html, url


def test_team_and_library_pages_count_shootout_apart():
    from db import SessionLocal
    from models import Match
    client = _client()
    mid = _import(client, ROWS)
    db = SessionLocal()
    try:
        team_id = db.get(Match, int(mid)).team_id
    finally:
        db.close()
    for url in (f"/teams/{team_id}", "/analysis-library"):
        html = client.get(url).text
        assert "2 actions codées + 3 tirs au but" in html, url
        assert "5 actions codées" not in html, url


def test_lists_without_shootout_unchanged():
    client = _client()
    _import(client, PLAIN)
    html = client.get("/matches").text
    assert "2 actions codées</a>" in html and "tirs au but" not in html


def test_coded_count_label_rules():
    from main import CodedCount
    assert CodedCount(1).label == "1 action codée" and CodedCount(4).label == "4 actions codées"
    only = CodedCount(0, 5)
    assert bool(only) and only.label == "5 tirs au but" and int(only) == 0
    assert CodedCount(10, 1).label == "10 actions codées + 1 tir au but"
    assert not CodedCount(0)
