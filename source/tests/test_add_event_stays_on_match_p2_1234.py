"""P2-1234 : après « Ajouter un événement vérifié », la redirection vers « /matches/{id} » était renvoyée au rapport par
premium-product.js (statut dans analysis_flow) : l'événement enregistré n'était pas montré. Retour sur la page du match
(``?workspace=1`` désactive la redirection) à la chronologie."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from db import SessionLocal  # noqa: E402


def test_ajout_evenement_revient_a_la_chronologie_du_match():
    from fastapi.testclient import TestClient
    from main import app
    from models import Club, Match, Team, User
    client = TestClient(app)
    email = f"p21234-{uuid.uuid4().hex[:10]}@example.com"
    client.post("/register", data={"name": "Coach", "email": email, "password": "password123"})
    with SessionLocal() as db:
        user = db.query(User).filter(User.email == email).one()
        club = Club(name="Caen", owner_id=user.id)
        db.add(club)
        db.flush()
        team = Team(owner_id=user.id, club_id=club.id, name=f"Caen {uuid.uuid4().hex[:6]}")
        db.add(team)
        db.flush()
        match = Match(owner_id=user.id, team_id=team.id, opponent="Sète", video_source="none", status="analysis_ready")
        db.add(match)
        db.commit()
        mid = match.id
    r = client.post(f"/matches/{mid}/events", data={"event_type": "goal", "second": "55", "note": "contre"},
                    follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"] == f"/matches/{mid}?workspace=1#matchTimeline"
    page = client.get(f"/matches/{mid}?workspace=1").text
    timeline = page.split('id="matchTimeline"', 1)[1]
    assert "contre" in timeline
    # le script de redirection vers le rapport ne s'applique pas avec ?workspace
    js = open(os.path.join(os.path.dirname(__file__), "..", "static", "premium-product.js"), encoding="utf-8").read()
    assert "has('workspace')" in js
