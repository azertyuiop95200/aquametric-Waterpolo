"""P2-630 : liens lisibles en thème sombre sur les pages autonomes (suivi vidéo, codage, rapport statistique).

Avant : ces pages passent en fond sombre (#121417) avec « prefers-color-scheme: dark » mais ne donnaient aucune couleur
aux liens → bleu navigateur #0000ee, contraste 1,8–2,0 (mesuré dans Chromium) : « ← Rapport du match », « Coder le
match », « Suivi vidéo », « Tracking 3D »… quasi invisibles. Le bouton « Lancer le suivi » (blanc sur #5aa2f0) était à 2,7.
"""
import uuid

import pytest

CSV = "periode,chrono,equipe,type,bonnet\n1,7:00,A,but,5\n"


def _lum(rgb):
    def f(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = rgb
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def _ratio(a, b):
    la, lb = _lum(a), _lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def test_link_colour_rules_present():
    from pathlib import Path
    from analytics import report
    root = Path(__file__).resolve().parents[1]
    assert "a{color:var(--accent)}nav a{" in report.CSS
    assert "a{color:var(--acc)}" in (root / "templates" / "match_tracking.html").read_text(encoding="utf-8")
    assert "a{color:var(--acc)}" in (root / "templates" / "match_coding.html").read_text(encoding="utf-8")
    assert "background:var(--surface,Canvas)" in (root / "match_stats_routes.py").read_text(encoding="utf-8")


def test_links_readable_in_dark_scheme():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright absent")
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2630-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("match.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "Rivales"},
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

    js = """() => {
      const rgb = c => (c.match(/[\\d.]+/g) || []).slice(0, 3).map(Number);
      const bg = el => { for (let e = el; e; e = e.parentElement) { const c = getComputedStyle(e).backgroundColor;
                          const m = c.match(/[\\d.]+/g); if (m && (m.length < 4 || +m[3] > 0.9)) return rgb(c); }
                         return [255, 255, 255]; };
      return [...document.querySelectorAll('a')].filter(a => a.getBoundingClientRect().width && a.innerText.trim())
        .map(a => [a.innerText.trim().slice(0, 40), rgb(getComputedStyle(a).color), bg(a)]);
    }"""
    results = {}
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:  # navigateur non installé sur la machine de test
            pytest.skip(f"chromium indisponible : {exc}")
        page = browser.new_page(viewport={"width": 1280, "height": 900}, color_scheme="dark")
        page.route("**/*", handle)
        for path in ("suivi", "codage", "statistiques"):
            page.goto(f"http://aqua.test/matches/{match_id}/{path}")
            page.wait_for_timeout(200)
            results[path] = page.evaluate(js)
        browser.close()
    for path, links in results.items():
        assert links, path
        bad = [(t, fg, bg, round(_ratio(fg, bg), 2)) for t, fg, bg in links if _ratio(fg, bg) < 3]
        assert not bad, (path, bad[:5])
