"""P1-316 : match créé depuis une feuille de totaux par joueuse seule (feuille officielle : équipe, bonnet, buts, tirs…).
Le rapport statistique disait « Aucun codage statistique ni événement vérifié… toutes les statistiques ci-dessous sont
non mesurées… importez un fichier de stats » alors que la feuille importée (buts 5 – 3) est affichée en fin de rapport ;
la page résultat disait « Pas encore de codage… en important un fichier de stats » juste au-dessus de la feuille."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

from main import app

SHEET = "equipe,bonnet,buts,tirs,exclusions\nA,4,3,6,1\nA,7,2,3,0\nB,5,1,4,2\nB,9,2,5,1\n"


def _sheet_only_match():
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p1316-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("feuille.csv", SHEET.encode(), "text/csv"))],
                    data={"team_name": "Granville", "category": "Women", "opponent": "Rivales"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    return client, int(r.headers["location"].split("/")[2])


def test_stats_report_banner_describes_the_imported_sheet():
    client, match_id = _sheet_only_match()
    html = client.get(f"/matches/{match_id}/statistiques").text
    assert "seule une feuille de totaux par joueuse est importée" in html
    assert "4 joueuses ; buts Granville 5 – 3 Rivales" in html
    assert "toutes les statistiques ci-dessous sont non mesurées" not in html
    assert 'id="feuilleTotaux"' in html


def test_result_page_does_not_ask_to_import_an_already_imported_sheet():
    client, match_id = _sheet_only_match()
    html = client.get(f"/matches/{match_id}/analysis/result").text
    assert 'id="boxOnlyNote"' in html and 'id="boxScoreSummary"' in html
    assert "Pas encore de codage : le rapport statistique se construit" not in html


def test_tagged_event_pages_and_json_point_to_the_imported_sheet():
    client, match_id = _sheet_only_match()
    for page in ("report", "intelligence", "tactics", ""):
        html = client.get(f"/matches/{match_id}/{page}".rstrip("/")).text
        assert "Feuille de totaux importée (4 joueuses) · buts Granville 5 – 3 Rivales" in html, page
        assert f'href="/matches/{match_id}/statistiques"' in html, page
    coded = client.get(f"/matches/{match_id}/report.json").json()["coded_stats"]
    assert coded["actions"] == 0 and coded["players"] == 4 and coded["score"] == {"A": 5, "B": 3}


def test_export_readme_says_the_report_rests_on_the_sheet():
    import io
    import zipfile
    client, match_id = _sheet_only_match()
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/matches/{match_id}/analysis/export.zip").content))
    readme = next(z.read(n).decode() for n in z.namelist() if n.endswith("07_statistiques/README.txt"))
    assert "repose sur la feuille de totaux importée seule" in readme
    assert "repose sur les événements vérifiés" not in readme


def test_one_team_sheet_shows_unknown_goals_for_the_absent_team():
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p1316c-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    sheet = "Team,Cap,Goals,Shots,EF\nA,4,3,6,1\nA,7,2,3,0\nA,9,0,2,0\n"
    r = client.post("/stats/import/new", files=[("files", ("feuille.csv", sheet.encode(), "text/csv"))],
                    data={"team_name": "Granville", "category": "Women", "opponent": "Rivales"},
                    follow_redirects=False)
    match_id = int(r.headers["location"].split("/")[2])
    html = client.get(f"/matches/{match_id}/statistiques").text
    assert "3 joueuses ; buts Granville 5 – ? Rivales" in html and "équipe absente de la feuille" in html
    assert "buts Granville 5 – 0" not in html
