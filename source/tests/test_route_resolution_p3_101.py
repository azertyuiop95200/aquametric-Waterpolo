"""P3-101 : la résolution de `tests/route_resolution.py` désigne bien la route qu'un vrai appel exécute."""
import uuid

import pytest
from fastapi.testclient import TestClient

from main import app
from tests.route_resolution import served_module, served_route


class _Spy:
    """Enveloppe ASGI qui note la route choisie par Starlette (`scope["route"]` / `scope["endpoint"]`)."""

    def __init__(self, inner):
        self.inner = inner
        self.endpoint = None

    async def __call__(self, scope, receive, send):
        try:
            await self.inner(scope, receive, send)
        finally:
            self.endpoint = scope.get("endpoint")


@pytest.fixture()
def spy_client():
    spy = _Spy(app)
    client = TestClient(spy)
    email = f"p3101-{uuid.uuid4().hex[:8]}@example.com"
    client.post("/register", data={"name": "P3101", "email": email, "password": "password123"})
    return spy, client


@pytest.mark.parametrize("method,path", [
    ("GET", "/analysis-library"),
    ("GET", "/analysis-library/999999"),
    ("GET", "/matches/new"),
    ("GET", "/matches/999999/analysis/result"),
    ("POST", "/matches/999999/analysis/start"),
    ("POST", "/matches"),
])
def test_resolution_matches_real_call(spy_client, method, path):
    spy, client = spy_client
    client.request(method, path, follow_redirects=False)
    assert spy.endpoint is not None, path
    assert served_route(app, method, path).endpoint is spy.endpoint, path


def test_included_router_masks_later_direct_route():
    """Le cas qui trompait la lecture de `app.routes` : une route ajoutée APRÈS l'inclusion d'un routeur apparaît
    dans `app.routes`, mais le routeur inclus plus tôt sert l'adresse (vérifié aussi par un vrai appel)."""
    from fastapi import APIRouter, FastAPI

    def included():
        return {"servi_par": "inclus"}

    def direct():
        return {"servi_par": "direct"}

    demo = FastAPI()
    router = APIRouter()
    router.add_api_route("/bibliotheque", included, methods=["GET"])
    demo.include_router(router)
    demo.add_api_route("/bibliotheque", direct, methods=["GET"])
    assert served_route(demo, "GET", "/bibliotheque").endpoint is included
    assert TestClient(demo).get("/bibliotheque").json() == {"servi_par": "inclus"}


def test_unknown_address_resolves_to_nothing():
    assert served_route(app, "GET", "/adresse/inexistante/p3-101") is None
