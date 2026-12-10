"""P2-275 : l'en-tête du rapport statistique d'un match à feuille de totaux seule affichait « – – – » alors que la feuille
donne les buts des deux équipes (bandeau et listes : « 3 – 1 »). Il affiche la somme des lignes de la feuille, marquée
« feuille de totaux » ; rien si une équipe manque ou si une ligne n'a pas de buts."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

FA = "bonnet,nom,buts,tirs\n3,Alice,2,4\n5,Léa,1,3\n"
FB = "bonnet,nom,buts,tirs\n4,Rivale,1,5\n7,Autre,0,1\n"


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2275-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _header(client, files):
    r = client.post("/stats/import/new", files=[("files", (n, x.encode(), "text/csv")) for n, x in files],
                    data={"team_name": "Rouen", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    html = client.get(r.headers["location"]).text
    return html[html.index('<div class="score">'):html.index("</header>")]


def test_header_shows_box_score_goals():
    head = _header(_client(), [("Rouen.csv", FA), ("Nice.csv", FB)])
    assert '<span class="num">3 – 1 <span class="sub" id="scoreFeuille"' in head
    assert "feuille de totaux" in head


def test_header_without_other_team_keeps_dashes():
    head = _header(_client(), [("Rouen.csv", FA)])
    assert 'id="scoreFeuille"' not in head
    assert "– – –" in head
