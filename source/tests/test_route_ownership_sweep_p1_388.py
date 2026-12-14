"""P1-388 : balayage automatique de TOUTES les routes portant un identifiant de match ou d'équipe.

Le seul audit de propriété des données datait du passage 41 (lecture de code) ; plus de 200 passages ont ajouté des
routes depuis. Ce test énumère les routes réellement servies (y compris celles des routeurs inclus, invisibles dans
`app.routes` avec FastAPI ≥ 0.16x) et appelle chacune, avec chaque méthode, en tant qu'AUTRE utilisateur connecté :
- aucune réponse 2xx ne doit contenir les données du propriétaire (nom d'équipe unique) ;
- aucune méthode d'écriture (POST / PUT / PATCH / DELETE) ne doit réussir ;
- le match du propriétaire et son codage restent intacts.
Joueuses (`{player_id}`) et sessions vidéo (`{session_id}`) du propriétaire comprises.
Une nouvelle route ajoutée sans contrôle de propriété fait échouer ce test sans qu'il faille le modifier.
"""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient
from starlette.routing import Route

from db import SessionLocal
from main import app
from models import Match, Player
from sqlalchemy import select

WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def _client():
    client = TestClient(app)
    email = f"sweep-{uuid.uuid4().hex[:10]}@example.com"
    r = client.post("/register", data={"name": "Sweep", "email": email, "password": "password123"},
                    follow_redirects=False)
    assert r.status_code == 303
    return client


def _served_routes(routes):
    """Routes finales dans l'ordre de résolution, en descendant dans les routeurs inclus (`original_router`)."""
    for route in routes:
        inner = getattr(route, "original_router", None)
        if inner is not None:
            yield from _served_routes(inner.routes)
            continue
        yield route


def _owner_match(owner, secret):
    csv = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,7,tir,but\n1,6:00,B,4,tir,arret\n"
    r = owner.post("/stats/import/new", data={"team_name": secret, "opponent": "Adv" + secret},
                   files=[("files", ("m.csv", csv.encode(), "text/csv"))], follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(re.search(r"/matches/(\d+)", r.headers["location"]).group(1))
    with SessionLocal() as db:
        team_id = db.get(Match, match_id).team_id
    return match_id, team_id


def test_other_user_cannot_read_or_change_any_match_or_team_route():
    owner, intruder = _client(), _client()
    secret = "Zorglub" + uuid.uuid4().hex[:8]
    match_id, team_id = _owner_match(owner, secret)
    before = owner.get(f"/matches/{match_id}/statistiques.csv")
    assert before.status_code == 200 and "7" in before.text
    assert secret in owner.get(f"/matches/{match_id}/statistiques").text  # le témoin est bien visible du propriétaire

    r = owner.post(f"/teams/{team_id}/players", data={"name": "Joueuse" + secret, "cap_number": "7"},
                   follow_redirects=False)
    assert r.status_code < 400, r.text
    with SessionLocal() as db:
        player_id = db.scalar(select(Player.id).where(Player.team_id == team_id, Player.name == "Joueuse" + secret))
    assert player_id
    r = owner.post("/api/video-sessions", json={"title": "Seance" + secret, "objective": secret, "items": []})
    assert r.status_code == 201, r.text
    session_id = r.json()["id"]

    ids = {"match_id": match_id, "team_id": team_id, "player_id": player_id, "session_id": session_id}
    seen, leaks, writes = set(), [], []
    get_match_routes = 0
    for route in _served_routes(app.router.routes):
        if not isinstance(route, Route):
            continue
        params = re.findall(r"{(\w+)(?::\w+)?}", route.path)
        if not any(p in ids for p in params):
            continue
        for method in sorted(route.methods or ()):
            if method in {"HEAD", "OPTIONS"}:
                continue
            url = route.path
            for name in params:
                url = re.sub(r"{" + name + r"(?::\w+)?}", str(ids.get(name, 1)), url)
            if (method, url) in seen:
                continue
            seen.add((method, url))
            if method == "GET" and "match_id" in params:
                get_match_routes += 1
            resp = intruder.request(method, url, follow_redirects=False)
            if resp.status_code >= 300:
                continue
            if secret in resp.content.decode("utf-8", "ignore"):
                leaks.append((method, url, resp.status_code))
            if method in WRITE_METHODS:
                writes.append((method, url, resp.status_code))

    assert {"/players/", "/api/video-sessions/"} <= {part for _m, url in seen for part in ("/players/", "/api/video-sessions/") if part in url}
    assert get_match_routes >= 30, f"balayage trop court ({get_match_routes} routes GET de match) : énumération cassée ?"
    assert not leaks, f"données du propriétaire servies à un autre utilisateur : {leaks}"
    assert not writes, f"écriture acceptée sur le match / l'équipe d'un autre utilisateur : {writes}"

    after = owner.get(f"/matches/{match_id}/statistiques.csv")
    assert after.status_code == 200 and after.text == before.text
    with SessionLocal() as db:
        assert db.get(Match, match_id) is not None
        assert db.get(Player, player_id) is not None
    assert owner.get(f"/api/video-sessions/{session_id}").json()["objective"] == secret
