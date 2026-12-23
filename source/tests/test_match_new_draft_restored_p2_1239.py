"""P2-1239 : « Nouvelle analyse » refusée par le serveur (ici : colonne « Temps » d'un fichier de stats dont le sens
n'est pas précisé) — « Revenir au formulaire » ramenait un formulaire VIDE (champs en autocomplete="off") : sur
téléphone, équipes, compétition, réglages et liens étaient à retaper. La saisie est rétablie (pas les fichiers), et
seulement après la page d'erreur de ce formulaire : un envoi réussi ne la fait jamais réapparaître."""
import os
import uuid
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import pytest
from fastapi.testclient import TestClient

from main import app

AMBIGUOUS_CSV = "periode,temps,equipe,joueur,type,issue\n1,7:30,A,4,tir,but\n"
STATIC = Path(__file__).resolve().parents[1] / "static"


def _client():
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21239-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _error_page(client):
    r = client.post("/stats/import/new", headers={"accept": "text/html", "referer": "http://testserver/matches/new"},
                    files=[("files", ("ev.csv", AMBIGUOUS_CSV.encode(), "text/csv"))],
                    data={"team_name": "Granville", "category": "Women", "opponent": "Rivales"}, follow_redirects=False)
    assert r.status_code == 400, r.text
    return r.text


def test_error_page_of_a_post_marks_the_form_to_restore():
    client = _client()
    html = _error_page(client)
    assert 'id="formErrorBack" href="/matches/new"' in html
    assert 'sessionStorage.setItem("aquametric.formErrorBack"' in html and '"/matches/new"' in html
    form = client.get("/matches/new").text
    assert "/static/match-new-draft.js" in form
    # page d'erreur d'un GET (pas de formulaire envoyé) : aucune marque
    assert "aquametric.formErrorBack" not in client.get("/matches/999999999", headers={"accept": "text/html"}).text


def _run(error: bool):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright absent")
    client = _client()
    form_html = client.get("/matches/new").text
    error_html = _error_page(client)
    posts = []

    def handle(route):
        req = route.request
        path = req.url.split("http://aqua.test", 1)[-1].split("?")[0]
        if path.startswith("/static/") and (STATIC / path[len("/static/"):]).is_file():
            return route.fulfill(body=(STATIC / path[len("/static/"):]).read_text(encoding="utf-8"),
                                 content_type="application/javascript" if path.endswith(".js") else "text/css")
        if req.method == "POST" and path == "/stats/import/preview":  # aperçu des fichiers choisis (hors sujet)
            return route.fulfill(body="{}", content_type="application/json")
        if req.method == "POST":
            posts.append(path)
            if error:
                return route.fulfill(status=400, body=error_html, content_type="text/html")
            return route.fulfill(body="<p id='ok'>créé</p>", content_type="text/html")
        if path == "/matches/new":
            return route.fulfill(body=form_html, content_type="text/html")
        return route.fulfill(body="")

    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:  # navigateur non installé sur la machine de test
            pytest.skip(f"chromium indisponible : {exc}")
        context = browser.new_context(**p.devices["iPhone 13"])
        page = context.new_page()
        page.route("**/*", handle)
        page.goto("http://aqua.test/matches/new")
        page.fill("input[name=team_name]", "Granville")
        page.fill("input[name=opponent]", "Lille")
        page.fill("input[name=competition]", "Coupe de France")
        page.select_option("select[name=category]", "Women")
        page.click("#statsSettings summary")
        page.select_option("#statsFileTeam", "A")
        page.set_input_files("#statsFilesInput", files=[{"name": "ev.csv", "mimeType": "text/csv",
                                                          "buffer": AMBIGUOUS_CSV.encode()}])
        page.click("#statsFilesSubmit")
        page.wait_for_load_state("load")
        if error:
            page.click("#formErrorBack")
        else:
            page.wait_for_selector("#ok")
            page.goto("http://aqua.test/matches/new")
        page.wait_for_load_state("load")
        page.wait_for_timeout(300)
        state = page.evaluate("""() => ({
            opponent: document.querySelector('input[name=opponent]').value,
            team: document.querySelector('input[name=team_name]').value,
            competition: document.querySelector('input[name=competition]').value,
            category: document.querySelector('select[name=category]').value,
            fileTeam: document.getElementById('statsFileTeam').value,
            settingsOpen: document.getElementById('statsSettings').open,
            device: document.getElementById('analysisInputDevice').value,
            note: (document.getElementById('matchNewDraftRestored') || {}).textContent || ''})""")
        page.reload()
        page.wait_for_load_state("load")
        after_reload = page.evaluate("document.querySelector('input[name=opponent]').value")
        browser.close()
    assert posts == ["/stats/import/new"]
    return state, after_reload


def test_back_to_form_after_server_refusal_restores_the_typed_fields():
    state, after_reload = _run(error=True)
    assert state["opponent"] == "Lille" and state["team"] == "Granville"
    assert state["competition"] == "Coupe de France" and state["category"] == "Women"
    assert state["fileTeam"] == "A" and state["settingsOpen"] is True and state["device"] == "phone"
    assert "fichiers sont à choisir de nouveau" in state["note"]
    assert after_reload == ""  # rétabli une seule fois


def test_successful_submit_never_brings_the_old_entry_back():
    state, _ = _run(error=False)
    assert state["opponent"] == "" and state["note"] == ""
