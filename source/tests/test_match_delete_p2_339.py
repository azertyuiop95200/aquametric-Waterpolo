"""P2-339 : suppression d'un match par son propriétaire.

Avant : aucun moyen de retirer un match (mauvais fichier importé, essai, doublon) : il restait pour toujours dans
« Vos matchs » avec sa vidéo sur le disque. Après : bouton « Supprimer » (confirmation) dans la liste ; toutes les
lignes liées (y compris de second rang) et les fichiers propres au match sont retirés ; rien d'un autre match ni d'un
autre utilisateur n'est touché ; refus pendant une analyse vidéo en cours.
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
from match_stats_models import MatchStatCoding
from models import (AnalysisJob, AutonomousAnalysis, AutonomousEventCandidate, Club, Event, Match, MediaArtifact,
                    Team, User)


def _client():
    client = TestClient(app)
    email = f"p2339-{uuid.uuid4().hex[:10]}@example.com"
    client.post("/register", data={"name": "Coach", "email": email, "password": "password123"})
    with SessionLocal() as db:
        uid = db.scalar(select(User).where(User.email == email)).id
    return client, uid


def _upload_dir() -> Path:
    from analysis_product_routes import UPLOAD_DIR
    return Path(UPLOAD_DIR)


def _match(uid, video_name="", opponent="Adversaire"):
    with SessionLocal() as db:
        club = Club(name=f"Club {uuid.uuid4().hex[:6]}", owner_id=uid)
        db.add(club); db.flush()
        team = Team(name="Équipe", club_id=club.id, owner_id=uid)
        db.add(team); db.flush()
        match = Match(owner_id=uid, team_id=team.id, opponent=opponent, video_source="upload" if video_name else "none",
                      video_path=video_name, status="analysis_ready")
        db.add(match); db.flush()
        db.add(MatchStatCoding(match_id=match.id, owner_id=uid))
        db.add(Event(match_id=match.id, second=12.0, event_type="goal"))
        auto = AutonomousAnalysis(match_id=match.id)
        db.add(auto); db.flush()
        db.add(AutonomousEventCandidate(analysis_id=auto.id, match_id=match.id, event_type="goal_candidate"))
        db.add(MediaArtifact(match_id=match.id, artifact_type="clip"))
        db.commit()
        return match.id, team.id


def _count(model, match_id):
    with SessionLocal() as db:
        return len(db.scalars(select(model).where(model.match_id == match_id)).all())


def test_owner_deletes_match_rows_and_own_files_only():
    client, uid = _client()
    up = _upload_dir()
    up.mkdir(parents=True, exist_ok=True)
    own = f"p2339_{uuid.uuid4().hex[:8]}.mp4"
    shared = f"p2339_shared_{uuid.uuid4().hex[:8]}.mp4"
    (up / own).write_bytes(b"video")
    (up / shared).write_bytes(b"video")
    mid, team_id = _match(uid, own)
    pending = up / f"u{uid}_t{team_id}_m{mid}_parts_abcd1234.mp4"  # partie importée en attente d'assemblage
    pending.write_bytes(b"part")
    keep_id, _ = _match(uid, "", opponent="Autre match")
    # deux matchs qui partagent un même fichier : la suppression de l'un ne retire pas la vidéo de l'autre
    a_id, _ = _match(uid, shared)
    b_id, _ = _match(uid, shared)

    page = client.get("/matches")
    assert f'action="/matches/{mid}/supprimer"' in page.text

    r = client.post(f"/matches/{mid}/supprimer", data={"confirmation": "supprimer"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/matches?supprime=1"
    with SessionLocal() as db:
        assert db.get(Match, mid) is None
    for model in (Event, MediaArtifact, AutonomousAnalysis, AutonomousEventCandidate, MatchStatCoding):
        assert _count(model, mid) == 0, model.__name__
    assert not (up / own).exists() and not pending.exists()
    # l'autre match est intact
    with SessionLocal() as db:
        assert db.get(Match, keep_id) is not None
    assert _count(Event, keep_id) == 1 and _count(MatchStatCoding, keep_id) == 1
    listing = client.get("/matches?supprime=1").text
    assert "data-match-deleted" in listing and "Autre match" in listing

    assert client.post(f"/matches/{a_id}/supprimer", data={"confirmation": "supprimer"},
                       follow_redirects=False).status_code == 303
    assert (up / shared).exists()  # encore utilisé par le match b
    assert client.post(f"/matches/{b_id}/supprimer", data={"confirmation": "supprimer"},
                       follow_redirects=False).status_code == 303
    assert not (up / shared).exists()


def test_delete_requires_confirmation_and_ownership():
    owner, uid = _client()
    mid, _ = _match(uid)
    assert owner.post(f"/matches/{mid}/supprimer", data={}, follow_redirects=False).status_code == 400
    other, _ = _client()
    assert other.post(f"/matches/{mid}/supprimer", data={"confirmation": "supprimer"},
                      follow_redirects=False).status_code == 404
    anonymous = TestClient(app)
    assert anonymous.post(f"/matches/{mid}/supprimer", data={"confirmation": "supprimer"},
                          follow_redirects=False).status_code in (401, 303)
    with SessionLocal() as db:
        assert db.get(Match, mid) is not None


def test_delete_refused_while_video_analysis_runs():
    client, uid = _client()
    mid, _ = _match(uid)
    with SessionLocal() as db:
        db.add(AnalysisJob(match_id=mid, stage="video_workflow", status="running",
                           created_at=datetime.now(timezone.utc)))
        db.commit()
    r = client.post(f"/matches/{mid}/supprimer", data={"confirmation": "supprimer"}, follow_redirects=False)
    assert r.status_code == 409
    with SessionLocal() as db:
        assert db.get(Match, mid) is not None


def test_delete_refused_while_tracking_runs():
    """Passage 232 : un suivi vidéo en cours (fil de fond qui écrit dans la ligne de suivi et son fichier résultat)
    bloque aussi la suppression ; un suivi terminé ne la bloque pas."""
    from match_stats_models import MatchTracking
    client, uid = _client()
    mid, _ = _match(uid)
    with SessionLocal() as db:
        db.add(MatchTracking(match_id=mid, owner_id=uid, status="running", updated_at=datetime.now(timezone.utc)))
        db.commit()
    r = client.post(f"/matches/{mid}/supprimer", data={"confirmation": "supprimer"}, follow_redirects=False)
    assert r.status_code == 409 and "suivi" in r.text
    with SessionLocal() as db:
        assert db.get(Match, mid) is not None
        db.scalar(select(MatchTracking).where(MatchTracking.match_id == mid)).status = "done"
        db.commit()
    r = client.post(f"/matches/{mid}/supprimer", data={"confirmation": "supprimer"}, follow_redirects=False)
    assert r.status_code == 303
    with SessionLocal() as db:
        assert db.get(Match, mid) is None


def test_result_page_offers_edit_and_delete():
    """Passage 232 : modifier / supprimer depuis la page du match elle-même (avant : depuis la liste seulement)."""
    client, uid = _client()
    mid, _ = _match(uid, opponent="L'Étoile \"B\"")
    page = client.get(f"/matches/{mid}/analysis/result").text
    assert 'id="matchMenu"' in page
    assert f'href="/matches/{mid}/modifier"' in page and f'action="/matches/{mid}/supprimer"' in page
    assert "L&#39;Étoile &#34;B&#34;" in page or "L&#39;Étoile &quot;B&quot;" in page


def test_files_outside_storage_folders_are_never_touched(tmp_path):
    client, uid = _client()
    outside = tmp_path / "personnel.mp4"
    outside.write_bytes(b"ne pas effacer")
    mid, _ = _match(uid, str(outside))
    with SessionLocal() as db:
        db.add(MediaArtifact(match_id=mid, artifact_type="clip", file_path="../../etc/passwd"))
        db.commit()
    assert client.post(f"/matches/{mid}/supprimer", data={"confirmation": "supprimer"},
                       follow_redirects=False).status_code == 303
    assert outside.exists()
