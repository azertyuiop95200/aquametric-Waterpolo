"""P2-1390 : nouvelle analyse avec PLUSIEURS fichiers vidéo (Q1.mp4 + Q2.mp4) et un journal de stats à colonne « partie »
(video_s relatif à chaque fichier), envoyés ensemble dans le formulaire.

Avant : les fichiers de stats étaient importés AVANT l'assemblage des parties (tâche de fond) : chaque ligne « partie 2 »
était rejetée (« partie 2 inconnue : le match a 1 partie vidéo calée (aucune vidéo assemblée en plusieurs parties) ») —
toute la Q2 manquait au score et aux statistiques. Désormais les décalages sont mesurés sur les parties enregistrées,
comme le fera l'assemblage (durée ffprobe cumulée, ordre naturel des noms) ; un instant au-delà de sa partie reste refusé.
"""
import csv
import io
import os
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient
from sqlalchemy import select

import match_stats_routes
import video_action_routes
from db import SessionLocal
from main import app
from match_stats_models import MatchStatCoding
from models import Match

pytestmark = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="ffmpeg requis")


def _clip(seconds: float, color: str) -> bytes:
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "c.mp4"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"color=c={color}:s=64x48:r=10:d={seconds}",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out)], check=True)
        return out.read_bytes()


def _client(monkeypatch):
    monkeypatch.setattr(video_action_routes, "upload_analysis_background", lambda *a, **k: None)
    monkeypatch.setattr(video_action_routes, "upload_parts_background", lambda *a, **k: None)
    client = TestClient(app)
    assert client.post("/register", data={"name": "C", "email": f"p21390-{uuid.uuid4().hex[:10]}@example.com",
                                          "password": "password123"}, follow_redirects=False).status_code == 303
    return client


def _coding(opponent):
    with SessionLocal() as db:
        match = db.scalar(select(Match).where(Match.opponent == opponent))
        coding = db.scalar(select(MatchStatCoding).where(MatchStatCoding.match_id == match.id))
        return match, (coding.csv_text if coding else "")


def _post(client, opponent, journal, names=("Q2.mp4", "Q1.mp4")):
    # envoyés dans le désordre : l'assemblage (et les décalages) suivent l'ordre naturel des noms (Q1 puis Q2)
    clips = {"Q1.mp4": _clip(20, "red"), "Q2.mp4": _clip(12, "blue")}
    return client.post("/matches", data={"team_name": "Granville", "opponent": opponent},
                       files=[("video_file", (n, clips[n], "video/mp4")) for n in names]
                       + [("files", ("journal.csv", journal.encode(), "text/csv"))], follow_redirects=False)


HEAD = "periode,chrono,equipe,joueur,type,issue,video_s,partie\n"


def test_part_column_rows_kept_with_offset_of_previous_part(monkeypatch):
    client = _client(monkeypatch)
    opponent = f"Lille {uuid.uuid4().hex[:6]}"
    r = _post(client, opponent, HEAD + "1,7:00,Granville,7,tir,but,5,1\n2,7:00,Granville,4,tir,but,7,2\n"
                                       "2,6:30,Granville,4,tir,arret,11,2\n")
    assert r.status_code == 303, r.text
    match, csv_text = _coding(opponent)
    assert not match.video_path  # parties pas encore assemblées au moment de l'import
    rows = list(csv.DictReader(io.StringIO(csv_text)))
    assert len(rows) == 3, csv_text  # les 3 actions gardées (avant : les 2 lignes « partie 2 » rejetées)
    # Q1 dure 20 s : 7 s et 11 s dans Q2 = 27 s et 31 s de la vidéo assemblée
    assert sorted(round(float(row["video_s"])) for row in rows) == [5, 27, 31], csv_text
    page = client.get(r.headers["location"]).text
    assert "partie 2 inconnue" not in page
    assert not match_stats_routes._PENDING_PARTS  # décalages provisoires oubliés après l'import


def test_instant_beyond_its_part_still_refused(monkeypatch):
    client = _client(monkeypatch)
    opponent = f"Lille {uuid.uuid4().hex[:6]}"
    r = _post(client, opponent, HEAD + "1,7:00,Granville,7,tir,but,25,1\n2,7:00,Granville,4,tir,but,7,2\n")
    assert r.status_code == 303, r.text
    page = client.get(r.headers["location"]).text
    assert "au-delà de la durée de la partie 1" in page
    _, csv_text = _coding(opponent)
    assert len(csv_text.strip().splitlines()) == 2, csv_text
