"""P1-206 : une joueuse de notre effectif ne peut pas être saisie au camp « adversaire »."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient
from sqlalchemy import select

from main import app
from db import SessionLocal
from models import Club, Event, Match, Team, Player


def _setup():
    client = TestClient(app)
    email = f"roster-{uuid.uuid4().hex[:10]}@example.com"
    client.post("/register", data={"name": "r", "email": email, "password": "password123"}, follow_redirects=False)
    db = SessionLocal()
    try:
        club_id = db.scalar(select(Club).where(Club.name == "Granville Water Polo")).id
    finally:
        db.close()
    name = f"Team {uuid.uuid4().hex[:6]}"
    client.post("/teams", data={"name": name, "club_id": str(club_id), "category": "Women"})
    db = SessionLocal()
    try:
        team = db.scalar(select(Team).where(Team.name == name))
        team_id = team.id
    finally:
        db.close()
    client.post(f"/teams/{team_id}/players", data={"name": "Ours", "cap_number": "4"})
    db = SessionLocal()
    try:
        player_id = db.scalar(select(Player).where(Player.team_id == team_id)).id
    finally:
        db.close()
    response = client.post(
        "/matches",
        data={"team_id": str(team_id), "opponent": "Opp", "competition": "Cup", "match_date": "", "video_url": ""},
        follow_redirects=False,
    )
    match_id = int(response.headers["location"].rsplit("/", 1)[-1])
    return client, match_id, player_id


def _count(match_id):
    db = SessionLocal()
    try:
        return len(db.scalars(select(Event).where(Event.match_id == match_id)).all())
    finally:
        db.close()


def test_manual_event_refuses_own_player_on_opponent_side():
    client, match_id, player_id = _setup()
    before = _count(match_id)
    r = client.post(f"/matches/{match_id}/events",
                    data={"event_type": "goal", "second": "10", "player_id": str(player_id), "perspective": "against"})
    assert r.status_code == 400
    assert "Adversaire" in r.text
    assert _count(match_id) == before
    ok = client.post(f"/matches/{match_id}/events",
                     data={"event_type": "goal", "second": "10", "player_id": "", "perspective": "against"},
                     follow_redirects=False)
    assert ok.status_code == 303
    assert _count(match_id) == before + 1


def test_url_analysis_event_refuses_own_player_on_opponent_side():
    client, match_id, player_id = _setup()
    db = SessionLocal()
    try:
        db.get(Match, match_id).video_url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        db.commit()
    finally:
        db.close()
    before = _count(match_id)
    r = client.post(f"/matches/{match_id}/url-analysis/events",
                    data={"event_type": "goal", "second": "10", "player_id": str(player_id), "perspective": "against"})
    assert r.status_code == 400
    assert _count(match_id) == before
    ok = client.post(f"/matches/{match_id}/url-analysis/events",
                     data={"event_type": "goal", "second": "12", "player_id": str(player_id), "perspective": "for"},
                     follow_redirects=False)
    assert ok.status_code == 303
    assert _count(match_id) == before + 1


def _perspectives(match_id):
    from models import EventContext
    db = SessionLocal()
    try:
        rows = db.scalars(select(Event).where(Event.match_id == match_id).order_by(Event.id)).all()
        out = []
        for event in rows:
            ctx = db.scalar(select(EventContext).where(EventContext.event_id == event.id))
            out.append((event.player_id, ctx.perspective if ctx else None))
        return out
    finally:
        db.close()


def test_own_player_on_neutral_side_is_recorded_as_ours():
    """P1-207 : « Neutre / incertain » + joueuse de notre effectif → enregistré « Notre équipe »."""
    client, match_id, player_id = _setup()
    r = client.post(f"/matches/{match_id}/events",
                    data={"event_type": "goal", "second": "10", "player_id": str(player_id), "perspective": "neutral"},
                    follow_redirects=False)
    assert r.status_code == 303
    r = client.post(f"/matches/{match_id}/events",
                    data={"event_type": "shot_on_target", "second": "20", "player_id": "", "perspective": "neutral"},
                    follow_redirects=False)
    assert r.status_code == 303
    rows = _perspectives(match_id)[-2:]
    assert rows[0] == (player_id, "for")
    assert rows[1] == (None, "neutral")


def test_url_analysis_own_player_on_neutral_side_is_recorded_as_ours():
    client, match_id, player_id = _setup()
    db = SessionLocal()
    try:
        db.get(Match, match_id).video_url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        db.commit()
    finally:
        db.close()
    r = client.post(f"/matches/{match_id}/url-analysis/events",
                    data={"event_type": "goal", "second": "10", "player_id": str(player_id), "perspective": "neutral"},
                    follow_redirects=False)
    assert r.status_code == 303
    assert _perspectives(match_id)[-1] == (player_id, "for")
