"""P2-1245 : codage au bord du bassin sans vidéo (ou lecteur YouTube bloqué) : « Restant » restait figé, toutes les
actions prenaient le même chrono (rapport : évolution du score fausse, cf. P1-1244). Désormais un chrono en direct
(démarrer / arrêter comme le chronométreur) fait défiler le temps restant, et une action sans instant vidéo qui reprend
le même chrono que la précédente est signalée (jamais corrigée en devinant)."""
import os
import uuid

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CSV = "periode,chrono,equipe,joueur,type,issue\n1,5:00,A,3,tir,but\n"


def _client_and_match():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21245-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return client, int(r.headers["location"].split("/")[2])


def _page(client, match_id, body):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright absent")

    def handle(route):
        req = route.request
        if not req.url.startswith("http://aqua.test"):
            return route.fulfill(body="")
        path = req.url.replace("http://aqua.test", "")
        if req.method == "POST":
            resp = client.post(path, content=req.post_data_buffer or b"",
                               headers={k: v for k, v in req.headers.items() if k.lower() in ("content-type", "accept")})
        else:
            resp = client.get(path)
        route.fulfill(status=resp.status_code, body=resp.content,
                      headers={"content-type": resp.headers.get("content-type", "text/html")})

    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:
            pytest.skip(f"chromium indisponible : {exc}")
        page = browser.new_page()
        page.route("**/*", handle)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("dialog", lambda d: d.dismiss())
        page.goto(f"http://aqua.test/matches/{match_id}/codage")
        page.wait_for_timeout(300)
        out = body(page)
        browser.close()
    assert not errors, errors
    return out


def _secs(v):
    m, s = v.split(":")
    return int(m) * 60 + int(s)


def test_live_clock_runs_and_stops():
    client, match_id = _client_and_match()

    def body(page):
        page.fill("#clock", "8:00")
        page.click("#clockRun")
        page.wait_for_timeout(2400)
        running = page.input_value("#clock")
        label = page.text_content("#clockRun")
        page.click("#clockRun")
        stopped = page.input_value("#clock")
        page.wait_for_timeout(1300)
        return running, label, stopped, page.input_value("#clock"), page.text_content("#clockRun")

    running, label, stopped, later, label2 = _page(client, match_id, body)
    assert 477 <= _secs(running) <= 478, running
    assert "Arrêter" in label
    assert later == stopped  # arrêté : le chrono ne bouge plus
    assert "Chrono" in label2


def test_same_clock_without_video_warned_but_not_with_live_clock():
    client, match_id = _client_and_match()

    def body(page):
        page.fill("#clock", "6:10")
        page.evaluate("add('tir:arret')")
        first = page.text_content("#msg")
        page.evaluate("add('tir:hors_cadre')")
        second = page.text_content("#msg")
        page.click("#clockRun")
        page.wait_for_timeout(1300)
        page.evaluate("add('tir:arret')")
        third = page.text_content("#msg")
        chronos = page.evaluate("st.ev.slice(-3).map(e=>e.chrono)")
        return first, second, third, chronos

    first, second, third, chronos = _page(client, match_id, body)
    assert "même chrono" not in first
    assert "même chrono que l'action précédente (1 6:10)" in second, second
    assert "même chrono" not in third
    assert chronos[:2] == ["6:10", "6:10"]  # rien n'est corrigé en devinant
    assert _secs(chronos[2]) < _secs("6:10")


def test_live_clock_controls_present():
    from pathlib import Path
    html = (Path(__file__).resolve().parents[1] / "templates" / "match_coding.html").read_text(encoding="utf-8")
    assert 'id="clockRun"' in html
    assert "if(!v.paused||$('#clock').matches(':focus'))return;" in html


def test_space_toggles_live_clock_without_video_p2_1247():
    """P2-1247 : sans vidéo lisible, la barre d'espace (lecture/pause) démarre et arrête le chrono en direct."""
    client, match_id = _client_and_match()

    def body(page):
        page.fill("#clock", "8:00")
        page.click("h1")
        page.keyboard.press(" ")
        page.wait_for_timeout(1300)
        label = page.text_content("#clockRun")
        page.keyboard.press(" ")
        return label, page.text_content("#clockRun"), page.input_value("#clock")

    label, label2, clock = _page(client, match_id, body)
    assert "Arrêter" in label
    assert "Chrono" in label2 and "Arrêter" not in label2
    assert _secs(clock) < 480
