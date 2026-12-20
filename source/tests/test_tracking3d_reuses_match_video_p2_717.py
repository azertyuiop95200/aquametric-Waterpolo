"""P2-717 : analyse Tracking 3D lancée depuis un match qui a déjà sa vidéo importée -> vidéo reprise côté serveur
(aucun nouvel envoi), alignement exact (même fichier) tant que la vidéo du match n'a pas changé."""
import os
import shutil
import subprocess
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from db import SessionLocal
from main import app
from models import Match
from services.tactics_link import timeline_alignment, timeline_rows


def test_same_match_file_alignment_uses_file_time_not_youtube_time():
    al = timeline_alignment(same_match_file=True)
    assert al["mode"] == "same_file" and al["offset_s"] == 0.0 and "même fichier" in al["label"]
    # un décalage saisi reste prioritaire
    assert timeline_alignment(offset_s=12.0, same_match_file=True)["mode"] == "offset"
    rows = timeline_rows([{"type": "tir", "t_fichier": 42.5, "t_youtube": 1000.0, "equipe": "A"},
                          {"type": "passe", "t_youtube": 30.0, "equipe": "B"}], al)
    assert rows[0]["second"] == 42.5
    assert rows[1]["second"] is None  # temps YouTube seul : jamais placé sur le fichier du match


def _client():
    client = TestClient(app)
    email = f"p2717-{uuid.uuid4().hex[:10]}@example.com"
    assert client.post("/register", data={"name": "P", "email": email, "password": "password123"},
                       follow_redirects=False).status_code == 303
    return client


def _clip(path, seconds=3):
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    f"testsrc=size=320x180:rate=15:duration={seconds}", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    str(path)], check=True)
    return path.read_bytes()


def test_tracking3d_from_match_reuses_imported_video(tmp_path, monkeypatch):
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg requis")
    import services.complete_analysis_runner as complete
    import services.deep_analysis_sequences as sequences
    import tracking3d_routes as t3d
    from tracking_routes import linked_tactics
    monkeypatch.setattr(complete, "run_complete_analysis", lambda *a, **kw: None)
    monkeypatch.setattr(sequences, "materialize_deep_sequence_pack", lambda *a, **kw: None)
    monkeypatch.setattr(t3d, "UPLOAD_ROOT", tmp_path / "t3d")
    client = _client()
    r = client.post("/matches", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                      "video_url": ""},
                    files=[("video_file", ("match.mp4", _clip(tmp_path / "m.mp4"), "video/mp4"))],
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].rstrip("/").rsplit("/", 1)[-1])
    page = client.get(f"/tracking-3d?match_id={match_id}").text
    assert 'data-match-video="1"' in page and 'id="t3dMatchVideo"' in page
    assert "vidéo importée du match reprise sans nouvel envoi" in client.get(f"/matches/{match_id}/suivi").text
    # un autre compte ne peut pas reprendre la vidéo de ce match
    other = _client()
    assert other.post("/tracking-3d/new", data={"mode": "tracking", "match_id": str(match_id)}).status_code == 404
    r = client.post("/tracking-3d/new", data={"mode": "tracking", "team_a_name": "A1", "team_b_name": "B1",
                                              "match_id": str(match_id)}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].endswith("/calibrate")
    job_id = int(r.headers["location"].split("/jobs/")[1].split("/")[0])
    with SessionLocal() as db:
        job = db.get(t3d.Tracking3DJob, job_id)
        match = db.get(Match, match_id)
        assert job.video_name.startswith("Vidéo importée du match") and abs(job.duration_s - 3) < 0.6
        assert t3d._video_path(job) is not None and (t3d._dir(job) / "frame.jpg").exists()
        assert t3d.job_uses_match_video(job, match)
        from sqlalchemy import select
        from match_stats_models import MatchStatCoding
        coding = db.scalar(select(MatchStatCoding).where(MatchStatCoding.match_id == match_id))
        if coding is None:
            coding = MatchStatCoding(match_id=match_id, owner_id=match.owner_id)
            db.add(coding)
        coding.csv_text = ("periode,chrono,equipe,joueur,type,issue,video_s\n"
                           "1,7:00,A,4,tir,but,0.5\n2,1:00,A,4,tir,but,1.2\n3,7:00,B,4,tir,but,2.0\n")
        db.commit()
    # mi-temps du codage reprise telle quelle dans les réglages (même fichier : aucun décalage à saisir)
    calib = client.get(f"/tracking-3d/jobs/{job_id}/calibrate").text
    assert 'id="t3d-ht-note"' in calib and "même fichier" in calib
    with SessionLocal() as db:
        job = db.get(t3d.Tracking3DJob, job_id)
        match = db.get(Match, match_id)
        # tâche terminée avec une action : placée sur la chronologie du match sans décalage à saisir
        job.status = "done"
        db.commit()
        monkeypatch.setattr("tracking_routes._job_actions",
                            lambda t, d, j: [{"type": "tir", "t_fichier": 2.0, "equipe": "A", "source": "tracking"}])
        linked = linked_tactics(db, match)
        assert linked["alignment"]["mode"] == "same_file"
        # vidéo du match réassemblée depuis (autre fichier) : plus d'alignement automatique
        match.video_path = "autre.mp4"
        assert not t3d.job_uses_match_video(job, match)
        assert timeline_alignment(same_match_file=t3d.job_uses_match_video(job, match))["mode"] == "none"
        db.rollback()


def test_tracking3d_from_match_without_video_still_requires_file(tmp_path, monkeypatch):
    import tracking3d_routes as t3d
    monkeypatch.setattr(t3d, "UPLOAD_ROOT", tmp_path / "t3d")
    client = _client()
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
                    follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    # P3-720 : /suivi nomme le vrai formulaire d'import de la page résultat (« Ajouter le fichier vidéo » n'existait pas)
    suivi = client.get(f"/matches/{match_id}/suivi").text
    assert 'id="noVideoAttach"' in suivi and "Ou importer le fichier vidéo du même match" in suivi
    assert "Ajouter le fichier vidéo" not in suivi
    assert 'id="attachMatchVideo"' in client.get(f"/matches/{match_id}/analysis/result").text
    page = client.get(f"/tracking-3d?match_id={match_id}").text
    assert 'data-match-video' not in page and 'id="t3dMatchVideo"' not in page
    r = client.post("/tracking-3d/new", data={"mode": "tracking", "match_id": str(match_id)})
    assert r.status_code == 400 and "Joindre le fichier vidéo" in r.text


def test_physical_measurements_point_to_team_tracking_p2_718(tmp_path, monkeypatch):
    """P2-718 : « Mesures physiques » (non mesurées par joueuse) mène au suivi vidéo calibré par équipe."""
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg requis")
    import services.complete_analysis_runner as complete
    import services.deep_analysis_sequences as sequences
    monkeypatch.setattr(complete, "run_complete_analysis", lambda *a, **kw: None)
    monkeypatch.setattr(sequences, "materialize_deep_sequence_pack", lambda *a, **kw: None)
    client = _client()
    r = client.post("/matches", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                      "video_url": ""},
                    files=[("video_file", ("match.mp4", _clip(tmp_path / "m.mp4", 2), "video/mp4"))],
                    follow_redirects=False)
    match_id = int(r.headers["location"].rstrip("/").rsplit("/", 1)[-1])
    page = client.get(f"/matches/{match_id}/analysis/result").text
    assert 'id="physicalTracking"' in page and f'href="/matches/{match_id}/suivi"' in page
    # rapport portable (hors ligne) : pas de lien vers une page du site
    assert 'id="physicalTracking"' not in client.get(f"/matches/{match_id}/analysis/report.html").text
