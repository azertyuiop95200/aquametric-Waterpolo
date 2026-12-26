"""P1-1242 : sur la page de codage, « Voir le rapport » touché moins de 1,5 s après la dernière action (enregistrement
différé) quittait la page avant l'enregistrement : le rapport statistique s'affichait SANS les dernières actions (le
but de la fin du match manquait). Désormais le lien attend l'enregistrement, puis ouvre le rapport ; un envoi déjà
parti est attendu (pas de 2e envoi avec l'ancienne révision → conflit 409)."""
import os
import uuid

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CSV = "periode,chrono,equipe,joueur,type,issue\n1,5:00,A,3,tir,but\n1,4:00,B,9,tir,arret\n"


def _client_and_match():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p11242-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return client, int(r.headers["location"].split("/")[2])


def _goal_lines(client, match_id):
    rows = client.get(f"/matches/{match_id}/statistiques.csv").text.splitlines()
    return [r for r in rows if ",but" in r or ";but" in r]


def _run(client, match_id, wait_before_click_ms):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright absent")
    posts, pages = [], []

    def handle(route):
        req = route.request
        if not req.url.startswith("http://aqua.test"):
            return route.fulfill(body="")
        path = req.url.replace("http://aqua.test", "")
        if req.method == "POST":
            posts.append(path)
            resp = client.post(path, content=req.post_data_buffer or b"", follow_redirects=True,
                               headers={k: v for k, v in req.headers.items() if k.lower() in ("content-type", "accept")})
        else:
            pages.append(path)
            resp = client.get(path)
        route.fulfill(status=resp.status_code, body=resp.content,
                      headers={"content-type": resp.headers.get("content-type", "text/html")})

    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:
            pytest.skip(f"chromium indisponible : {exc}")
        page = browser.new_page()
        # filet « beforeunload » (envoi keepalive au départ, non garanti, en course avec le chargement du rapport)
        # neutralisé : seul l'enregistrement explicite avant d'ouvrir le rapport est vérifié.
        page.add_init_script("""(() => {const add = window.addEventListener.bind(window);
            window.addEventListener = (t, f, o) => t === 'beforeunload' ? undefined : add(t, f, o);})()""")
        page.route("**/*", handle)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(f"http://aqua.test/matches/{match_id}/codage")
        page.wait_for_timeout(300)
        n = page.evaluate("""() => {const e=Object.assign({}, st.ev[0], {chrono:'0:30', joueur:'7', periode:4});
                                    st.ev.push(e); save(); return st.ev.length}""")
        assert n == 3
        page.wait_for_timeout(wait_before_click_ms)
        page.click("text=Voir le rapport")
        page.wait_for_url("**/statistiques", timeout=10000)
        report = page.content()
        browser.close()
    assert not errors, errors
    return posts, pages, report


def test_report_link_waits_for_pending_coding():
    client, match_id = _client_and_match()
    posts, pages, report = _run(client, match_id, 0)
    assert posts == [f"/api/matches/{match_id}/codage"], posts
    assert pages[-1] == f"/matches/{match_id}/statistiques"
    goals = _goal_lines(client, match_id)
    assert len(goals) == 2, goals  # but d'origine + but codé juste avant le clic


def test_report_link_during_inflight_save_no_conflict():
    """Clic juste après le départ de l'envoi différé (1,5 s) : un seul envoi, pas de 409, rapport à jour."""
    client, match_id = _client_and_match()
    posts, pages, report = _run(client, match_id, 1520)
    assert posts.count(f"/api/matches/{match_id}/codage") == 1, posts
    assert pages[-1] == f"/matches/{match_id}/statistiques"
    assert len(_goal_lines(client, match_id)) == 2


def test_report_link_guard_present():
    from pathlib import Path
    html = (Path(__file__).resolve().parents[1] / "templates" / "match_coding.html").read_text(encoding="utf-8")
    assert "if(!dirty)location.href=u.href" in html
    assert "dirty=gen!==g" in html
