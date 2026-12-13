"""P2-340 : corriger l'adversaire, la compétition ou la date d'un match après sa création.

Avant : une faute de frappe dans l'adversaire (ou une date oubliée) restait à vie dans la liste, le rapport et les
exports ; seule issue : recréer le match et tout réimporter / réanalyser.
"""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient
from sqlalchemy import select

from db import SessionLocal
from main import app
from models import Club, Match, Team, User


def _client():
    client = TestClient(app)
    email = f"p2340-{uuid.uuid4().hex[:10]}@example.com"
    client.post("/register", data={"name": "Coach", "email": email, "password": "password123"})
    with SessionLocal() as db:
        uid = db.scalar(select(User).where(User.email == email)).id
    return client, uid


def _match(uid, match_date="", opponent="Nicee"):
    with SessionLocal() as db:
        club = Club(name=f"Club {uuid.uuid4().hex[:6]}", owner_id=uid)
        db.add(club); db.flush()
        team = Team(name="Équipe", club_id=club.id, owner_id=uid)
        db.add(team); db.flush()
        match = Match(owner_id=uid, team_id=team.id, opponent=opponent, match_date=match_date, status="created_no_video")
        db.add(match); db.commit()
        return match.id


def _get(mid):
    with SessionLocal() as db:
        return db.get(Match, mid)


def test_owner_edits_opponent_competition_and_date():
    client, uid = _client()
    mid = _match(uid)
    assert f'href="/matches/{mid}/modifier"' in client.get("/matches").text
    page = client.get(f"/matches/{mid}/modifier")
    assert page.status_code == 200 and 'value="Nicee"' in page.text
    r = client.post(f"/matches/{mid}/modifier", data={"opponent": "  Nice  ", "competition": "Élite",
                                                      "match_date": "2026-11-28"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/matches?modifie=1"
    m = _get(mid)
    assert (m.opponent, m.competition, m.match_date) == ("Nice", "Élite", "2026-11-28")
    listing = client.get("/matches?modifie=1").text
    assert "data-match-edited" in listing and ">Nice<" in listing
    assert 'value="2026-11-28"' in client.get(f"/matches/{mid}/modifier").text
    # date effacée volontairement
    client.post(f"/matches/{mid}/modifier", data={"opponent": "Nice", "competition": "", "match_date": ""})
    assert _get(mid).match_date == ""


def test_invalid_input_is_refused_without_change():
    client, uid = _client()
    mid = _match(uid, "2026-01-02")
    assert client.post(f"/matches/{mid}/modifier", data={"opponent": "  ", "match_date": ""}).status_code == 400
    assert client.post(f"/matches/{mid}/modifier", data={"opponent": "X", "match_date": "31/02/2026"}).status_code == 400
    m = _get(mid)
    assert (m.opponent, m.match_date) == ("Nicee", "2026-01-02")


def test_other_user_cannot_edit():
    _owner, uid = _client()
    mid = _match(uid)
    other, _ = _client()
    assert other.get(f"/matches/{mid}/modifier").status_code == 404
    assert other.post(f"/matches/{mid}/modifier", data={"opponent": "Pirate"}).status_code == 404
    assert _get(mid).opponent == "Nicee"


def test_legacy_date_kept_when_field_left_empty():
    client, uid = _client()
    mid = _match(uid, "28/11/2026")
    page = client.get(f"/matches/{mid}/modifier").text
    assert "data-legacy-date" in page and "28/11/2026" in page and 'name="match_date" value=""' in page
    client.post(f"/matches/{mid}/modifier", data={"opponent": "Nice", "match_date": ""})
    assert _get(mid).match_date == "28/11/2026"
    client.post(f"/matches/{mid}/modifier", data={"opponent": "Nice", "match_date": "2026-11-28"})
    assert _get(mid).match_date == "2026-11-28"
