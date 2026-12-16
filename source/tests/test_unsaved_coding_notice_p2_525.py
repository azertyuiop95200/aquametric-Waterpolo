"""P2-525 : un codage resté non enregistré sur l'appareil (copie locale de « Coder le match ») n'était proposé qu'en
revenant sur la page de codage ; le rapport statistique et la page résultat affichaient des statistiques sans ces
actions sans le dire. Un avis (même règle que la page de codage, rien n'est enregistré ni restauré) les signale."""
import json
import os
import uuid

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CSV = "periode,chrono,equipe,joueur,type,issue\n1,5:00,A,3,tir,but\n1,4:00,B,9,tir,arret\n"


def _client_and_match():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2525-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return client, int(r.headers["location"].split("/")[2])


def _notice(client, match_id, path, stored):
    """Texte de l'avis visible (None si caché) dans Chromium, copie locale ``stored`` posée avant le chargement."""
    from playwright.sync_api import sync_playwright

    def handle(route):
        req = route.request
        if not req.url.startswith("http://aqua.test"):
            return route.fulfill(body="")
        resp = client.get(req.url.replace("http://aqua.test", ""))
        route.fulfill(status=resp.status_code, body=resp.content,
                      headers={"content-type": resp.headers.get("content-type", "text/html")})

    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:
            pytest.skip(f"chromium indisponible : {exc}")
        page = browser.new_page()
        if stored is not None:
            key = f"aquametric_codage_{match_id}"
            page.add_init_script(
                f"try{{localStorage.setItem({json.dumps(key)}, {json.dumps(json.dumps(stored))})}}catch(e){{}}")
        page.route("**/*", handle)
        posts, errors = [], []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("request", lambda r: posts.append(r.url) if r.method == "POST" else None)
        page.goto(f"http://aqua.test{path}")
        page.wait_for_timeout(1200)
        el = page.locator("#unsavedCodingNotice")
        assert el.count() == 1
        text = el.inner_text() if el.is_visible() else None
        browser.close()
    assert not errors, errors
    assert not posts, posts  # l'avis n'enregistre rien
    return text


def _need_playwright():
    try:
        import playwright  # noqa: F401
    except ImportError:
        pytest.skip("playwright absent")


def _base(client, match_id):
    j = client.get(f"/api/matches/{match_id}/codage").json()
    return j["events"], j["revision"]


def test_longer_unsaved_copy_is_announced_on_report_and_result_page():
    _need_playwright()
    client, mid = _client_and_match()
    events, rev = _base(client, mid)
    extra = dict(events[0], chrono="3:00")
    stored = {"parts": "", "ev": events + [extra], "sync": None, "dirty": True, "rev": rev}
    for path in (f"/matches/{mid}/statistiques", f"/matches/{mid}/analysis/result"):
        text = _notice(client, mid, path, stored)
        assert text and "3 actions sur cet appareil contre 2 enregistrées" in text, (path, text)
        assert "Coder le match" in text
    # rien n'a été enregistré
    assert _base(client, mid) == (events, rev)


def test_same_length_correction_at_same_revision_is_announced():
    _need_playwright()
    client, mid = _client_and_match()
    events, rev = _base(client, mid)
    changed = [dict(events[0], joueur="7"), events[1]]
    text = _notice(client, mid, f"/matches/{mid}/statistiques",
                   {"parts": "", "ev": changed, "sync": None, "dirty": True, "rev": rev})
    assert text and "actions corrigées ou supprimées" in text


def test_no_notice_when_copy_is_saved_identical_stale_or_absent():
    _need_playwright()
    client, mid = _client_and_match()
    events, rev = _base(client, mid)
    path = f"/matches/{mid}/statistiques"
    assert _notice(client, mid, path, None) is None
    # copie enregistrée (dirty false)
    assert _notice(client, mid, path, {"parts": "", "ev": events + [events[0]], "dirty": False, "rev": rev}) is None
    # copie identique au codage enregistré
    assert _notice(client, mid, path, {"parts": "", "ev": events, "dirty": True, "rev": rev}) is None
    # même longueur mais révision changée depuis (codage enregistré ailleurs) : comme la page de codage, rien
    assert _notice(client, mid, path, {"parts": "", "ev": [dict(events[0], joueur="7"), events[1]], "dirty": True,
                                       "rev": rev - 1}) is None
    # import « Remplacer » abouti (révision changée) : copie oubliée
    assert _notice(client, mid, path, {"parts": "", "ev": events + [events[0]], "dirty": True, "rev": rev - 1,
                                       "replacing": True}) is None
    # autre liste de liens YouTube : copie d'un autre découpage, jamais proposée
    assert _notice(client, mid, path, {"parts": "AAAAAAAAAAA", "ev": events + [events[0]], "dirty": True,
                                       "rev": rev}) is None


def test_notice_snippet_escapes_parts_signature_and_is_hidden_by_default():
    from match_stats_routes import unsaved_coding_notice

    class M:
        id = 5
        video_path = ""
    import match_stats_routes as m
    orig = m._youtube_parts
    m._youtube_parts = lambda db, mid: [{"video_id": "</script><b>"}]
    try:
        html = unsaved_coding_notice(None, M())
    finally:
        m._youtube_parts = orig
    assert "</script><b>" not in html and 'hidden' in html and "aquametric_codage_5" in html


def test_uncalibrated_youtube_part_mentions_capture_as_a_way_to_calibrate():
    """P3-526 : la durée d'une partie est aussi relevée en terminant sa capture (P0-9) : le texte « début non calé »
    de la page résultat et le refus 409 ne citaient que la page de codage."""
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p3526-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/analysis/url/create", data={
        "team_name": "Granville", "opponent": "Rivales", "video_url": "https://youtu.be/AAAAAAAAAAA",
        "extra_video_urls": "https://youtu.be/BBBBBBBBBBB", "input_device": "desktop"}, follow_redirects=False)
    mid = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    page = client.get(f"/matches/{mid}/analysis/result").text
    assert "début non calé (ouvrir les parties précédentes dans « Coder le match » ou terminer leur capture" in page
    r = client.get(f"/matches/{mid}/analysis/browser-capture?partie=2", headers={"accept": "application/json"})
    assert r.status_code == 409 and "terminez sa capture" in r.json()["detail"]
