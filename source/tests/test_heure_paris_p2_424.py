"""P2-424 : heures enregistrées par le serveur (UTC) affichées sans fuseau dans l'historique des analyses, les jetons
de la station locale, la liste du Tracking 3D et le choix d'une tâche Tracking 3D (« 18:40 » lu comme l'heure de Paris
alors qu'il est 19:40 en hiver, 20:40 en été). Maintenant : heure de Paris (heure d'été comprise)."""
import os
import uuid
from datetime import datetime, timezone

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from services.rating_labels import heure_fr


def test_heure_fr_converts_utc_to_paris_with_dst():
    assert heure_fr(datetime(2026, 12, 14, 18, 40)) == "14/12/2026 19:40"            # naïf = UTC, hiver +1
    assert heure_fr(datetime(2026, 7, 1, 22, 30, tzinfo=timezone.utc)) == "02/07/2026 00:30"  # été +2, jour suivant
    assert heure_fr(datetime(2026, 12, 31, 23, 30), False) == "01/01/2027"
    assert heure_fr(None) == "" and heure_fr("2026-12-14") == ""


def test_heure_fr_without_timezone_database_says_utc(monkeypatch):
    import zoneinfo

    def missing(_key):
        raise zoneinfo.ZoneInfoNotFoundError("absent")
    monkeypatch.setattr(zoneinfo, "ZoneInfo", missing)
    assert heure_fr(datetime(2026, 12, 14, 18, 40)) == "14/12/2026 18:40 UTC"


def test_analysis_history_shows_paris_time():
    from fastapi.testclient import TestClient
    from db import SessionLocal
    from main import app
    from models import Match
    client = TestClient(app)
    client.post("/register", data={"name": "H", "email": f"p2424-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    csv = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,4,tir,but\n"
    r = client.post("/stats/import/new", files=[("files", ("m.csv", csv.encode(), "text/csv"))],
                    data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "Adv"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/")[2])
    from models import AnalysisJob
    with SessionLocal() as db:
        db.add(AnalysisJob(match_id=mid, stage="Test", status="completed", message="",
                           created_at=datetime(2026, 12, 14, 18, 40)))
        db.commit()
        assert db.get(Match, mid) is not None
    page = client.get("/analysis-history").text
    assert "14/12/2026 19:40" in page and "14/12/2026 18:40" not in page
    for path in ("/station", "/tracking-3d"):
        assert client.get(path).status_code == 200, path
