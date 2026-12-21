"""P1-827 : l'actualisation des sources officielles (téléchargements synchrones) ne fige plus la boucle d'événements."""
import asyncio
import os
import threading
import time

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from services import official_data


class _FakeSession:
    def close(self):
        pass


def test_event_loop_stays_responsive_during_downloads(monkeypatch):
    started, done = threading.Event(), threading.Event()

    def slow_refresh(db, force=False, max_sources=20, should_stop=None):
        started.set()
        time.sleep(0.6)
        done.set()
        return []

    monkeypatch.setattr(official_data, "seed_official_sources", lambda db: None)
    monkeypatch.setattr(official_data, "refresh_due_sources", slow_refresh)

    async def scenario():
        task = asyncio.create_task(official_data.recurring_refresh_loop(_FakeSession))
        ticks = 0
        while not started.is_set():
            await asyncio.sleep(0.01)
        while not done.is_set():
            await asyncio.sleep(0.02)
            ticks += 1
        task.cancel()
        return ticks

    assert asyncio.run(scenario()) >= 5  # 0 ou 1 quand le téléchargement tourne sur la boucle


def test_server_stop_ends_the_pass_after_the_current_source(monkeypatch):
    seen = []

    class _Rows:
        def all(self):
            return ["a", "b", "c", "d"]

    class _Db(_FakeSession):
        def scalars(self, _query):
            return _Rows()

    stop = threading.Event()

    def fake_refresh(_db, source):
        seen.append(source)
        if source == "b":
            stop.set()
        return source

    monkeypatch.setattr(official_data, "source_is_due", lambda _s: True)
    monkeypatch.setattr(official_data, "refresh_source", fake_refresh)
    monkeypatch.setattr(official_data, "promote_official_fixtures", lambda _db: None)
    assert official_data.refresh_due_sources(_Db(), should_stop=stop.is_set) == ["a", "b"]
    assert official_data.refresh_due_sources(_Db()) == ["a", "b", "c", "d"]
