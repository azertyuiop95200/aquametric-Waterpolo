"""P2-722 : un fichier de stats (.csv, .xlsx…) déposé avec les vidéos du formulaire « Nouvelle analyse » (champ
video_file : glisser-déposer, choix « Tous les fichiers ») était refusé (« Format vidéo non accepté : .csv ») et rien
n'était créé. Il rejoint désormais les fichiers de stats : match créé, vidéo gardée, stats importées."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

from main import app
from db import SessionLocal
from models import Match
from tests.tiny_video import tiny_mp4

CSV = "periode,chrono,equipe,joueur,type,issue\n1,7:30,A,4,tir,but\n2,5:00,B,7,tir,arret\n"


def _client():
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2722-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _match_id(response):
    assert response.status_code == 303, response.text
    location = response.headers["location"]
    assert location.endswith("/statistiques?import=1"), location
    return int(location.split("/")[2])


def test_csv_among_video_files_is_imported_as_stats(monkeypatch):
    import premium_ingest_routes as ingest
    monkeypatch.setattr(ingest, "_queue_upload_workflow", lambda *a, **kw: None)
    client = _client()
    r = client.post("/matches", data={"team_name": f"E {uuid.uuid4().hex[:6]}", "opponent": "Adv", "video_url": ""},
                    files=[("video_file", ("Partie 1.mp4", tiny_mp4(46), "video/mp4")),
                           ("video_file", ("stats.csv", CSV.encode(), "text/csv"))], follow_redirects=False)
    match_id = _match_id(r)
    with SessionLocal() as db:
        match = db.get(Match, match_id)
        assert match.video_source == "upload" and match.video_path and not match.video_path.endswith(".csv")
    page = client.get(f"/matches/{match_id}/statistiques").text
    assert "Aucun codage statistique" not in page


def test_csv_alone_in_video_field_creates_the_match_from_stats():
    client = _client()
    r = client.post("/matches", data={"team_name": f"E {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                      "video_url": "https://youtu.be/Guo_UU282pI"},
                    files=[("video_file", ("stats.csv", CSV.encode(), "text/csv"))], follow_redirects=False)
    match_id = _match_id(r)
    with SessionLocal() as db:
        match = db.get(Match, match_id)
        assert match.video_source == "youtube" and not match.video_path


def test_unknown_non_video_file_is_still_refused():
    client = _client()
    r = client.post("/matches", data={"team_name": f"E {uuid.uuid4().hex[:6]}", "opponent": "Adv", "video_url": ""},
                    files=[("video_file", ("notes.docx", b"PK", "application/octet-stream"))], follow_redirects=False)
    assert r.status_code == 400 and "Format vidéo non accepté" in r.json()["detail"]


def test_video_among_stats_files_says_where_it_goes_p3_723():
    """P3-723 : une vidéo choisie parmi les fichiers de stats : refus qui dit où la choisir (et non la liste des
    formats de tableur seule)."""
    client = _client()
    r = client.post("/stats/import/new", data={"team_name": f"E {uuid.uuid4().hex[:6]}", "opponent": "Adv"},
                    files=[("files", ("stats.csv", CSV.encode(), "text/csv")),
                           ("files", ("Q1.mp4", b"fake-mp4", "video/mp4"))], follow_redirects=False)
    assert r.status_code == 400
    text = r.text
    assert "Q1.mp4 : c'est une vidéo, pas un fichier de statistiques" in text and "« Vidéo(s) du match »" in text


def test_stats_file_attached_as_match_video_says_where_it_goes_p3_723():
    client = _client()
    created = client.post("/analysis/url/create", data={"team_name": f"E {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                        "video_url": "https://youtu.be/Guo_UU282pI"},
                          follow_redirects=False)
    match_id = int(created.headers["location"].split("/matches/")[1].split("/")[0])
    r = client.post(f"/matches/{match_id}/video/attach", files={"video_file": ("stats.xlsx", b"PK", "application/octet-stream")})
    assert r.status_code == 400
    assert "stats.xlsx : fichier de statistiques, pas une vidéo" in r.json()["detail"]
    with SessionLocal() as db:
        assert db.get(Match, match_id).video_source == "youtube"
