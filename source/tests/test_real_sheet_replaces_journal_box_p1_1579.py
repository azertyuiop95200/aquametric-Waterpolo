"""P1-1579 : journal à temps vidéo gardé non daté (P1-1467) → feuille par joueuse TIRÉE du journal ; puis la vraie feuille
importée en « Ajouter » : avant, réunie ligne à ligne avec celle du journal (« déjà présente (feuille déjà importée) avec des
valeurs différentes — ligne ignorée ») : les totaux du journal gardés, la feuille officielle ignorée (score final faux).
Sonde du passage 595 : `sonde_deux_fichiers.py --sans-chrono --feuilles ecart --dater-fin`."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient
from sqlalchemy import select

import video_action_routes
from db import SessionLocal
from main import app
from match_stats_models import MatchBoxScore
from tests.tiny_video import tiny_mp4

JOURNAL = "video_s,equipe,joueur,type,issue\n20,Granville,4,tir,but\n100,Lille,7,tir,but\n"
SHEET = "Equipe;Bonnet;Buts;Tirs\nGranville;4;2;3\nGranville;5;1;1\nLille;7;1;2\n"


def _client(monkeypatch):
    monkeypatch.setattr(video_action_routes, "upload_analysis_background", lambda *a, **k: None)
    client = TestClient(app)
    client.post("/register", data={"name": "C", "email": f"p1579-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"}, follow_redirects=False)
    return client


def _create(client, files):
    r = client.post("/matches", data={"team_name": "Granville", "opponent": f"Lille {uuid.uuid4().hex[:5]}"},
                    files=files, follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].split("/matches/")[1].split("/")[0])


def _goals(mid):
    with SessionLocal() as db:
        box = db.scalar(select(MatchBoxScore).where(MatchBoxScore.match_id == mid))
        rows = list(__import__("csv").DictReader(__import__("io").StringIO(box.csv_text)))
    return {(r["equipe"], r["joueur"]): r.get("buts") for r in rows}


def test_vraie_feuille_remplace_celle_du_journal(monkeypatch):
    client = _client(monkeypatch)
    mid = _create(client, [("video_file", ("m.mp4", tiny_mp4(63), "video/mp4")),
                           ("files", ("journal.csv", JOURNAL.encode(), "text/csv"))])
    assert _goals(mid)[("A", "4")] == "1"  # feuille tirée du journal : 1 but de #4
    r = client.post(f"/matches/{mid}/codage/import", data={"mode": "ajouter"},
                    files=[("files", ("feuille.csv", SHEET.encode(), "text/csv"))])
    assert r.status_code == 200, r.text
    goals = _goals(mid)
    assert goals[("A", "4")] == "2" and goals[("A", "5")] == "1" and goals[("B", "7")] == "1"
    page = r.text
    assert "déjà présente (feuille déjà importée)" not in page
    assert "Feuille par joueuse tirée du journal à temps vidéo non daté remplacée par la feuille importée" in page
    assert "Granville 3 – 1" in page.replace("&nbsp;", " ")


def test_feuille_ajoutee_a_une_vraie_feuille_toujours_reunie(monkeypatch):
    client = _client(monkeypatch)
    mid = _create(client, [("files", ("buts.csv", "Equipe;Bonnet;Buts\nGranville;4;1\nLille;7;1\n".encode(), "text/csv"))])
    r = client.post(f"/matches/{mid}/codage/import", data={"mode": "ajouter"},
                    files=[("files", ("feuille.csv", SHEET.encode(), "text/csv"))])
    assert r.status_code == 200
    assert "remplacée par la feuille importée" not in r.text
    assert _goals(mid)[("A", "4")] == "1"  # P2-82 inchangé : la valeur enregistrée est gardée, l'écart listé


def test_tableau_d_equipes_remplace_celui_du_journal(monkeypatch):
    """Même défaut pour un tableau de totaux par équipe ajouté : refusé « scores différents entre les tableaux d'équipes
    (tableau déjà importé 2 – 1, …) » alors que ce « tableau déjà importé » est tiré du journal non daté."""
    from match_stats_models import MatchTeamSheet
    client = _client(monkeypatch)
    mid = _create(client, [("video_file", ("m.mp4", tiny_mp4(63), "video/mp4")),
                           ("files", ("journal.csv", JOURNAL.encode(), "text/csv"))])
    r = client.post(f"/matches/{mid}/codage/import", data={"mode": "ajouter"},
                    files=[("files", ("equipes.csv", "Statistique;Granville;Lille\nButs;3;1\n".encode(), "text/csv"))])
    assert r.status_code == 200, r.text
    assert "tableau d'équipes tiré du journal à temps vidéo non daté remplacé par le tableau importé" in r.text.replace("&#x27;", "'")
    with SessionLocal() as db:
        row = db.scalar(select(MatchTeamSheet).where(MatchTeamSheet.match_id == mid))
        assert row.source_name == "equipes.csv"
