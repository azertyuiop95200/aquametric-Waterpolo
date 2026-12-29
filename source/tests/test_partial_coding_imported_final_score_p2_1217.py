"""P2-1217 : codage arrêté à la mi-temps (2 – 1) ajouté à une feuille par joueuse / un tableau d'équipes du match entier (6 – 3) :
l'en-tête disait seulement « Score partiel : périodes 3, 4 sans aucun événement codé » ; le score final importé n'apparaissait
qu'en fin de rapport. Rappelé dans l'en-tête, avec sa source, sans rien compléter."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

EV = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,3,tir,but\n1,6:00,A,5,tir,arret\n1,5:00,B,7,tir,but\n2,7:00,A,3,tir,but\n"
SHEET = "Equipe;Numero;Nom;Buts;Tirs\n{t};3;Ana;4;8\n{t};5;Bea;2;5\nSète;7;Cy;3;9\n"


def _report(files, coding=EV):
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21217-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Caen {uuid.uuid4().hex[:6]}"
    r = client.post("/stats/import/new", files=[("files", (n, c.format(t=team).encode(), "text/csv")) for n, c in files],
                    data={"team_name": team, "category": "Women", "opponent": "Sète"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/")[2])
    if coding:
        r = client.post(f"/matches/{mid}/codage/import", data={"mode": "append"},
                        files=[("files", ("ev.csv", coding.encode(), "text/csv"))], follow_redirects=False)
        assert r.status_code == 303, r.text
    html = client.get(f"/matches/{mid}/statistiques").text
    html = re.sub(r"(?s)<(style|script)[^>]*>.*?</\1>", "", html)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).replace("&#x27;", "'")


def test_player_sheet_final_score_in_partial_banner():
    t = _report([("feuille.csv", SHEET)])
    assert ("Score partiel : périodes 3, 4 sans aucun événement codé. Score final 6 – 3 (feuille par joueuse importée), sans "
            "chronologie : les périodes non codées n'y sont pas détaillées.") in t, t


def test_team_sheet_goals_without_player_named_as_source():
    t = _report([("feuille.csv", SHEET), ("bilan.csv", "Statistique;{t};Sète\nButs;7;3\n")])
    # P3-1932 : le tableau d'équipes reste la source dite ; la feuille par joueuse (6 – 3) est rappelée
    assert ("Score final 7 – 3 (tableau d'équipes importé, qui compte aussi des buts sans joueuse ; feuille par joueuse : "
            "6 – 3), sans chronologie") in t, t


def test_team_sheet_alone():
    t = _report([("bilan.csv", "Statistique;{t};Sète\nButs;6;3\nTirs;13;9\n")])
    assert "Score final 6 – 3 (tableau d'équipes importé), sans chronologie" in t, t


def test_full_coding_no_banner():
    full = EV + "3,7:00,A,3,tir,but\n4,7:00,B,7,tir,but\n"
    t = _report([("feuille.csv", SHEET)], coding=full)
    assert "Score partiel" not in t and "Score final 6 – 3 (feuille" not in t


def test_analysis_page_hero_score_recalls_imported_final():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21217b-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Caen {uuid.uuid4().hex[:6]}"
    r = client.post("/stats/import/new", files=[("files", ("feuille.csv", SHEET.format(t=team).encode(), "text/csv"))],
                    data={"team_name": team, "category": "Women", "opponent": "Sète"}, follow_redirects=False)
    mid = int(r.headers["location"].split("/")[2])
    client.post(f"/matches/{mid}/codage/import", data={"mode": "append"},
                files=[("files", ("ev.csv", EV.encode(), "text/csv"))], follow_redirects=False)
    t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", client.get(f"/matches/{mid}/analysis/result").text))
    assert ("score codé partiel : périodes 3, 4 non codées · score final 6 – 3 (feuille par joueuse importée), sans chronologie"
            in t), t[:3000]
