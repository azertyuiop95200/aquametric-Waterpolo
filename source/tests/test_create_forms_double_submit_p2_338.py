"""P2-338 : double envoi des formulaires de création (club, équipe, joueuse, séance…).

Avant : deux clics rapprochés sur « Créer » (équipe) ou « Ajouter » (joueuse) créaient deux équipes / deux fiches de
la même joueuse (ses statistiques codées se partageaient ensuite entre deux fiches). Après : (1) le serveur ne crée
pas de doublon exact (même club + nom + catégorie ; même équipe + nom + bonnet) ; (2) `app.js` n'envoie qu'une fois
un formulaire POST classique par chargement de page, sans toucher aux formulaires gérés en JavaScript.
"""
import os
import time
import uuid
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from db import SessionLocal
from main import app
from models import Club, Player, Team

ROOT = Path(__file__).resolve().parents[1]


def _client():
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2338-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _club(client):
    name = f"Club {uuid.uuid4().hex[:8]}"
    client.post("/clubs", data={"name": name, "country": "France", "division": "", "category": "Women"})
    with SessionLocal() as db:
        return db.scalar(select(Club).where(Club.name == name)).id


def test_same_team_posted_twice_is_created_once():
    client = _client()
    club_id = _club(client)
    name = f"Équipe {uuid.uuid4().hex[:6]}"
    for _ in range(2):
        r = client.post("/teams", data={"name": name, "club_id": str(club_id), "category": "Women"},
                        follow_redirects=False)
        assert r.status_code == 303
    with SessionLocal() as db:
        assert len(db.scalars(select(Team).where(Team.name == name)).all()) == 1
    # une autre catégorie reste une autre équipe
    client.post("/teams", data={"name": name, "club_id": str(club_id), "category": "Men"})
    with SessionLocal() as db:
        assert len(db.scalars(select(Team).where(Team.name == name)).all()) == 2


def test_same_player_posted_twice_is_added_once():
    client = _client()
    club_id = _club(client)
    tname = f"Équipe {uuid.uuid4().hex[:6]}"
    client.post("/teams", data={"name": tname, "club_id": str(club_id), "category": "Women"})
    with SessionLocal() as db:
        team_id = db.scalar(select(Team).where(Team.name == tname)).id
    for _ in range(2):
        r = client.post(f"/teams/{team_id}/players", data={"name": "Léa Martin", "cap_number": "7"},
                        follow_redirects=False)
        assert r.status_code == 303
    client.post(f"/teams/{team_id}/players", data={"name": "Léa Martin", "cap_number": "9"})  # autre bonnet
    client.post(f"/teams/{team_id}/players", data={"name": "Sans Bonnet", "cap_number": ""})
    client.post(f"/teams/{team_id}/players", data={"name": "Sans Bonnet", "cap_number": ""})
    with SessionLocal() as db:
        caps = sorted((p.name, p.cap_number or -1) for p in db.scalars(select(Player).where(Player.team_id == team_id)))
    assert caps == [("Léa Martin", 7), ("Léa Martin", 9), ("Sans Bonnet", -1)]


def test_accented_case_variants_are_duplicates():
    """Passage 232 : lower() SQLite ne connaît que l'ASCII — « ÉQUIPE X » et « équipe x » faisaient deux équipes,
    « ÉLODIE » et « Élodie » deux fiches de la même joueuse."""
    client = _client()
    club_id = _club(client)
    tag = uuid.uuid4().hex[:6]
    for name in (f"Équipe {tag}", f"ÉQUIPE {tag.upper()}"):
        client.post("/teams", data={"name": name, "club_id": str(club_id), "category": "Women"})
    with SessionLocal() as db:
        teams = db.scalars(select(Team).where(Team.club_id == club_id)).all()
        assert len(teams) == 1
        team_id = teams[0].id
    for name in ("Élodie Durand", "ÉLODIE DURAND"):
        client.post(f"/teams/{team_id}/players", data={"name": name, "cap_number": "4"})
    with SessionLocal() as db:
        assert len(db.scalars(select(Player).where(Player.team_id == team_id)).all()) == 1


PAGE = """<!doctype html><html><body>
<form id="classic" method="post" action="/teams"><input name="name" value="A"><button id="b1">Créer</button></form>
<form id="js" method="post" action="/api/x"><button id="b2">Envoyer</button></form>
<form id="search" method="get" action="/cherche"><button id="b3">Chercher</button></form>
<script>
let jsSends = 0;
document.getElementById('js').addEventListener('submit', e => { e.preventDefault(); jsSends++; window.jsSends = jsSends; });
</script>
<script src="/static/app.js"></script>
</body></html>"""


def _browser_run(clicks_on):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright absent")
    js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
    requests = []

    def handle(route):
        req = route.request
        if req.url.startswith("http://aqua.test/static/app.js"):
            return route.fulfill(body=js, content_type="application/javascript")
        if req.url == "http://aqua.test/page":
            return route.fulfill(body=PAGE, content_type="text/html")
        if "/static/" in req.url:   # scripts chargés par app.js (traductions…) : hors sujet
            return route.fulfill(body="", content_type="application/javascript")
        requests.append((req.method, req.url.split("http://aqua.test", 1)[-1].split("?")[0]))
        time.sleep(0.4)   # serveur lent : la page est encore affichée au 2ᵉ clic
        return route.fulfill(body="ok")
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:
            pytest.skip(f"chromium indisponible : {exc}")
        page = browser.new_page()
        page.route("**/*", handle)
        page.goto("http://aqua.test/page")
        page.evaluate("([sel, n]) => { for (let i = 0; i < n; i++) setTimeout(() => document.querySelector(sel).click(), 120 * i); }",
                      clicks_on)
        page.wait_for_timeout(1500)
        js_sends = page.evaluate("window.jsSends || 0")
        browser.close()
    return requests, js_sends


def test_double_click_on_classic_post_form_sends_once():
    requests, _ = _browser_run(["#b1", 3])
    assert requests == [("POST", "/teams")]


def test_javascript_managed_form_is_not_blocked():
    requests, js_sends = _browser_run(["#b2", 2])
    assert requests == [] and js_sends == 2


def test_base_template_loads_guard():
    js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
    assert "P2-338" in js and "e.defaultPrevented" in js and "pageshow" in js
