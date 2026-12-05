"""Application installable : manifest, service worker et balises de la page."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

from main import app

client = TestClient(app)


def test_manifest_makes_the_site_installable():
    response = client.get("/manifest.webmanifest")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/manifest+json")
    data = response.json()
    assert data["display"] == "standalone" and data["start_url"].startswith("/") and data["scope"] == "/"
    sizes = {icon["sizes"] for icon in data["icons"]}
    assert {"192x192", "512x512"} <= sizes
    assert any(icon.get("purpose") == "maskable" for icon in data["icons"])
    for icon in data["icons"]:
        assert client.get(icon["src"]).status_code == 200, icon["src"]


def test_service_worker_is_served_at_root_and_never_touches_sessions():
    response = client.get("/sw.js")
    assert response.status_code == 200
    assert "javascript" in response.headers["content-type"]
    assert response.headers.get("cache-control") == "no-cache"
    body = response.text
    assert 'req.method !== "GET"' in body and "/static/offline.html" in body
    assert client.get("/static/offline.html").status_code == 200


def test_pages_link_the_manifest_and_register_the_worker():
    html = client.get("/login").text
    assert '<link rel="manifest" href="/manifest.webmanifest">' in html
    assert "/static/pwa.js" in html and "apple-touch-icon" in html
