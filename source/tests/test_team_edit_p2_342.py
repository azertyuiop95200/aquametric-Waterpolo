"""P2-342 : corriger le nom d'une équipe ou supprimer une équipe créée par erreur.

Avant : aucune route ; une équipe mal nommée (ou en double) restait à vie dans « Vos effectifs », le formulaire de
nouvelle analyse et les rapports.
"""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient
from sqlalchemy import select

from db import SessionLocal
from main import app
from models import Club, Match, Player, Team, User


def _client():
    client = TestClient(app)
    email = f"p2342-{uuid.uuid4().hex[:10]}@example.com"
    client.post("/register", data={"name": "Coach", "email": email, "password": "password123"})
    with SessionLocal() as db:
        uid = db.scalar(select(User).where(User.email == email)).id
    return client, uid


def _team(uid, name="Equpe A", club_id=None, players=1):
    with SessionLocal() as db:
        if club_id is None:
            club = Club(name=f"Club {uuid.uuid4().hex[:6]}", owner_id=uid)
            db.add(club); db.flush(); club_id = club.id
        team = Team(name=name, club_id=club_id, owner_id=uid)
        db.add(team); db.flush()
        for i in range(players):
            db.add(Player(team_id=team.id, name=f"J{i}", cap_number=i + 1))
        db.commit()
        return team.id, club_id


def _get(tid):
    with SessionLocal() as db:
        return db.get(Team, tid)


def test_owner_renames_team():
    client, uid = _client()
    tid, club_id = _team(uid)
    assert f'href="/teams/{tid}/modifier"' in client.get(f"/teams/{tid}").text
    assert 'value="Equpe A"' in client.get(f"/teams/{tid}/modifier").text
    r = client.post(f"/teams/{tid}/modifier", data={"name": " Équipe A "}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/teams/{tid}?equipe_modifiee=1"
    assert _get(tid).name == "Équipe A"
    assert "data-team-edited" in client.get(f"/teams/{tid}?equipe_modifiee=1").text
    assert client.post(f"/teams/{tid}/modifier", data={"name": "  "}).status_code == 400
    other, _ = _team(uid, name="Équipe B", club_id=club_id)
    assert client.post(f"/teams/{other}/modifier", data={"name": "équipe a"}).status_code == 409
    assert _get(other).name == "Équipe B"


def test_other_owner_gets_404():
    _c, uid = _client()
    tid, _ = _team(uid)
    other, _ = _client()
    assert other.get(f"/teams/{tid}/modifier").status_code == 404
    assert other.post(f"/teams/{tid}/modifier", data={"name": "X"}).status_code == 404
    assert other.post(f"/teams/{tid}/supprimer", data={"confirmation": "supprimer"}).status_code == 404
    assert _get(tid).name == "Equpe A"


def test_delete_unused_team_with_roster():
    client, uid = _client()
    tid, _ = _team(uid, players=2)
    assert client.post(f"/teams/{tid}/supprimer").status_code == 400
    assert "data-delete-team" in client.get(f"/teams/{tid}/modifier").text
    r = client.post(f"/teams/{tid}/supprimer", data={"confirmation": "supprimer"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/teams?equipe_supprimee=1"
    assert _get(tid) is None
    with SessionLocal() as db:
        assert db.scalar(select(Player).where(Player.team_id == tid)) is None
    assert "data-team-deleted" in client.get("/teams?equipe_supprimee=1").text


def test_team_with_match_is_kept():
    client, uid = _client()
    tid, _ = _team(uid)
    with SessionLocal() as db:
        db.add(Match(owner_id=uid, team_id=tid, opponent="Nice", status="created_no_video")); db.commit()
    assert "data-team-locked" in client.get(f"/teams/{tid}/modifier").text
    assert client.post(f"/teams/{tid}/supprimer", data={"confirmation": "supprimer"}).status_code == 409
    assert _get(tid) is not None
