"""P2-1249 : codage sans vidéo — les actions sans instant vidéo qui partagent la même période et le même chrono
(chrono non avancé au bord du bassin) sont surlignées dans le journal et comptées au-dessus. Signalé seulement :
rien n'est corrigé en devinant (faute + exclusion au même instant reste possible)."""
import os
import uuid

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CSV = ("periode,chrono,equipe,joueur,type,issue\n"
       "1,5:00,A,3,tir,but\n1,5:00,B,4,tir,but\n1,4:30,A,5,tir,arret\n2,5:00,A,6,tir,hors_cadre\n")


def _client_and_match(csv=CSV):
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21249-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", csv.encode(), "text/csv"))],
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


def test_template_marks_same_clock_rows():
    src = open(os.path.join(os.path.dirname(__file__), "..", "templates", "match_coding.html"), encoding="utf-8").read()
    assert "sameClockGroups" in src and 'id="sameClockInfo"' in src


def _state(page):
    page.wait_for_selector("#tb tr")
    return page.evaluate("""() => ({
        info: document.querySelector('#sameClockInfo').hidden ? '' : document.querySelector('#sameClockInfo').textContent,
        rows: [...document.querySelectorAll('#tb tr')].map(tr => [tr.children[0].textContent, tr.querySelector('.evClock').textContent,
               tr.querySelector('.evClock').hasAttribute('data-same-clock')])})""")


def test_same_clock_rows_highlighted_in_browser():
    client, mid = _client_and_match()
    out = _page(client, mid, _state)
    flagged = sorted(r[1] for r in out["rows"] if r[2])
    assert flagged == ["⚠ 5:00", "⚠ 5:00"], out
    # même chrono 5:00 mais autre période : non signalé
    assert sum(1 for r in out["rows"] if r[1] == "5:00" and not r[2]) == 1, out
    assert out["info"].startswith("⚠ 2 actions"), out


def test_no_warning_when_clocks_differ():
    csv = "periode,chrono,equipe,joueur,type,issue\n1,5:00,A,3,tir,but\n1,4:00,B,4,tir,but\n"
    client, mid = _client_and_match(csv)
    out = _page(client, mid, _state)
    assert not any(r[2] for r in out["rows"]) and out["info"] == "", out
