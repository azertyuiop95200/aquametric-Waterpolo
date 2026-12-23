"""P2-1236 : après « Créer un extrait » / « Extraits automatiques » (section « Extraits d'étude » de la page du match), la
redirection vers « /matches/{id}#evidence » était renvoyée au rapport par premium-product.js (statut dans analysis_flow) :
l'extrait créé n'était pas montré. Retour sur la page du match (``?workspace=1``) à la section des extraits."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from db import SessionLocal  # noqa: E402


def _client_and_match():
    from fastapi.testclient import TestClient
    from main import app
    from models import Club, Event, Match, Team, User
    client = TestClient(app)
    email = f"p21236-{uuid.uuid4().hex[:10]}@example.com"
    client.post("/register", data={"name": "Coach", "email": email, "password": "password123"})
    with SessionLocal() as db:
        user = db.query(User).filter(User.email == email).one()
        club = Club(name="Caen", owner_id=user.id)
        db.add(club)
        db.flush()
        team = Team(owner_id=user.id, club_id=club.id, name=f"Caen {uuid.uuid4().hex[:6]}")
        db.add(team)
        db.flush()
        match = Match(owner_id=user.id, team_id=team.id, opponent="Sète", video_url="https://youtu.be/abcdefghik1",
                      video_source="youtube", status="analysis_ready")
        db.add(match)
        db.flush()
        db.add(Event(match_id=match.id, event_type="goal", second=42.0, note="contre"))
        db.commit()
        return client, match.id


def test_extrait_manuel_revient_a_la_section_extraits():
    client, mid = _client_and_match()
    r = client.post(f"/matches/{mid}/evidence", data={"artifact_type": "bookmark", "second": "30", "title": "Repli"},
                    follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"] == f"/matches/{mid}?workspace=1#evidence"
    page = client.get(f"/matches/{mid}?workspace=1").text
    assert "Repli" in page.split('id="evidence"', 1)[1]


def test_extraits_automatiques_reviennent_a_la_section_extraits():
    client, mid = _client_and_match()
    r = client.post(f"/matches/{mid}/evidence/auto", follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"] == f"/matches/{mid}?workspace=1#evidence"
