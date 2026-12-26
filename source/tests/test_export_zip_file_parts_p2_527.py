"""P2-527 : dossier .zip d'un match importé en plusieurs fichiers — les instants sont ceux de la vidéo assemblée ;
le dossier donne la correspondance (06_sources/video_parts.csv) et situe chaque ligne dans son fichier d'origine.
Rien pour un seul fichier. Les instants des preuves sont arrondis (plus de « 0.08999999999999986 »)."""
import csv
import io
import os
import shutil
import uuid
import zipfile

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

from main import app
from services.analysis_product import _with_file_part
from tests.tiny_video import tiny_mp4

PARTS = [{"index": 1, "name": "Q1.mp4", "offset": 0.0, "duration": 20.0, "audio": False},
         {"index": 2, "name": "Q2.mp4", "offset": 20.0, "duration": 20.0, "audio": True}]


def test_rows_are_located_in_their_source_file():
    rows = _with_file_part([{"second": 5}, {"second": 21.5}, {"second": None}, {"second": "x"}], PARTS)
    assert (rows[0]["fichier_partie"], rows[0]["instant_fichier_s"]) == ("1 · Q1.mp4", 5.0)
    assert (rows[1]["fichier_partie"], rows[1]["instant_fichier_s"]) == ("2 · Q2.mp4", 1.5)
    assert rows[2]["fichier_partie"] == rows[3]["fichier_partie"] == ""  # instant illisible : rien n'est deviné
    assert _with_file_part([{"second": 3}], []) == [{"second": 3}]


def _clip(path, seconds, n):
    import subprocess
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    f"testsrc=size=320x180:rate=15:duration={seconds}", "-vf", f"drawbox=x={n * 20}:y=10:w=9:h=9:t=fill",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)], check=True)
    return path.read_bytes()


def _zip_files(client, match_id):
    r = client.get(f"/matches/{match_id}/analysis/export.zip")
    assert r.status_code == 200
    archive = zipfile.ZipFile(io.BytesIO(r.content))
    return {name.split("/", 1)[1]: archive.read(name).decode("utf-8-sig") for name in archive.namelist()
            if name.endswith((".csv", ".txt"))}


def test_multi_file_zip_maps_instants_to_source_files(tmp_path, monkeypatch):
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg requis")
    import services.complete_analysis_runner as complete
    import services.deep_analysis_sequences as sequences
    monkeypatch.setattr(complete, "run_complete_analysis", lambda *a, **kw: None)
    monkeypatch.setattr(sequences, "materialize_deep_sequence_pack", lambda *a, **kw: None)
    client = TestClient(app)
    client.post("/register", data={"name": "Z", "email": f"z-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/matches", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv", "video_url": ""},
                    files=[("video_file", ("Q2.mp4", _clip(tmp_path / "b.mp4", 3, 2), "video/mp4")),
                           ("video_file", ("Q1.mp4", _clip(tmp_path / "a.mp4", 2, 1), "video/mp4"))],
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].rstrip("/").rsplit("/", 1)[-1])
    files = _zip_files(client, match_id)
    parts = list(csv.DictReader(io.StringIO(files["06_sources/video_parts.csv"])))
    assert [(p["partie"], p["fichier"], p["son"]) for p in parts] == [("1", "Q1.mp4", "non"), ("2", "Q2.mp4", "non")]
    assert abs(float(parts[1]["debut_s"]) - 2) < 0.3
    assert "VIDÉO ASSEMBLÉE À PARTIR DE 2 FICHIERS" in files["00_README.txt"]
    for name in ("03_events/events.csv", "03_events/automatic_video_actions.csv", "04_sequences/auto_candidates.csv",
                 "05_evidence/evidence_index.csv"):
        header = files[name].splitlines()[0]
        assert header.endswith("fichier_partie,instant_fichier_s"), name


def test_single_file_zip_has_no_parts_mapping(monkeypatch):
    import services.complete_analysis_runner as complete
    import services.deep_analysis_sequences as sequences
    monkeypatch.setattr(complete, "run_complete_analysis", lambda *a, **kw: None)
    monkeypatch.setattr(sequences, "materialize_deep_sequence_pack", lambda *a, **kw: None)
    client = TestClient(app)
    client.post("/register", data={"name": "Z", "email": f"z-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/matches", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv", "video_url": ""},
                    files={"video_file": ("match.mp4", tiny_mp4(47), "video/mp4")}, follow_redirects=False)
    match_id = int(r.headers["location"].rstrip("/").rsplit("/", 1)[-1])
    files = _zip_files(client, match_id)
    assert "06_sources/video_parts.csv" not in files and "ASSEMBLÉE" not in files["00_README.txt"]
    assert "fichier_partie" not in files["05_evidence/evidence_index.csv"]
