"""P2-276 : la page principale du rapport (``/matches/{id}/analysis/result``) d'un match à feuille de totaux seule
n'affichait aucun score dans l'en-tête et l'étape 2 disait « Code le match… ou importe un fichier de stats » comme si
rien n'était importé. En-tête : « 3 – 1 feuille de totaux importée » si la feuille donne les buts de chaque joueuse des
deux équipes ; étape 2 faite, avec ce qui manque (chronologie)."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

FA = "bonnet,nom,buts,tirs\n3,Alice,2,4\n5,Léa,1,3\n"
FB = "bonnet,nom,buts,tirs\n4,Rivale,1,5\n7,Autre,0,1\n"


def _page(files):
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2276-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", (n, x.encode(), "text/csv")) for n, x in files],
                    data={"team_name": "Rouen", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/")[2])
    return client.get(f"/matches/{mid}/analysis/result").text


def test_result_page_hero_and_step_for_box_only_match():
    html = _page([("Rouen.csv", FA), ("Nice.csv", FB)])
    assert '<p class="hero-score" id="heroScore"><b>3 – 1</b> <small id="heroScoreBox">' in html
    assert 'id="stepStatsBox">Feuille de totaux importée (4 joueuses)' in html
    assert "Code le match pendant la lecture de la vidéo, ou importe un fichier de stats" not in html
    assert '<li class="step done" id="stepStats">' in html


def test_result_page_no_hero_when_one_team_missing():
    html = _page([("Rouen.csv", FA)])
    assert 'id="heroScoreBox"' not in html
    assert 'id="stepStatsBox"' in html
