"""P3-81 : un score « 1 – 0 » d'un codage d'une seule équipe (P1-318) est marqué dans « Vos matchs » et la fiche équipe :
l'équipe sans aucune action codée a un score non mesuré."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

ONE_SIDE = ("periode,chrono,equipe,joueur,type,issue\n1,7:00,A,3,tir,but\n2,6:00,A,3,tir,arret\n"
            "3,6:00,A,3,tir,arret\n4,6:00,A,3,tir,arret\n")


def test_lists_mark_silent_team():
    from fastapi.testclient import TestClient
    from main import app
    from db import SessionLocal
    from models import Match
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p381-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", ONE_SIDE.encode(), "text/csv"))],
                    data={"team_name": "Lyon", "category": "Women", "opponent": "Lille"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    with SessionLocal() as db:
        team_id = db.get(Match, int(r.headers["location"].split("/")[2])).team_id
    # P3-1197 : aussi l'historique des analyses et « Mon équipe » (onglet « Matchs analysés »).
    for url in ("/matches", f"/teams/{team_id}", "/dashboard", "/analysis-history", "/my-team"):
        html = client.get(url).text
        m = re.search(r'<small class="muted" data-silent-team>(.*?)</small>', html)
        assert m and m.group(1) == "Lille : aucune action codée, score non mesuré", url
