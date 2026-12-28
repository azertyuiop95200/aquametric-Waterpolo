"""P1-1580 : journal à temps vidéo gardé (P1-1467), puis actions DATÉES ajoutées (« Ajouter ») : avant, le journal gardé était
oublié sans un mot (bouton « Dater » disparu, ses actions jamais datées ; score « feuille par joueuse » faux). Désormais il
reste gardé, et sa datation complète les actions ajoutées (« Ajouter ») au lieu de les effacer (« Remplacer »)."""
import csv
import io
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient
from sqlalchemy import select

import match_stats_routes as msr
import video_action_routes
from db import SessionLocal
from main import app
from match_stats_models import MatchBoxScore, MatchStatCoding
from tests.tiny_video import tiny_mp4

JOURNAL = "video_s,equipe,joueur,type,issue\n20,Granville,4,tir,but\n100,Lille,7,tir,arret\n"
READINGS = [{"second": float(t), "period": 1, "clock_seconds": 480 - t, "ocr_confidence": .9} for t in range(0, 200, 5)]
TIMED = "periode,chrono,equipe,joueur,type,issue\n3,7:00,Lille,9,tir,but\n"


def test_actions_datees_ajoutees_puis_journal_date_en_ajouter(monkeypatch):
    monkeypatch.setattr(video_action_routes, "upload_analysis_background", lambda *a, **k: None)
    client = TestClient(app)
    client.post("/register", data={"name": "C", "email": f"p1580-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"}, follow_redirects=False)
    r = client.post("/matches", data={"team_name": "Granville", "opponent": f"Lille {uuid.uuid4().hex[:5]}"},
                    files=[("video_file", ("m.mp4", tiny_mp4(63), "video/mp4")),
                           ("files", ("journal.csv", JOURNAL.encode(), "text/csv"))], follow_redirects=False)
    mid = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    r = client.post(f"/matches/{mid}/codage/import", data={"mode": "ajouter"},
                    files=[("files", ("q3.csv", TIMED.encode(), "text/csv"))])
    assert r.status_code == 200
    page = client.get(f"/matches/{mid}/statistiques").text
    assert 'id="videoJournalPending"' in page and "journal.csv" in page  # toujours gardé

    monkeypatch.setattr(msr, "_scoreboard_readings", lambda db, m: READINGS)
    assert "Dater les actions du journal au tableau" in client.get(f"/matches/{mid}/statistiques").text
    r = client.post(f"/matches/{mid}/codage/journal-video", follow_redirects=False)
    assert r.status_code == 303
    with SessionLocal() as db:
        coding = db.scalar(select(MatchStatCoding).where(MatchStatCoding.match_id == mid))
        rows = list(csv.DictReader(io.StringIO(coding.csv_text)))
        assert db.scalar(select(MatchBoxScore).where(MatchBoxScore.match_id == mid)) is None
    assert sorted((r["periode"], r["chrono"], r["type"], r["issue"]) for r in rows) == [
        ("1", "6:20", "tir", "arret"), ("1", "7:40", "tir", "but"), ("3", "7:00", "tir", "but")]
    page = client.get(f"/matches/{mid}/statistiques").text
    assert 'id="videoJournalPending"' not in page
    assert client.post(f"/matches/{mid}/codage/journal-video", follow_redirects=False).status_code == 404


def test_actions_importees_en_remplacer_oublient_le_journal(monkeypatch):
    monkeypatch.setattr(video_action_routes, "upload_analysis_background", lambda *a, **k: None)
    client = TestClient(app)
    client.post("/register", data={"name": "C", "email": f"p1580b-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"}, follow_redirects=False)
    r = client.post("/matches", data={"team_name": "Granville", "opponent": f"Lille {uuid.uuid4().hex[:5]}"},
                    files=[("video_file", ("m.mp4", tiny_mp4(63), "video/mp4")),
                           ("files", ("journal.csv", JOURNAL.encode(), "text/csv"))], follow_redirects=False)
    mid = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    client.post(f"/matches/{mid}/codage/import", data={"mode": "remplacer"},
                files=[("files", ("q3.csv", TIMED.encode(), "text/csv"))])
    assert 'id="videoJournalPending"' not in client.get(f"/matches/{mid}/statistiques").text  # P1-1467 inchangé


def test_pas_de_score_final_tire_du_journal_non_date(monkeypatch):
    """P2-1581 : avant « Dater », l'en-tête disait « Score final 1 – 0 (feuille par joueuse importée) » : totaux du journal non daté,
    pas une feuille importée, et sans le but de Lille codé en Q3."""
    monkeypatch.setattr(video_action_routes, "upload_analysis_background", lambda *a, **k: None)
    client = TestClient(app)
    client.post("/register", data={"name": "C", "email": f"p1581-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"}, follow_redirects=False)
    r = client.post("/matches", data={"team_name": "Granville", "opponent": f"Lille {uuid.uuid4().hex[:5]}"},
                    files=[("video_file", ("m.mp4", tiny_mp4(63), "video/mp4")),
                           ("files", ("journal.csv", JOURNAL.encode(), "text/csv"))], follow_redirects=False)
    mid = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    client.post(f"/matches/{mid}/codage/import", data={"mode": "ajouter"},
                files=[("files", ("q3.csv", TIMED.encode(), "text/csv"))])
    page = client.get(f"/matches/{mid}/statistiques").text
    assert "(feuille par joueuse importée), sans chronologie" not in page
    assert 'id="videoJournalPending"' in page
