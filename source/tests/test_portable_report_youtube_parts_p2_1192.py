"""P2-1192 : rapport exporté (/analysis/report.html et 01_report du .zip) d'un match YouTube en PLUSIEURS liens (une
vidéo par partie) : seule la 1re source était citée, les parties suivantes disparaissaient du dossier. Toutes les
parties sont listées dans l'ordre avec leur début (ou « non calé »). Un seul lien : ligne « Source enregistrée » inchangée."""
import io
import os
import uuid
import zipfile

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21192-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _create(client, extra=""):
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Nice",
                                                 "video_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                                                 "extra_video_urls": extra}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].split("/")[2])


def test_all_youtube_parts_listed_in_export():
    client = _client()
    match_id = _create(client, "https://youtu.be/9bZkp7q19f0\nhttps://youtu.be/kJQP7kiw5Fk")
    text = client.get(f"/matches/{match_id}/analysis/report.html").text
    block = text[text.index('id="youtubePartsReport"'):]
    block = block[:block.index("</div>")]
    assert "3 parties" in block
    positions = [block.index(v) for v in ("dQw4w9WgXcQ", "9bZkp7q19f0", "kJQP7kiw5Fk")]
    assert positions == sorted(positions)
    assert "début à 0:00" in block and block.count("début non calé") == 2
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/matches/{match_id}/analysis/export.zip").content))
    report = next(z.read(n).decode("utf-8") for n in z.namelist() if n.endswith("report.html"))
    assert "kJQP7kiw5Fk" in report and 'id="youtubePartsReport"' in report


def test_single_link_keeps_source_line():
    client = _client()
    match_id = _create(client)
    text = client.get(f"/matches/{match_id}/analysis/report.html").text
    assert "Source enregistrée : " in text and 'id="youtubePartsReport"' not in text


def test_zip_sources_list_every_youtube_part_p2_1193():
    """P2-1193 : 06_sources/source.txt ne donnait que le 1er lien ; youtube_parts.csv + phrase du README."""
    import csv
    client = _client()
    match_id = _create(client, "https://youtu.be/9bZkp7q19f0")
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/matches/{match_id}/analysis/export.zip").content))
    files = {n.split("/", 1)[1]: z.read(n).decode("utf-8-sig") for n in z.namelist()}
    rows = list(csv.DictReader(io.StringIO(files["06_sources/youtube_parts.csv"])))
    assert [(r["partie"], r["video_id"], r["debut_s"]) for r in rows] == [("1", "dQw4w9WgXcQ", "0.0"), ("2", "9bZkp7q19f0", "")]
    assert "MATCH YOUTUBE EN 2 LIENS" in files["00_README.txt"]
    # P3-2522 : instants des CSV = chronologie ; fenêtres des résumés = vidéo de la partie
    assert "fenêtres « entre … s et … s » des résumés sont des instants de la vidéo de cette partie" in files["00_README.txt"]
    single = _create(client)
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/matches/{single}/analysis/export.zip").content))
    assert not any(n.endswith("youtube_parts.csv") for n in z.namelist())
