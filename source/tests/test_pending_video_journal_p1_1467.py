"""P1-1467 : vidéo + journal daté par le seul temps vidéo (CSV `video_s`, timeline) envoyés ENSEMBLE à la création.

Avant : l'analyse n'ayant pas encore lu le tableau, les actions étaient comptées sans date (feuille par joueuse et
tableau d'équipes tirés du journal) et la page disait « … puis réimporter ce fichier » : le fichier envoyé était perdu,
à retrouver et réimporter à la main. Désormais il est gardé ; quand l'analyse a lu le tableau, la page Statistiques
propose de le dater en un clic (même import, période et chrono lus au tableau).
"""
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
from match_stats_models import MatchBoxScore, MatchStatCoding, MatchTeamSheet
from tests.tiny_video import tiny_mp4

JOURNAL = "video_s,equipe,joueur,type,issue\n20,Granville,4,tir,but\n100,Lille,7,tir,arret\n"
# Lectures de l'analyse : Q1 qui tourne depuis 8:00 à 0 s, une toutes les 5 s.
READINGS = [{"second": float(t), "period": 1, "clock_seconds": 480 - t, "ocr_confidence": .9} for t in range(0, 200, 5)]


def _client(monkeypatch):
    monkeypatch.setattr(video_action_routes, "upload_analysis_background", lambda *a, **k: None)
    client = TestClient(app)
    client.post("/register", data={"name": "C", "email": f"p1467-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"}, follow_redirects=False)
    return client


def _create(client, journal=JOURNAL):
    r = client.post("/matches", data={"team_name": "Granville", "opponent": f"Lille {uuid.uuid4().hex[:5]}"},
                    files=[("video_file", ("m.mp4", tiny_mp4(63), "video/mp4")),
                           ("files", ("journal.csv", journal.encode(), "text/csv"))], follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].split("/matches/")[1].split("/")[0])


def test_journal_garde_puis_date_en_un_clic_quand_le_tableau_est_lu(monkeypatch):
    client = _client(monkeypatch)
    mid = _create(client)
    page = client.get(f"/matches/{mid}/statistiques").text
    assert 'id="videoJournalPending"' in page and "Journal à temps vidéo gardé" in page and "journal.csv" in page
    assert "/codage/journal-video" not in page  # pas encore de bouton : tableau non lu
    assert client.post(f"/matches/{mid}/codage/journal-video", follow_redirects=False).status_code == 409
    with SessionLocal() as db:  # actions comptées sans date (comportement P1-941 inchangé avant l'analyse)
        assert db.scalar(select(MatchBoxScore).where(MatchBoxScore.match_id == mid)) is not None

    monkeypatch.setattr(msr, "_scoreboard_readings", lambda db, m: READINGS)
    page = client.get(f"/matches/{mid}/statistiques").text
    assert "Dater les actions du journal au tableau" in page and f'action="/matches/{mid}/codage/journal-video"' in page
    result = client.get(f"/matches/{mid}/analysis/result").text  # aussi sur la page résultat de l'analyse
    assert 'id="videoJournalPending"' in result and "Dater les actions du journal au tableau" in result
    r = client.post(f"/matches/{mid}/codage/journal-video", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/matches/{mid}/statistiques?import=1"
    with SessionLocal() as db:
        coding = db.scalar(select(MatchStatCoding).where(MatchStatCoding.match_id == mid))
        rows = list(csv.DictReader(io.StringIO(coding.csv_text)))
        # sans feuille ni tableau tirés du journal non daté (sinon comptés à côté du codage)
        assert db.scalar(select(MatchBoxScore).where(MatchBoxScore.match_id == mid)) is None
        assert db.scalar(select(MatchTeamSheet).where(MatchTeamSheet.match_id == mid)) is None
    assert sorted((r["periode"], r["chrono"], r["type"], r["issue"]) for r in rows) == [
        ("1", "6:20", "tir", "arret"), ("1", "7:40", "tir", "but")]
    page = client.get(f"/matches/{mid}/statistiques").text
    assert 'id="videoJournalPending"' not in page  # plus rien en attente
    assert client.post(f"/matches/{mid}/codage/journal-video", follow_redirects=False).status_code == 404


def test_journal_avec_chrono_non_garde_et_autre_compte_refuse(monkeypatch):
    client = _client(monkeypatch)
    mid = _create(client, "periode,chrono,equipe,joueur,type,issue\n1,7:00,Granville,4,tir,but\n")
    assert 'id="videoJournalPending"' not in client.get(f"/matches/{mid}/statistiques").text
    mid2 = _create(client)
    other = _client(monkeypatch)
    assert other.post(f"/matches/{mid2}/codage/journal-video", follow_redirects=False).status_code == 404
