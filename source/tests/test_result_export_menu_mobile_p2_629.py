"""P2-629 : page résultat sur téléphone (360 px).

Avant : le menu « Exporter ▾ » de l'en-tête s'ouvrait calé sur le bouton (au milieu de l'écran) avec une largeur
minimale de 260 px : ses liens (rapport HTML, ZIP, tableurs) sortaient de l'écran à droite (vérifié dans Chromium,
liste de 184 à 444 px). Il suit désormais la même règle que le menu « Match ▾ » (P3-106) : déplié sous le bouton.
"""
import uuid

import pytest

def test_export_menu_rule_covers_both_header_menus():
    from pathlib import Path
    html = (Path(__file__).resolve().parents[1] / "templates" / "analysis_result_clean_v2.html").read_text(encoding="utf-8")
    assert "#exportMenu .menu-list, #matchMenu .menu-list{position:static" in html


def test_export_menu_links_inside_screen_at_360px():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright absent")
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2629-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    # Match encore sans statistiques : bouton principal court « Coder le match » → « Exporter ▾ » au milieu de la ligne.
    r = client.post("/matches", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Men",
                                      "opponent": "Rivales"}, follow_redirects=False)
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
        page = browser.new_page(viewport={"width": 360, "height": 800})
        page.route("**/*", handle)
        page.goto(f"http://aqua.test/matches/{match_id}/analysis/result")
        page.wait_for_timeout(300)
        page.click("#exportMenu summary")
        page.wait_for_timeout(100)
        menu = page.locator("#exportMenu .menu-list").bounding_box()
        links = page.eval_on_selector_all("#exportMenu .menu-list a",
                                          "as => as.map(a => a.getBoundingClientRect().right)")
        width = page.evaluate("document.documentElement.scrollWidth")
        browser.close()
    assert width <= 360, width
    assert menu["x"] >= 0 and menu["x"] + menu["width"] <= 360, menu
    assert links and max(links) <= 360, links
