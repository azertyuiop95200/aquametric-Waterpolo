"""P1-358 : « actualisation forcée » des données officielles sans délai minimal.

Avant : n'importe quel compte connecté (inscription libre) pouvait envoyer ``POST /official-data/refresh`` avec
``force=1`` en boucle ; chaque envoi relançait jusqu'à 30 téléchargements séquentiels vers les sites des fédérations
(fil serveur bloqué, trafic répété vers des sites tiers, une ligne ``DataRefreshRun`` de plus à chaque fois). Après :
une source vérifiée il y a moins de ``FORCE_COOLDOWN_MINUTES`` n'est pas retéléchargée, même forcée ; une source
jamais vérifiée ou vérifiée depuis plus longtemps l'est toujours (la fonctionnalité reste).
"""
import os
import uuid
from datetime import timedelta

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient
from sqlalchemy import select

from db import SessionLocal
from main import app
from models import OfficialDataSource
from services import official_data


def _fake_refresh(calls):
    def refresh(db, source):
        calls.append(source.id)
        source.last_checked_at = official_data.utcnow()
        db.commit()
    return refresh


def _sources(db, ages_minutes):
    tag = uuid.uuid4().hex[:8]
    now = official_data.utcnow()
    made = []
    for i, age in enumerate(ages_minutes):
        src = OfficialDataSource(name=f"p1358 {tag} {i}", provider="Test", region="Test",
                                 url=f"https://example.test/{tag}/{i}", refresh_interval_hours=24, enabled=True,
                                 last_checked_at=None if age is None else now - timedelta(minutes=age))
        db.add(src)
        made.append(src)
    db.commit()
    return made


def test_forced_refresh_skips_sources_checked_moments_ago(monkeypatch):
    calls = []
    monkeypatch.setattr(official_data, "refresh_source", _fake_refresh(calls))
    monkeypatch.setattr(official_data, "promote_official_fixtures", lambda db: None)
    db = SessionLocal()
    try:
        fresh, old, never = _sources(db, [2, official_data.FORCE_COOLDOWN_MINUTES + 5, None])
        mine = {fresh.id, old.id, never.id}
        official_data.refresh_due_sources(db, force=True, max_sources=100_000)
        # la source vérifiée il y a 2 min n'est PAS retéléchargée ; les autres le sont (forçage toujours utile)
        assert old.id in calls and never.id in calls
        assert fresh.id not in calls
        # nouvel envoi immédiat (double clic, boucle) : plus aucun téléchargement
        calls.clear()
        official_data.refresh_due_sources(db, force=True, max_sources=100_000)
        assert not mine & set(calls)
        assert calls == []
    finally:
        db.close()


def test_route_spam_does_not_redownload(monkeypatch):
    calls = []
    monkeypatch.setattr(official_data, "refresh_source", _fake_refresh(calls))
    monkeypatch.setattr(official_data, "promote_official_fixtures", lambda db: None)
    import main
    monkeypatch.setattr(main, "refresh_due_sources", official_data.refresh_due_sources)
    client = TestClient(app)
    email = f"p1358-{uuid.uuid4().hex[:10]}@example.com"
    client.post("/register", data={"name": "Coach", "email": email, "password": "password123"})
    first = client.post("/official-data/refresh", data={"force": "1"}, follow_redirects=False)
    assert first.status_code == 303
    done = len(calls)
    for _ in range(3):
        assert client.post("/official-data/refresh", data={"force": "1"}, follow_redirects=False).status_code == 303
    assert len(calls) == done  # aucune source retéléchargée par les envois répétés
    with SessionLocal() as db:
        enabled = db.scalars(select(OfficialDataSource).where(OfficialDataSource.enabled == True)).all()
        assert all(official_data.checked_recently(s) for s in enabled[:30])
