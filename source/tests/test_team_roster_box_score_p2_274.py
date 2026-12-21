"""P2-274 : « Joueuses à ajouter à l'effectif » (fiche équipe) ignorait les joueuses lues dans une feuille de totaux seule
(aucune action codée) : une gardienne absente du codage n'était jamais proposée. Rien n'est ajouté sans confirmation."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CODED = "periode,chrono,equipe,joueur,type,issue,nom\n1,7:00,A,3,tir,but,Alice\n1,6:00,B,4,tir,but,\n"
BOX = "equipe,bonnet,nom,buts,tirs,arrets\nA,3,Alice,1,2,0\nA,1,Gabrielle Roy,0,0,9\nB,4,Rivale,1,2,0\n"


def test_box_score_players_proposed_for_roster():
    from fastapi.testclient import TestClient
    from main import app
    from db import SessionLocal
    from models import Match
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2274-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Dax {uuid.uuid4().hex[:6]}"
    ids = []
    for opp, name, content in (("Nice", "m.csv", CODED), ("Sète", "feuille.csv", BOX)):
        r = client.post("/stats/import/new", files=[("files", (name, content.encode(), "text/csv"))],
                        data={"team_name": team, "category": "Women", "opponent": opp}, follow_redirects=False)
        assert r.status_code == 303, r.text
        ids.append(int(r.headers["location"].split("/")[2]))
    with SessionLocal() as db:
        team_id = db.get(Match, ids[0]).team_id
    html = client.get(f"/teams/{team_id}").text
    sec = html[html.index('id="codedRoster"'):]
    sec = sec[:sec.index("</section>")]
    t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", sec))
    assert "lus dans 2 matchs codés ou importés" in t
    assert 'value="Gabrielle Roy"' in sec and 'name="cap_number" value="1"' in sec
    # Alice : lue dans les deux matchs, une seule proposition ; l'adversaire jamais proposée
    assert sec.count('name="cap_number" value="3"') == 1 and "#3 2 matchs" in t
    assert "Rivale" not in sec
