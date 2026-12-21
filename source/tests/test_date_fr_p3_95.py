"""P3-95 : dates de match et d'export écrites à la française (« 05/12/2026 », pas « 2026-12-05 »)."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

from services.rating_labels import date_fr


def test_date_fr():
    assert date_fr("2026-12-05") == "05/12/2026"
    assert date_fr("2026-12-05T18:30:00Z") == "05/12/2026 18:30"
    assert date_fr("J3 — samedi") == "J3 — samedi" and date_fr(None) == "" and date_fr("") == ""


def test_pages_du_match_date_francaise():
    from main import app
    c = TestClient(app)
    c.post("/register", data={"name": "D", "email": f"d{uuid.uuid4().hex[:8]}@example.com", "password": "password123"})
    csv = "periode,chrono,equipe,joueur,type,issue\n1,7:30,A,4,tir,but\n"
    r = c.post("/stats/import/new", data={"team_name": f"Eq {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                          "category": "Men", "match_date": "2026-12-05"},
               files={"files": ("m.csv", csv.encode(), "text/csv")}, follow_redirects=False)
    assert r.status_code == 303
    mid = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    from db import SessionLocal
    from models import Match
    with SessionLocal() as db:
        m = db.get(Match, mid)
        m.match_date = "2026-12-05"
        db.commit()
    for url in (f"/matches/{mid}/analysis/result", f"/matches/{mid}/analysis/report.html", f"/matches/{mid}", "/matches"):
        page = c.get(url)
        assert page.status_code == 200, url
        assert "05/12/2026" in page.text and "2026-12-05" not in page.text.split("<body", 1)[-1].replace('value="2026-12-05"', ""), url
    assert "Export du " in c.get(f"/matches/{mid}/analysis/report.html").text


def test_autres_pages_rendues_sans_erreur_avec_date():
    """date_fr est disponible dans tous les environnements Jinja des gabarits modifiés (aucune page cassée)."""
    from main import app
    c = TestClient(app)
    c.post("/register", data={"name": "D", "email": f"d{uuid.uuid4().hex[:8]}@example.com", "password": "password123"})
    csv = "periode,chrono,equipe,joueur,type,issue\n1,7:30,A,4,tir,but\n"
    r = c.post("/stats/import/new", data={"team_name": f"Eq {uuid.uuid4().hex[:6]}", "opponent": "Adv", "category": "Men"},
               files={"files": ("m.csv", csv.encode(), "text/csv")}, follow_redirects=False)
    mid = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    from db import SessionLocal
    from models import Match
    with SessionLocal() as db:
        db.get(Match, mid).match_date = "2026-12-05"
        db.commit()
    for url in ("/calendar", "/my-team", "/analysis-history", "/analysis-library",
                f"/analysis/video-session-elite?match_id={mid}", f"/matches/{mid}/intelligence", "/dashboard"):
        page = c.get(url)
        assert page.status_code == 200, (url, page.status_code)
        assert "05/12/2026" in page.text and "2026-12-05" not in page.text, url
