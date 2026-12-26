"""P2-1459 : page « Coder le match » avec la vidéo du match (sonde Chromium du passage 543).

Période et chrono sont lus au tableau (analyse vidéo) tant que des lectures encadrent l'instant vidéo. Dans un trou de
lectures (début d'un 2e fichier, ralenti, plan sans incrustation), la période et le chrono de la DERNIÈRE lecture
restaient affichés en silence et une action codée là les prenait (Q1 7:30 pour une action du début de Q2). Ils restent
affichés (rien n'est deviné) mais sont signalés figés, et l'action codée avec eux est signalée ; retapés : plus d'alerte.
"""
import os
import uuid

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def test_chrono_fige_hors_lectures_du_tableau_signale():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright absent")
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21459-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/matches", data={"team_name": f"Lille {uuid.uuid4().hex[:6]}", "opponent": "Nice",
                                      "category": "femmes"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/")[2])

    def handle(route):
        url = route.request.url
        if not url.startswith("http://aqua.test") or route.request.method != "GET":
            return route.fulfill(status=200, body="{}", headers={"content-type": "application/json"})
        resp = client.get(url.replace("http://aqua.test", ""))
        route.fulfill(status=resp.status_code, body=resp.content,
                      headers={"content-type": resp.headers.get("content-type", "text/html")})

    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:  # navigateur non installé sur la machine de test
            pytest.skip(f"chromium indisponible : {exc}")
        page = browser.new_page()
        page.route("**/*", handle)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("dialog", lambda d: d.accept(""))
        page.goto(f"http://aqua.test/matches/{match_id}/codage")
        # Instant de lecture simulé (la vidéo du match elle-même n'est pas nécessaire) ; lectures du tableau de
        # 2 fichiers Q1 + Q2 de 30 s chacun, comme la sonde.
        page.evaluate("""() => {let t = 0; Object.defineProperty(vid, 'currentTime', {configurable: true,
            get: () => t, set: x => { t = x; }});
            BOARD.push([0, 1, 480], [10, 1, 470], [20, 1, 460], [29.8, 1, 450], [32, 2, 478], [40, 2, 470]);}""")

        def at(t):
            page.evaluate(f"vid.currentTime = {t}")
            page.evaluate("vid.dispatchEvent(new Event('timeupdate'))")
            return (page.input_value("#per"), page.input_value("#clock"), page.inner_text("#syncinfo"),
                    page.evaluate("$('#clock').classList.contains('stale')"))

        lu = at(29.6)
        assert lu[:2] == ("1", "7:30") and lu[2].startswith("période et chrono lus") and not lu[3]
        fige = at(30.6)  # début de Q2 : aucune lecture, celle de Q1 reste affichée
        assert fige[:2] == ("1", "7:30") and fige[3]
        assert "dernière lecture" in fige[2] and "pas de cet instant" in fige[2]
        page.click("#tB")
        page.locator("#caps button").nth(3).click()
        page.locator("#evs button", has_text="Tir : arrêt").first.click()
        m = page.inner_text("#msg")
        assert "tableau non lu à cet instant" in m and "chrono 7:30 repris de la dernière lecture" in m, m
        page.fill("#clock", "7:59")
        page.select_option("#per", "2")
        saisi = at(30.6)
        assert saisi[:2] == ("2", "7:59") and not saisi[3]
        page.locator("#evs button", has_text="Tir : arrêt").first.click()
        assert "tableau non lu" not in page.inner_text("#msg")
        relu = at(40)  # tableau de nouveau lu : plus d'alerte
        assert relu[:2] == ("2", "7:50") and not relu[3]
        events = page.evaluate("() => st.ev.map(e => [e.periode, e.chrono, e.video_s])")
        browser.close()
    assert not errors, errors
    assert events == [[1, "7:30", "30.6"], [2, "7:59", "30.6"]]
