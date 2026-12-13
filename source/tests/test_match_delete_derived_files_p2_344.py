"""P2-344 : la suppression d'un match retire aussi ses fichiers DÉRIVÉS.

Avant : images / extraits de preuve (``MediaArtifact.file_path``, nom simple rangé dans EVIDENCE_DIR) cherchés dans
UPLOAD_DIR, donc jamais effacés ; planche contact de l'analyse visuelle, résultat du suivi vidéo
(``UPLOAD_DIR/.tracking/match_{id}.json``) et copie normalisée de la vidéo (``EVIDENCE_DIR/_normalized_video/<nom>``)
restaient aussi sur le disque — images tirées de la vidéo de l'utilisateur gardées après « Supprimer ».
Les fichiers d'un autre match ne sont jamais touchés.
"""
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient
from sqlalchemy import select

from db import SessionLocal
from main import app
from match_stats_models import MatchTracking
from models import Club, Match, MediaArtifact, Team, User, VisionAnalysis


def _client():
    client = TestClient(app)
    email = f"p2344-{uuid.uuid4().hex[:10]}@example.com"
    client.post("/register", data={"name": "Coach", "email": email, "password": "password123"})
    with SessionLocal() as db:
        uid = db.scalar(select(User).where(User.email == email)).id
    return client, uid


def _dirs():
    from analysis_product_routes import EVIDENCE_DIR, UPLOAD_DIR
    up, ev = Path(UPLOAD_DIR), Path(EVIDENCE_DIR)
    up.mkdir(parents=True, exist_ok=True)
    ev.mkdir(parents=True, exist_ok=True)
    return up, ev


def _match_with_files(uid, tag):
    up, ev = _dirs()
    video = f"p2344_{tag}_{uuid.uuid4().hex[:8]}.mp4"
    (up / video).write_bytes(b"video")
    clip = f"clip_{tag}_{uuid.uuid4().hex[:8]}.mp4"
    image = f"frame_{tag}_{uuid.uuid4().hex[:8]}.jpg"
    sheet = f"vision_contact_{tag}_{uuid.uuid4().hex[:8]}.jpg"
    for name in (clip, image, sheet):
        (ev / name).write_bytes(b"evidence")
    norm = ev / "_normalized_video" / Path(video).stem
    norm.mkdir(parents=True, exist_ok=True)
    (norm / "analysis.mp4").write_bytes(b"copie")
    with SessionLocal() as db:
        club = Club(name=f"Club {uuid.uuid4().hex[:6]}", owner_id=uid)
        db.add(club); db.flush()
        team = Team(name="Équipe", club_id=club.id, owner_id=uid)
        db.add(team); db.flush()
        match = Match(owner_id=uid, team_id=team.id, opponent="Adv", video_source="upload", video_path=video,
                      status="analysis_ready")
        db.add(match); db.flush()
        db.add(MediaArtifact(match_id=match.id, artifact_type="clip", file_path=clip))
        db.add(MediaArtifact(match_id=match.id, artifact_type="image", file_path=image))
        db.add(VisionAnalysis(match_id=match.id, contact_sheet_file=sheet))
        tracking = up / ".tracking" / f"match_{match.id}.json"
        tracking.parent.mkdir(parents=True, exist_ok=True)
        tracking.write_text("{}", encoding="utf-8")
        db.add(MatchTracking(match_id=match.id, owner_id=uid, status="done", result_path=str(tracking),
                             updated_at=datetime.now(timezone.utc)))
        db.commit()
        mid = match.id
    files = [up / video, ev / clip, ev / image, ev / sheet, tracking]
    return mid, files, norm


def test_delete_removes_evidence_tracking_and_normalized_copy():
    client, uid = _client()
    mid, files, norm = _match_with_files(uid, "del")
    keep_id, keep_files, keep_norm = _match_with_files(uid, "keep")
    assert all(p.exists() for p in files) and norm.is_dir()

    r = client.post(f"/matches/{mid}/supprimer", data={"confirmation": "supprimer"}, follow_redirects=False)
    assert r.status_code == 303
    for path in files:
        assert not path.exists(), path.name
    assert not norm.exists()
    # l'autre match garde tous ses fichiers
    for path in keep_files:
        assert path.exists(), path.name
    assert keep_norm.is_dir()
    with SessionLocal() as db:
        assert db.get(Match, keep_id) is not None


def test_evidence_file_shared_with_another_match_is_kept():
    """Une image de preuve référencée par un autre match (même nom de fichier) n'est pas effacée."""
    client, uid = _client()
    mid, files, _norm = _match_with_files(uid, "shared")
    clip = files[1]
    with SessionLocal() as db:
        other = db.get(Match, mid)
        twin = Match(owner_id=uid, team_id=other.team_id, opponent="Jumeau", video_source="none", video_path="",
                     status="analysis_ready")
        db.add(twin); db.flush()
        db.add(MediaArtifact(match_id=twin.id, artifact_type="clip", file_path=clip.name))
        db.commit()
    assert client.post(f"/matches/{mid}/supprimer", data={"confirmation": "supprimer"},
                       follow_redirects=False).status_code == 303
    assert clip.exists()
    assert not files[2].exists()  # image propre au match supprimé
