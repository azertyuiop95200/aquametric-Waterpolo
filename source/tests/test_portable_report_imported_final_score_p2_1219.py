"""P2-1219 : rapport exporté (HTML) d'un codage arrêté à la mi-temps + feuille par joueuse du match entier : l'avertissement
« Périodes 3, 4 sans aucun événement codé » rappelle le score final importé (6 – 3) et sa source, comme l'en-tête (P2-1217)."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

EV = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,3,tir,but\n1,6:00,A,5,tir,arret\n1,5:00,B,7,tir,but\n2,7:00,A,3,tir,but\n"
SHEET = "Equipe;Numero;Nom;Buts;Tirs\n{t};3;Ana;4;8\n{t};5;Bea;2;5\nSète;7;Cy;3;9\n"


def _export(coding):
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21219-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Caen {uuid.uuid4().hex[:6]}"
    r = client.post("/stats/import/new", files=[("files", ("feuille.csv", SHEET.format(t=team).encode(), "text/csv"))],
                    data={"team_name": team, "category": "Women", "opponent": "Sète"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/")[2])
    r = client.post(f"/matches/{mid}/codage/import", data={"mode": "append"},
                    files=[("files", ("ev.csv", coding.encode(), "text/csv"))], follow_redirects=False)
    assert r.status_code == 303, r.text
    r = client.get(f"/matches/{mid}/analysis/report.html")
    assert r.status_code == 200, r.text[:500]
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", r.text))


def test_partial_coding_export_recalls_imported_final_score():
    t = _export(EV)
    assert "Périodes 3, 4 sans aucun événement codé" in t
    assert ("Score final 6 – 3 (feuille par joueuse importée), sans chronologie : les périodes non codées n’y sont pas détaillées."
            in t), t[:3000]


def test_full_coding_export_has_no_recall():
    t = _export(EV + "3,7:00,A,3,tir,but\n4,7:00,B,7,tir,but\n")
    assert "sans aucun événement codé" not in t and "les périodes non codées n’y sont pas détaillées" not in t
