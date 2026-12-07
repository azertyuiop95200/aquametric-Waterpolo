import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from bs4 import BeautifulSoup
from fastapi.testclient import TestClient
from sqlalchemy import select

from db import SessionLocal
from intelligence_models import PlayerMatchEvaluation
from main import app
from models import (
    AutonomousAnalysis,
    AutonomousEventCandidate,
    Club,
    Match,
    Player,
    PlayerIntelligenceProfile,
    PlayerShotObservation,
    Team,
    User,
)


def _register(client: TestClient, email: str):
    response = client.post(
        "/register",
        data={"name": "Audit User", "email": email, "password": "password123"},
        follow_redirects=False,
    )
    assert response.status_code == 303


def test_private_clubs_are_isolated_between_users():
    token = uuid.uuid4().hex[:10]
    club_name = f"Private Club {token}"
    email_a = f"audit-a-{token}@example.com"
    email_b = f"audit-b-{token}@example.com"
    client_a = TestClient(app)
    client_b = TestClient(app)

    _register(client_a, email_a)
    response = client_a.post(
        "/clubs",
        data={"name": club_name, "country": "France", "division": "Audit", "category": "Women"},
        follow_redirects=False,
    )
    assert response.status_code == 303

    db = SessionLocal()
    try:
        user_a = db.scalar(select(User).where(User.email == email_a))
        private_club = db.scalar(select(Club).where(Club.name == club_name, Club.owner_id == user_a.id))
        assert private_club is not None
        private_club_id = private_club.id
        user_a_id = user_a.id
    finally:
        db.close()

    _register(client_b, email_b)
    response = client_b.get("/teams")
    assert response.status_code == 200
    assert club_name not in response.text

    response = client_b.post(
        "/teams",
        data={"name": f"Intruder Team {token}", "club_id": str(private_club_id), "category": "Women"},
        follow_redirects=False,
    )
    assert response.status_code == 400

    response = client_b.post(
        "/clubs",
        data={"name": club_name, "country": "France", "division": "Audit", "category": "Women"},
        follow_redirects=False,
    )
    assert response.status_code == 303

    db = SessionLocal()
    try:
        user_b = db.scalar(select(User).where(User.email == email_b))
        clubs = db.scalars(select(Club).where(Club.name == club_name).order_by(Club.id)).all()
        assert {club.owner_id for club in clubs} == {user_a_id, user_b.id}
        leaked_team = db.scalar(
            select(Team).where(Team.owner_id == user_b.id, Team.club_id == private_club_id)
        )
        assert leaked_team is None
    finally:
        db.close()


def test_report_json_uses_only_latest_autonomous_analysis_candidates():
    token = uuid.uuid4().hex[:10]
    email = f"audit-report-{token}@example.com"
    client = TestClient(app)
    _register(client, email)

    db = SessionLocal()
    try:
        user = db.scalar(select(User).where(User.email == email))
        shared_club = db.scalar(select(Club).where(Club.owner_id.is_(None)).order_by(Club.id))
        assert shared_club is not None
        team = Team(name=f"Report Team {token}", club_id=shared_club.id, owner_id=user.id, category="Women")
        db.add(team)
        db.flush()
        match = Match(
            owner_id=user.id,
            team_id=team.id,
            opponent="Audit Opponent",
            competition="Audit Cup",
            match_date="2026-08-28",
        )
        db.add(match)
        db.flush()

        old_analysis = AutonomousAnalysis(
            match_id=match.id,
            status="complete",
            summary_json='{"goal_candidates": 9}',
        )
        db.add(old_analysis)
        db.flush()
        db.add(
            AutonomousEventCandidate(
                analysis_id=old_analysis.id,
                match_id=match.id,
                second=12.0,
                event_type="goal_candidate",
                confidence_score=0.5,
                confidence_label="MEDIUM",
                summary="stale candidate",
            )
        )

        current_analysis = AutonomousAnalysis(
            match_id=match.id,
            status="complete",
            summary_json='{"goal_candidates": 1}',
        )
        db.add(current_analysis)
        db.flush()
        db.add(
            AutonomousEventCandidate(
                analysis_id=current_analysis.id,
                match_id=match.id,
                second=44.0,
                event_type="goal_candidate",
                confidence_score=0.8,
                confidence_label="HIGH",
                summary="current candidate",
            )
        )
        db.commit()
        match_id = match.id
    finally:
        db.close()

    response = client.get(f"/matches/{match_id}/report.json")
    assert response.status_code == 200
    payload = response.json()
    assert payload["data_quality"]["auto_candidates"] == 1
    assert payload["auto_summary"]["goal_candidates"] == 1
    assert payload["auto_candidates"] == [
        {
            "second": 44.0,
            "event_type": "goal_candidate",
            "confidence": "HIGH",
            "summary": "current candidate",
        }
    ]


def test_unified_player_profile_keeps_private_match_evaluations_tenant_scoped():
    token = uuid.uuid4().hex[:10]
    email_a = f"audit-profile-a-{token}@example.com"
    email_b = f"audit-profile-b-{token}@example.com"
    client_a = TestClient(app)
    client_b = TestClient(app)
    _register(client_a, email_a)
    _register(client_b, email_b)

    db = SessionLocal()
    try:
        user_a = db.scalar(select(User).where(User.email == email_a))
        user_b = db.scalar(select(User).where(User.email == email_b))
        shared_club = db.scalar(select(Club).where(Club.owner_id.is_(None)).order_by(Club.id))
        profile = db.scalar(select(PlayerIntelligenceProfile).order_by(PlayerIntelligenceProfile.id))
        assert shared_club is not None
        assert profile is not None

        team_a = Team(name=f"Profile A {token}", club_id=shared_club.id, owner_id=user_a.id, category="Women")
        team_b = Team(name=f"Profile B {token}", club_id=shared_club.id, owner_id=user_b.id, category="Women")
        db.add_all([team_a, team_b])
        db.flush()
        player_a = Player(team_id=team_a.id, name=profile.canonical_name, cap_number=7)
        player_b = Player(team_id=team_b.id, name=profile.canonical_name, cap_number=8)
        db.add_all([player_a, player_b])
        db.flush()
        match_a = Match(owner_id=user_a.id, team_id=team_a.id, opponent="Private A", competition="Audit", match_date="2026-08-28")
        match_b = Match(owner_id=user_b.id, team_id=team_b.id, opponent="Private B", competition="Audit", match_date="2026-08-28")
        db.add_all([match_a, match_b])
        db.flush()
        db.add_all([
            PlayerMatchEvaluation(
                match_id=match_a.id,
                player_id=player_a.id,
                overall=91.0,
                confidence_score=0.9,
                confidence_label="HIGH",
                role_snapshot="Audit role",
                summary=f"PRIVATE-A-{token}",
            ),
            PlayerMatchEvaluation(
                match_id=match_b.id,
                player_id=player_b.id,
                overall=73.0,
                confidence_score=0.7,
                confidence_label="MEDIUM",
                role_snapshot="Audit role",
                summary=f"PRIVATE-B-{token}",
            ),
        ])
        db.commit()
        profile_id = profile.id
    finally:
        db.close()

    response = client_b.get(f"/profiles/players/{profile_id}")
    assert response.status_code == 200
    assert f"PRIVATE-B-{token}" in response.text
    assert f"PRIVATE-A-{token}" not in response.text
    assert "73.0" in response.text
    assert "91.0" not in response.text


def test_shot_preference_profile_renders_nested_summary_contract():
    token = uuid.uuid4().hex[:10]
    client = TestClient(app)
    _register(client, f"audit-shots-{token}@example.com")

    db = SessionLocal()
    try:
        profile = PlayerIntelligenceProfile(
            canonical_name=f"Shot Audit {token}",
            role="Driver",
            roster_status="audit_fixture",
            confidence_score=0.9,
        )
        db.add(profile)
        db.flush()
        for second in (10.0, 20.0, 30.0):
            db.add(
                PlayerShotObservation(
                    profile_id=profile.id,
                    second=second,
                    pool_x=0.2,
                    pool_y=0.2,
                    goal_x=0.1,
                    goal_y=0.1,
                    outcome="goal",
                    shot_context="front_court",
                    shooter_side="right",
                    provenance="audit_fixture",
                    confidence_score=0.9,
                )
            )
        db.commit()
        profile_id = profile.id
    finally:
        db.close()

    response = client.get(f"/profiles/players/{profile_id}")
    assert response.status_code == 200
    visible_text = BeautifulSoup(response.text, "html.parser").get_text(" ", strip=True)
    assert "haut gauche" in visible_text
    assert "droite" in visible_text
    assert "100 % des tirs localisés" in visible_text
    assert "100 % des observations dont le côté est connu" in visible_text
    assert "None%" not in visible_text


def test_health_exposes_render_commit_when_runtime_provides_it(monkeypatch):
    commit = "abcdef0123456789abcdef0123456789abcdef01"
    monkeypatch.setenv("RENDER_GIT_COMMIT", commit)
    response = TestClient(app).get("/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["git_commit"] == commit
