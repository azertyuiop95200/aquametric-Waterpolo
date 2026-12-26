"""P2-1201 : rapport exporté (HTML / 01_report du .zip) d'un match dont la donnée est un tableau de totaux par équipe :
le tableau n'y apparaissait pas (« Aucun score final… ne peut être déduit »). Score, score par période et indicateurs y
sont maintenant, tels qu'importés (« – » = absent, jamais 0)."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def _text(h):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h))


def test_portable_report_lists_team_sheet():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21201-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Caen {uuid.uuid4().hex[:6]}"
    sheet = f"Statistique;Sète;{team}\nButs;9;11\nP1;2;3\nP2;3;2\nP3;2;3\nP4;2;3\nTirs;25;30\nArrêts;;6\n"
    r = client.post("/stats/import/new", files=[("files", ("bilan.csv", sheet.encode(), "text/csv"))],
                    data={"team_name": team, "category": "Women", "opponent": "Sète"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/")[2])
    html = client.get(f"/matches/{mid}/analysis/report.html").text
    assert 'id="teamSheetReport"' in html
    t = _text(html)
    assert f"Score {team} 11 – 9 Sète (tel qu’importé, sans joueuses ni chronologie)." in t
    assert "P1 3 – 2 · P2 2 – 3 · P3 3 – 2 · P4 3 – 2" in t
    assert "Tirs 30 25" in t
    assert "Arrêts gardienne 6 –" in t  # absent pour Sète : « – », jamais 0
    assert "Score final 11 – 9 : celui du tableau de totaux par équipe importé" in t
    assert "Aucun score final ou taux d’efficacité global ne peut être déduit" not in t


def test_portable_report_without_team_sheet_unchanged():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21201b-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new",
                    files=[("files", ("m.csv", b"periode,chrono,equipe,joueur,type,issue\n1,7:00,A,3,tir,but\n", "text/csv"))],
                    data={"team_name": "Rouen", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    mid = int(r.headers["location"].split("/")[2])
    assert 'id="teamSheetReport"' not in client.get(f"/matches/{mid}/analysis/report.html").text
