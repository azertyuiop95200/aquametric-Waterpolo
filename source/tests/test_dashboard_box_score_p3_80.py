"""P3-80 : « Reprendre une analyse » (tableau de bord) ne disait rien d'un match dont la seule donnée est une feuille
de totaux par joueuse importée ; il l'indique comme la liste « Vos matchs »."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

BOX = "equipe,bonnet,nom,buts,tirs\nA,3,Alice,2,5\nA,5,Léa,0,1\nB,4,Rivale,1,2\n"


def test_dashboard_mentions_box_score():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p380-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("feuille.csv", BOX.encode(), "text/csv"))],
                    data={"team_name": "Brest", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    html = client.get("/dashboard").text
    assert "feuille de totaux (3 joueuses)" in html
