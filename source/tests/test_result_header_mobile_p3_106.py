"""P3-106 : en-tête de la page résultat sur téléphone (390 px).

Avant : le score codé « 1–0 » se coupait sur deux lignes (« 1– » / « 0 ») et le bandeau « partiel : périodes … »
chevauchait le texte « score codé » ; le menu « Match ▾ » (P2-343) débordait à droite de l'écran.
"""
import uuid

import pytest

CSV = "periode,chrono,equipe,type,bonnet\n1,7:00,A,but,5\n"


def test_score_on_one_line_and_no_horizontal_scroll():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright absent")
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p3106-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("match.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "L'Étoile"},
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
        page.goto(f"http://aqua.test/matches/{match_id}/analysis/result")
        page.wait_for_timeout(300)
        score = page.locator("#heroScore b")
        line_h = score.evaluate("e => parseFloat(getComputedStyle(e).lineHeight) || "
                                "parseFloat(getComputedStyle(e).fontSize) * 1.3")
        height = score.evaluate("e => e.getBoundingClientRect().height")
        partial = page.locator("#heroScorePartial").bounding_box()
        label_box = page.locator("#heroScore small").bounding_box()
        page.click("#matchMenu summary")
        page.wait_for_timeout(100)
        width = page.evaluate("document.documentElement.scrollWidth")
        menu = page.locator("#matchMenu .menu-list").bounding_box()
        browser.close()
    assert height < 1.6 * line_h, (height, line_h)  # une seule ligne
    assert partial and label_box and partial["y"] >= label_box["y"]
    assert width <= 390, width
    assert menu["x"] >= 0 and menu["x"] + menu["width"] <= 390, menu
