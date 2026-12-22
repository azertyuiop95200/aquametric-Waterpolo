"""P2-1198 : une ligne chiffrée non reconnue d'un tableau de totaux par équipe (« Supériorités ; 7 ; 5 »,
« Possessions »…) disparaissait sans un mot ; le rapport disait ensuite « indicateur absent du tableau ». Elle est
maintenant dite « indicateur non reconnu, ignoré » ; score, périodes et lignes vides ne sont pas signalés."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

SHEET = ("Statistique;Sète;{team}\nButs;9;11\nP1;2;3\nP2;3;2\nP3;2;3\nP4;2;3\nTirs;25;30\nSupériorités;7;5\n"
         "Possessions;-;\nTotal;9;11\n")


def test_unknown_rows_reported_not_scores_or_periods():
    from analytics.team_sheet import read_team_sheet
    sheet = read_team_sheet(SHEET.replace("Sète", "A").format(team="B"))
    assert sheet is not None
    assert sheet["non_lus"] == ["« Supériorités » (7 / 5) : indicateur non reconnu, ignoré"]
    assert sheet["A"]["tirs"] == 25 and sheet["B"]["tirs"] == 30
    assert "superiorites" not in sheet["A"]


def test_stats_page_names_ignored_row():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21198-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Caen {uuid.uuid4().hex[:6]}"
    r = client.post("/stats/import/new", files=[("files", ("bilan.csv", SHEET.format(team=team).encode(), "text/csv"))],
                    data={"team_name": team, "category": "Women", "opponent": "Sète"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/")[2])
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", client.get(f"/matches/{mid}/statistiques").text))
    assert "Supériorités » (7 / 5) : indicateur non reconnu, ignoré" in text.replace("&#x27;", "'").replace("&quot;", '"')
    import io
    import zipfile
    from db import SessionLocal
    from match_stats_routes import append_statistics_to_zip
    from models import Match
    buf = io.BytesIO()
    with SessionLocal() as db:
        append_statistics_to_zip(buf, db, db.get(Match, mid), "x")
    readme = zipfile.ZipFile(buf).read("x/07_statistiques/README.txt").decode()
    assert "non lu (absent de ce fichier) : « Supériorités » (7 / 5) : indicateur non reconnu, ignoré" in readme


def test_unknown_column_reported_not_periods():
    from analytics.team_sheet import read_team_sheet
    sheet = read_team_sheet("Équipe;Buts;Tirs;Possessions;Q1;Q2;Q3;Q4\nA;9;25;30;2;3;2;2\nB;11;30;31;3;2;3;3\n")
    assert sheet["non_lus"] == ["colonne « Possessions » : indicateur non reconnu, ignoré"]
    assert sheet["A"] == {"buts": 9, "tirs": 25} and sheet["periodes"][4] == {"A": 2, "B": 3}
