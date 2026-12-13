"""P1-355 : double envoi simultané des formulaires « liens YouTube du match » et « lier l'analyse tactique ».

Avant : routes synchrones (pool de fils) ; les deux envois lisaient « aucune ligne » puis inséraient chacun la leur →
IntegrityError (``match_id`` unique) = erreur 500 (constaté : 4 envois → [303, 500, 500, 500]).
"""
import os
import threading
import types
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

from main import app

LINKS = "https://www.youtube.com/watch?v=Guo_UU282pI\nhttps://www.youtube.com/watch?v=dQw4w9WgXcQ"


def _clients(n=3):
    first = TestClient(app, raise_server_exceptions=False)
    first.post("/register", data={"name": "D", "email": f"dbl-{uuid.uuid4().hex[:10]}@example.com",
                                  "password": "password123"})
    r = first.post("/analysis/url/create", data={"team_name": "A", "opponent": f"B{uuid.uuid4().hex[:5]}",
                                                 "competition": "F", "match_date": "2026-09-09",
                                                 "video_url": "https://www.youtube.com/watch?v=Guo_UU282pI"},
                   follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/", 1)[1].split("/", 1)[0])
    clients = [first]
    for _ in range(n - 1):
        other = TestClient(app, raise_server_exceptions=False)
        other.cookies.update(first.cookies)
        clients.append(other)
    return match_id, clients


def _together(n):
    """Fait attendre chaque envoi (au plus 1 s) entre la lecture et l'insertion : sans verrou, tous lisent « vide »."""
    barrier = threading.Barrier(n)

    def wait():
        try:
            barrier.wait(1)
        except threading.BrokenBarrierError:
            pass
    return wait


def _send_all(clients, url, data):
    codes = []

    def send(client):
        codes.append(client.post(url, data=data, follow_redirects=False).status_code)
    threads = [threading.Thread(target=send, args=(c,)) for c in clients]
    [t.start() for t in threads]
    [t.join() for t in threads]
    return codes


def test_simultaneous_youtube_parts_saves_never_fail(monkeypatch):
    import services.youtube_parts as youtube_parts
    match_id, clients = _clients()
    wait, real = _together(len(clients)), youtube_parts.keep_known_durations

    def slow(*a, **kw):
        wait()
        return real(*a, **kw)
    monkeypatch.setattr(youtube_parts, "keep_known_durations", slow)
    codes = _send_all(clients, f"/matches/{match_id}/youtube/parts", {"links": LINKS})
    assert codes == [303] * len(clients)
    page = clients[0].get(f"/matches/{match_id}/codage")
    assert page.status_code == 200 and "dQw4w9WgXcQ" in page.text


def test_simultaneous_tactics_links_never_fail(monkeypatch):
    import services.tactics_link as tactics_link
    import tracking_routes
    match_id, clients = _clients()
    monkeypatch.setattr(tracking_routes, "_done_tactics_jobs", lambda db, uid: [types.SimpleNamespace(id=424242)])
    wait, real = _together(len(clients)), tactics_link.parse_offset

    def slow(value):
        wait()
        return real(value)
    monkeypatch.setattr(tactics_link, "parse_offset", slow)
    codes = _send_all(clients, f"/matches/{match_id}/tactique/lier", {"job_id": "424242", "offset_s": "0"})
    assert codes == [303] * len(clients)
