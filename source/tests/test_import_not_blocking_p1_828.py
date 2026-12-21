"""P1-828 : import de stats, enregistrement du codage et envoi d'une station ne tournent plus sur la boucle
d'événements (un gros fichier figeait le site pour tous), sans perdre l'exclusion mutuelle qu'elle apportait."""
import asyncio
import os
import threading
import time
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import httpx
import pytest
from fastapi.testclient import TestClient

import main
import match_stats_routes
import station_routes

CSV = b"periode;chrono;equipe;bonnet;evenement;resultat\n1;5:00;A;3;tir;but\n1;4:00;B;4;tir;but\n"


def _match():
    client = TestClient(main.app)
    assert client.post("/register", data={"name": "T", "email": f"nb-{uuid.uuid4().hex}@example.org",
                                          "password": "motdepasse123", "club_name": "C"},
                       follow_redirects=False).status_code == 303
    r = client.post("/stats/import/new", data={"opponent": "Nice", "team_name": "Rouen"},
                    files=[("files", ("a.csv", CSV, "text/csv"))], follow_redirects=False)
    assert r.status_code == 303, r.text
    return client, int(r.headers["location"].split("/")[2])


def _together(client, calls):
    """Toutes les requêtes dans UNE boucle d'événements (comme le serveur), en même temps."""
    async def run():
        transport = httpx.ASGITransport(app=main.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver",
                                     cookies=dict(client.cookies)) as http:
            return await asyncio.gather(*(http.request(method, url, **kw) for method, url, kw in calls))
    return asyncio.run(run())


@pytest.mark.parametrize("target", ["import", "save"])
def test_work_runs_outside_the_event_loop_thread(monkeypatch, target):
    client, match_id = _match()
    seen = []
    name = "merge_csv_files" if target == "import" else "validate_payload"
    original = getattr(match_stats_routes, name)

    def spy(*args, **kwargs):
        try:
            asyncio.get_running_loop()
            seen.append("boucle")
        except RuntimeError:
            seen.append("fil")
        return original(*args, **kwargs)

    monkeypatch.setattr(match_stats_routes, name, spy)
    if target == "import":
        r = client.post(f"/matches/{match_id}/codage/import", files=[("files", ("b.csv", CSV, "text/csv"))],
                        headers={"accept": "application/json"})
    else:
        r = client.post(f"/api/matches/{match_id}/codage", json={"events": [], "revision": 1})
    assert r.status_code == 200, r.text
    assert seen == ["fil"]


def test_simultaneous_saves_still_detect_the_conflict(monkeypatch):
    client, match_id = _match()
    current = client.get(f"/api/matches/{match_id}/codage").json()
    original = match_stats_routes.validate_payload
    running, overlap = threading.Semaphore(1), []

    def slow(*args, **kwargs):
        free = running.acquire(blocking=False)
        overlap.append(not free)
        time.sleep(0.15)
        if free:
            running.release()
        return original(*args, **kwargs)

    monkeypatch.setattr(match_stats_routes, "validate_payload", slow)
    body = {"events": current["events"], "equipes": current["equipes"], "revision": current["revision"]}
    codes = sorted(r.status_code for r in _together(client, [
        ("POST", f"/api/matches/{match_id}/codage", {"json": body})] * 3))
    assert overlap == [False] * 3
    assert codes == [200, 409, 409]  # le premier gagne, les autres sont prévenus : rien n'est écrasé


def test_simultaneous_imports_give_one_consistent_coding():
    client, match_id = _match()
    more = CSV.replace(b"5:00", b"3:00").replace(b"4:00", b"2:00")
    replies = _together(client, [("POST", f"/matches/{match_id}/codage/import", {
        "files": [("files", (f"{n}.csv", more.replace(b"3:00", f"3:0{n}".encode()), "text/csv"))],
        "data": {"mode": "ajouter"}, "headers": {"accept": "application/json"}}) for n in range(3)])
    assert [r.status_code for r in replies] == [200, 200, 200]
    assert sorted(r.json()["revision"] for r in replies) == [2, 3, 4]
    chronos = {e["chrono"] for e in client.get(f"/api/matches/{match_id}/codage").json()["events"]}
    assert {"3:00", "3:01", "3:02", "2:00", "5:00", "4:00"} <= chronos  # aucun ajout perdu


def test_station_results_saved_outside_the_loop(monkeypatch):
    seen = []

    def fake(request, db, user, body):
        seen.append(threading.current_thread() is loop_thread[0])
        return station_routes.JSONResponse({"ok": True})

    loop_thread = []

    async def token_probe():
        loop_thread.append(threading.current_thread())

    class _User:
        id = 987654

    monkeypatch.setattr(station_routes, "_token_user", lambda *_: _User())
    monkeypatch.setattr(station_routes, "_station_save_locked", fake)

    async def run():
        await token_probe()
        transport = httpx.ASGITransport(app=main.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as http:
            return await http.post("/api/station/import", json={})
    assert asyncio.run(run()).status_code == 200
    assert seen == [False]


def test_station_import_still_records_when_the_key_was_used():
    from sqlalchemy import select
    from db import SessionLocal
    from models import User
    _, match_id = _match()
    token = "aqs_" + uuid.uuid4().hex
    with SessionLocal() as db:
        owner = db.scalar(select(User.id).order_by(User.id.desc()))
        coded = db.scalar(select(match_stats_routes.MatchStatCoding.csv_text).where(
            match_stats_routes.MatchStatCoding.match_id == match_id))
        db.add(station_routes.StationToken(owner_id=owner, token_hash=station_routes._hash(token)))
        db.commit()
    body = {"station_key": uuid.uuid4().hex, "opponent": "Nice",
            "coding": {"csv": coded, "team_a": "Rouen", "team_b": "Nice"}}
    r = TestClient(main.app).post("/api/station/import", json=body, headers={"authorization": f"Bearer {token}"})
    assert r.status_code == 200, r.text
    with SessionLocal() as db:
        row = db.scalar(select(station_routes.StationToken).where(
            station_routes.StationToken.token_hash == station_routes._hash(token)))
        assert row.last_used_at is not None
