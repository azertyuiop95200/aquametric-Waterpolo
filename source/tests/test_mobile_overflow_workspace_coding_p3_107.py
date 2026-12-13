"""P3-107 : pas de défilement horizontal à 390 px sur l'espace de travail du match et le codage.

Avant : `/match-analysis/{id}` (lien « Workspace détaillé » de la bibliothèque) faisait 1 467 px de large sur
téléphone (pistes de grille `auto` élargies par le tableau `min-width:1200px`) ; `/matches/{id}/codage` faisait
407 px (liste « Fichiers sans colonne équipe : … » non bornée).
"""
import uuid

import pytest

CSV = "periode,chrono,equipe,type,bonnet\n1,7:00,A,but,5\n2,5:00,B,tir,3\n"


@pytest.mark.parametrize("suffix", ["/match-analysis/{id}", "/matches/{id}/codage"])
def test_no_horizontal_scroll_on_phone(suffix):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright absent")
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p3107-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("match.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women",
                          "opponent": "L'Étoile de Saint-Jean-de-Luz"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/")[2])

    def handle(route):
        url = route.request.url
        if not url.startswith("http://aqua.test"):
            return route.fulfill(body="")
        resp = client.get(url.replace("http://aqua.test", ""))
        route.fulfill(status=resp.status_code, body=resp.content,
                      headers={"content-type": resp.headers.get("content-type", "text/html")})

    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:  # navigateur non installé sur la machine de test
            pytest.skip(f"chromium indisponible : {exc}")
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.route("**/*", handle)
        resp = page.goto("http://aqua.test" + suffix.format(id=match_id))
        page.wait_for_timeout(300)
        status = resp.status if resp else None
        width = page.evaluate("document.documentElement.scrollWidth")
        browser.close()
    assert status == 200
    assert width <= 390, width
