"""P3-2073 (sonde 647 `sonde_youtube_capture.py --parties 2 --lille-saut --tableaux mt-ecart --feuilles ecart`) : feuille de
totaux par joueuse ET tableau de totaux par équipe importés, sans codage : la page Statistiques disait « Aucun codage action par
action pour ce match : seule une feuille de totaux par joueuse est importée », alors que le tableau d'équipes l'est aussi."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

from main import app

SHEET = "equipe,bonnet,buts,tirs\nA,4,2,3\nB,9,1,1\n"
TEAM = "Statistique;Granville;Rivales\nButs;2;1\n"


def _match(client):
    client.post("/register", data={"name": "Coach", "email": f"p32073-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("feuille.csv", SHEET.encode(), "text/csv"))],
                    data={"team_name": "Granville", "category": "Women", "opponent": "Rivales"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].split("/")[2])


def test_feuille_et_tableau_d_equipes_dits_tous_les_deux():
    client = TestClient(app)
    mid = _match(client)
    html = client.get(f"/matches/{mid}/statistiques").text
    assert "seule une feuille de totaux par joueuse est importée" in html  # feuille seule : inchangé
    r = client.post(f"/matches/{mid}/codage/import", data={"mode": "ajouter"},
                    files=[("files", ("equipes.csv", TEAM.encode(), "text/csv"))])
    assert r.status_code == 200, r.text
    html = client.get(f"/matches/{mid}/statistiques").text
    assert "seule une feuille de totaux par joueuse est importée" not in html
    assert ("Aucun codage action par action pour ce match : seuls une feuille de totaux par joueuse (2 joueuses ; buts "
            "Granville 2 – 1 Rivales") in html, html[html.find("Aucun codage"):][:400]
    assert ("et un tableau de totaux par équipe sont importés, détaillés en fin de rapport (« Feuille de match importée », "
            "« Tableau de totaux par équipe importé »)") in html
