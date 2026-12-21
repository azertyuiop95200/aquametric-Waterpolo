"""P1-349 : match enregistré par plusieurs liens YouTube — les lecteurs bornés (séance vidéo, signets de l'instantané
et export .zip, cartes de séquences tactiques) visent la BONNE partie à l'instant local, jamais la 1re partie à
l'instant de la chronologie assemblée ; aucun lecteur si l'instant n'est dans aucune partie calée."""
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from starlette.middleware.sessions import SessionMiddleware

import match_stats_models  # noqa: F401  (table match_youtube_parts)
import tactical_media_routes
from db import Base, get_db
from match_stats_models import MatchYoutubeParts
from models import Club, MediaArtifact, Match, Team, User
from services.youtube_parts import dumps
from video_session_routes import router

LINKS = [{"url": "https://youtu.be/AAAAAAAAAAA", "video_id": "AAAAAAAAAAA", "duration_s": 600},
         {"url": "https://youtu.be/BBBBBBBBBBB", "video_id": "BBBBBBBBBBB", "duration_s": 300}]


def _embed(url):
    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    return parsed.path.rsplit("/", 1)[-1], int(query["start"][0]), int(query["end"][0])


@pytest.fixture
def engine():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(User(id=1, email="1@example.com", password_hash="unused"))
        db.add(Club(id=1, owner_id=1, name="Club"))
        db.add(Team(id=1, owner_id=1, club_id=1, name="Équipe"))
        db.add(Match(id=1, owner_id=1, team_id=1, opponent="Adversaire", video_source="url",
                     video_url=LINKS[0]["url"]))
        db.add(Match(id=2, owner_id=1, team_id=1, opponent="Lien unique", video_source="url",
                     video_url="https://youtu.be/CCCCCCCCCCC"))
        db.add(MatchYoutubeParts(match_id=1, owner_id=1, parts_json=dumps(LINKS)))
        db.commit()
    yield engine
    engine.dispose()


@pytest.fixture
def client(engine):
    app = FastAPI()
    app.add_middleware(SessionMiddleware, secret_key="test-only")
    app.include_router(router)

    def database():
        with Session(engine) as db:
            yield db
    app.dependency_overrides[get_db] = database

    @app.post("/test-login/{uid}")
    def login(uid: int, request: Request):
        request.session["user_id"] = uid
        return {}
    c = TestClient(app)
    c.post("/test-login/1")
    return c


def test_video_session_plays_right_part_at_local_instant(client):
    payload = {"title": "Séance", "objective": "", "items": [
        {"match_id": 1, "title": "Partie 2", "start": 650, "end": 660},
        {"match_id": 1, "title": "Partie 1", "start": 10, "end": 20},
        {"match_id": 1, "title": "Au-delà des parties", "start": 1000, "end": 1010},
        {"match_id": 2, "title": "Lien unique", "start": 30, "end": 40}]}
    row = client.post("/api/video-sessions", json=payload).json()
    items = client.get(f"/api/video-sessions/{row['id']}").json()["items"]
    assert _embed(items[0]["embed"]) == ("BBBBBBBBBBB", 50, 60) and items[0]["embed_bounded"]
    assert _embed(items[1]["embed"]) == ("AAAAAAAAAAA", 10, 20)
    assert items[2]["embed"] == "" and items[2]["available"] is False  # rien de deviné
    assert items[2]["unplaced"] is True and not items[0]["unplaced"] and not items[3]["unplaced"]
    assert _embed(items[3]["embed"]) == ("CCCCCCCCCCC", 30, 40)


def test_session_player_keeps_server_bounds():
    js = open("static/video-session-builder.js", encoding="utf-8").read()
    assert "if (!item.embed_bounded)" in js
    assert "item.unplaced" in js and "parties YouTube calées" in js


def test_snapshot_bookmark_and_tactical_cards_use_right_part(engine):
    from services.analysis_product import analysis_snapshot
    with Session(engine) as db:
        db.add(MediaArtifact(match_id=1, artifact_type="bookmark", analysis_type="tactic", title="Signet",
                             second=652, start_second=650, end_second=660, external_url="https://youtu.be/x",
                             is_downloadable=False, source="test"))
        db.commit()
        match = db.get(Match, 1)
        rows = [r for r in analysis_snapshot(db, match)["artifacts"] if r["artifact_type"] == "bookmark"]
        assert _embed(rows[0]["segment_embed"]) == ("BBBBBBBBBBB", 50, 60)
        report = {"sequences": [{"start": 650, "duration": 10, "phase": "even_attack"},
                                {"start": 1000, "duration": 10, "phase": "even_attack"}]}
        cards = tactical_media_routes.enrich_sequence_cards(match, report, [])
        assert _embed(cards[0]["segment_embed"]) == ("BBBBBBBBBBB", 50, 60)
        assert cards[1]["segment_embed"] == ""
