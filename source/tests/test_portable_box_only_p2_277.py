"""P2-277 : le rapport portable (``/analysis/report.html``) d'un match à feuille de totaux seule affichait un tableau
« Statistiques confirmées » entièrement « Non mesuré » au-dessus de la feuille (buts 3 – 1) : il dit maintenant qu'aucun
événement n'est confirmé et renvoie vers la feuille importée, comme pour un match codé (P2-243)."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

FA = "bonnet,nom,buts,tirs\n3,Alice,2,4\n5,Léa,1,3\n"
FB = "bonnet,nom,buts,tirs\n4,Rivale,1,5\n7,Autre,0,1\n"


def test_portable_report_points_to_box_score():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2277-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("Rouen.csv", FA.encode(), "text/csv")),
                                                ("files", ("Nice.csv", FB.encode(), "text/csv"))],
                    data={"team_name": "Rouen", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    mid = int(r.headers["location"].split("/")[2])
    html = client.get(f"/matches/{mid}/analysis/report.html").text
    assert 'id="noConfirmedStats"' in html and 'href="#boxScoreSummary"' in html
    assert 'id="boxScoreSummary"' in html
    head = html[html.index("Statistiques confirmées dans le dossier"):html.index('id="boxScoreSummary"')]
    assert "Non mesuré" not in head
