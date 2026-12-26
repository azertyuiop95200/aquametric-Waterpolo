"""P2-1220 : deux feuilles par joueuse SANS colonne équipe ni nom d'équipe (« feuille1.csv », « feuille2.csv ») : le choix
« équipe de ces fichiers » valait pour tous les fichiers (les deux feuilles mises à la même équipe, ou refus). Une équipe
déclarée par fichier (`equipes_fichiers` = « nom=A|B ») ; jamais devinée."""
import os
import re
import uuid

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

F1 = "Numero;Nom;Buts;Tirs\n3;Ana;4;8\n5;Bea;2;5\n"
F2 = "Numero;Nom;Buts;Tirs\n7;Cy;3;9\n9;Di;1;4\n"


def test_parse_and_lookup():
    from analytics.app_bridge import FileTeams, declared_file_teams, parse_declared_teams, team_for
    said = parse_declared_teams(["feuille1.csv=A", "feuille2.csv=b", "", "autre.csv="])
    assert said == {"feuille1.csv": "A", "feuille2.csv": "B"}
    ft = declared_file_teams(None, said)
    assert isinstance(ft, FileTeams) and bool(ft)
    assert team_for(ft, "feuille2.csv") == "B" and team_for(ft, "match.zip › feuille1.csv") == "A"
    assert team_for(ft, "autre.csv") is None and team_for(declared_file_teams("A", said), "autre.csv") == "A"
    assert declared_file_teams("B", {}) == "B" and team_for("B", "x.csv") == "B"
    with pytest.raises(ValueError):
        parse_declared_teams(["feuille1.csv=C"])
    with pytest.raises(ValueError):
        parse_declared_teams(["feuille1.csv=A", "feuille1.csv=B"])


def test_box_parse_files_per_file_team():
    from analytics import box_score
    from analytics.app_bridge import declared_file_teams
    rows, errors = box_score.parse_files([("feuille1.csv", F1), ("feuille2.csv", F2)],
                                         file_team=declared_file_teams(None, {"feuille1.csv": "A", "feuille2.csv": "B"}))
    assert not errors, errors
    assert sorted((r["equipe"], r["buts"]) for r in rows) == [("A", 2), ("A", 4), ("B", 1), ("B", 3)]


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21220-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def test_import_two_sheets_one_team_each():
    client = _client()
    team = f"Caen {uuid.uuid4().hex[:6]}"
    files = [("files", ("feuille1.csv", F1.encode(), "text/csv")), ("files", ("feuille2.csv", F2.encode(), "text/csv"))]
    pre = client.post("/stats/import/preview", files=files, data={"team_name": team, "opponent": "Sète"}).json()
    assert pre["equipe_a_preciser"] == ["feuille1.csv", "feuille2.csv"], pre
    pre = client.post("/stats/import/preview", files=files, data={
        "team_name": team, "opponent": "Sète", "equipes_fichiers": ["feuille1.csv=A", "feuille2.csv=B"]}).json()
    assert pre["equipe_a_preciser"] == [], pre
    r = client.post("/stats/import/new", files=files, data={
        "team_name": team, "category": "Women", "opponent": "Sète",
        "equipes_fichiers": ["feuille1.csv=A", "feuille2.csv=B"]}, follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/")[2])
    html = client.get(f"/matches/{mid}/analysis/result").text
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))
    assert "6 – 4" in text, text[:2000]


def test_bad_declared_team_refused_before_creating():
    client = _client()
    r = client.post("/stats/import/new", files=[("files", ("feuille1.csv", F1.encode(), "text/csv"))], data={
        "team_name": "Caen x", "category": "Women", "opponent": "Sète", "equipes_fichiers": ["feuille1.csv=Z"]},
        follow_redirects=False)
    assert r.status_code == 400


def test_action_journals_per_file_team():
    from analytics.app_bridge import declared_file_teams, merge_csv_files
    ev1 = "periode,chrono,joueur,type,issue\n1,7:00,3,tir,but\n"
    ev2 = "periode,chrono,joueur,type,issue\n1,6:00,7,tir,arret\n"
    _, rows, errors, _ = merge_csv_files([("journal1.csv", ev1), ("journal2.csv", ev2)],
                                         file_team=declared_file_teams(None, {"journal1.csv": "A", "journal2.csv": "B"}))
    assert not errors, errors
    assert sorted((r["equipe"], r["joueur"]) for r in rows) == [("A", "3"), ("B", "7")]
