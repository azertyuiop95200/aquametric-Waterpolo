"""P2-225 : la page « Interpréteur automatique » (/matches/{id}/autonomy) affichait en titre le code de niveau interne
« L1.7 — score validé par … » (jargon). Le titre est maintenant une phrase française ; les analyses déjà enregistrées
(« L1.7 — … », ancien « L1 — scoreboard + visual + audio evidence ») sont nettoyées à l'affichage."""
import json
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def test_engine_summary_has_no_internal_level_code():
    from services.autonomous_engine import build_auto_summary

    level = build_auto_summary([], [], [])["autonomy_level"]
    assert not level.startswith("L1") and "tableau d'affichage" in level


def test_stored_levels_are_cleaned_for_display():
    from main import _autonomy_level_fr

    old = "L1.7 — score validé par un tableau d'affichage stable + filtre ralentis / pauses + revue visuelle"
    assert _autonomy_level_fr(old).startswith("Score lu sur un tableau d'affichage stable")
    assert _autonomy_level_fr("L1 — scoreboard + visual + audio evidence").startswith("Tableau d'affichage")
    assert _autonomy_level_fr("L2 - autre niveau") == "Autre niveau"
    assert _autonomy_level_fr("") == "" and _autonomy_level_fr(None) == ""


def test_autonomy_page_title_without_level_code():
    from fastapi.testclient import TestClient

    from db import SessionLocal
    from main import app
    from models import AutonomousAnalysis, Match

    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2225-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    csv = "periode,chrono,equipe,joueur,type,issue\n1,7:30,A,4,tir,but\n"
    r = client.post("/stats/import/new", files=[("files", ("m.csv", csv.encode(), "text/csv"))],
                    data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "B"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/")[2])
    with SessionLocal() as db:
        assert db.get(Match, match_id)
        db.add(AutonomousAnalysis(match_id=match_id, status="complete", engine_version="autonomy-v0.1",
                                  ocr_available=False, observations_json="[]", periods_json="[]",
                                  summary_json=json.dumps({"autonomy_level": "L1.7 — score validé par un tableau "
                                                           "d'affichage stable + filtre ralentis / pauses + revue "
                                                           "visuelle", "scientific_honesty": "x"}),
                                  limitations_json="[]"))
        db.commit()
    page = client.get(f"/matches/{match_id}/autonomy")
    assert page.status_code == 200
    assert "L1.7" not in page.text
    assert "Score lu sur un tableau d" in page.text
