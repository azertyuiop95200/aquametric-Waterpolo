"""P2-1241 : import de stats d'un match EXISTANT refusé par le serveur (ici : colonne « Temps » dont le sens n'est pas
précisé) — « Revenir au formulaire » rechargeait la page résultat avec le volet « Importer un fichier de stats »
refermé et ses réglages remis à zéro. Le volet est rouvert et montré, les réglages rétablis une seule fois (pas les
fichiers) ; un envoi réussi ou un autre formulaire ne fait jamais réapparaître une ancienne saisie."""
import os
import uuid
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import pytest

pytest.importorskip("fastapi")

AMBIGUOUS_CSV = "periode,temps,equipe,joueur,type,issue\n1,7:30,A,4,tir,but\n"
STATIC = Path(__file__).resolve().parents[1] / "static"


def _client_and_match():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21241-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": "https://www.youtube.com/watch?v=abc"},
                    follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    return client, match_id


def _error_page(client, match_id, referer_path):
    r = client.post(f"/matches/{match_id}/codage/import",
                    headers={"accept": "text/html", "referer": f"http://testserver{referer_path}"},
                    files=[("files", ("ev.csv", AMBIGUOUS_CSV.encode(), "text/csv"))],
                    data={"mode": "ajouter", "equipe_fichiers": "B"}, follow_redirects=False)
    assert r.status_code == 400, r.text
    return r.text


def test_both_import_forms_keep_their_entry_and_error_page_marks_the_page():
    client, match_id = _client_and_match()
    result = client.get(f"/matches/{match_id}/analysis/result").text
    coding = client.get(f"/matches/{match_id}/codage").text
    for html, form_id in ((result, "statsImportForm"), (coding, "codingImportForm")):
        tag = html[html.index(f'id="{form_id}"'):]
        assert "data-form-draft" in tag[:tag.index(">")]
        assert "/static/form-draft.js" in html
    html = _error_page(client, match_id, f"/matches/{match_id}/analysis/result")
    assert f'id="formErrorBack" href="/matches/{match_id}/analysis/result"' in html
    assert 'sessionStorage.setItem("aquametric.formErrorBack"' in html


def _run(client, match_id, error: bool):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright absent")
    result_path = f"/matches/{match_id}/analysis/result"
    page_html = client.get(result_path).text
    error_html = _error_page(client, match_id, result_path)
    posts = []

    def handle(route):
        req = route.request
        path = req.url.split("http://aqua.test", 1)[-1].split("?")[0]
        if path.startswith("/static/") and (STATIC / path[len("/static/"):]).is_file():
            return route.fulfill(body=(STATIC / path[len("/static/"):]).read_bytes(),
                                 content_type="application/javascript" if path.endswith(".js") else "text/css")
        if req.method == "POST" and path.endswith("/preview"):
            return route.fulfill(body="{}", content_type="application/json")
        if req.method == "POST":
            posts.append(path)
            if error:
                return route.fulfill(status=400, body=error_html, content_type="text/html")
            return route.fulfill(body="<p id='ok'>importé</p>", content_type="text/html")
        if path == result_path:
            return route.fulfill(body=page_html, content_type="text/html")
        return route.fulfill(body="", content_type="text/plain")

    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:  # navigateur non installé sur la machine de test
            pytest.skip(f"chromium indisponible : {exc}")
        context = browser.new_context(**p.devices["iPhone 13"])
        page = context.new_page()
        page.route("**/*", handle)
        page.goto(f"http://aqua.test{result_path}")
        page.wait_for_load_state("load")
        page.evaluate("document.getElementById('statsImport').open = true")
        page.select_option("#statsImportForm select[name=mode]", "ajouter")
        page.select_option("#fileTeamSelect", "B")
        page.select_option("#timeColumnSelect", "temps_ecoule")
        page.set_input_files("#statsImportForm input[type=file]", files=[{
            "name": "ev.csv", "mimeType": "text/csv", "buffer": AMBIGUOUS_CSV.encode()}])
        page.click("#statsImportForm button[type=submit]")
        page.wait_for_load_state("load")
        if error:
            page.click("#formErrorBack")
        else:
            page.wait_for_selector("#ok")
            page.goto(f"http://aqua.test{result_path}")
        page.wait_for_load_state("load")
        page.wait_for_timeout(400)
        state = page.evaluate("""() => ({
            open: document.getElementById('statsImport').open,
            mode: document.querySelector('#statsImportForm select[name=mode]').value,
            fileTeam: document.getElementById('fileTeamSelect').value,
            time: document.getElementById('timeColumnSelect').value,
            note: (document.getElementById('formDraftRestored') || {}).textContent || ''})""")
        page.reload()
        page.wait_for_load_state("load")
        page.wait_for_timeout(200)
        after_reload = page.evaluate("[document.getElementById('statsImport').open, "
                                     "document.getElementById('timeColumnSelect').value]")
        browser.close()
    assert posts == [f"/matches/{match_id}/codage/import"]
    return state, after_reload


def test_back_to_form_reopens_the_import_panel_with_its_settings():
    client, match_id = _client_and_match()
    state, after_reload = _run(client, match_id, error=True)
    assert state["open"] is True
    assert (state["mode"], state["fileTeam"], state["time"]) == ("ajouter", "B", "temps_ecoule")
    assert "Fichiers à choisir de nouveau" in state["note"]
    assert after_reload == [False, ""]  # rétabli une seule fois


def test_successful_import_never_brings_the_old_settings_back():
    client, match_id = _client_and_match()
    state, _ = _run(client, match_id, error=False)
    assert state["open"] is False and state["time"] == "" and state["note"] == ""


def _run_video_attach(client, match_id, envoi: bool):
    """P2-1243 : formulaires vidéo de la page résultat (importer / remplacer / ajouter des parties). Leur envoi est
    repris par resumable-upload.js (envoi natif annulé, data-envoi="1", puis form.submit()) : simulé ici."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright absent")
    result_path = f"/matches/{match_id}/analysis/result"
    page_html = client.get(result_path).text
    assert 'id="attachMatchVideo" data-form-draft' in page_html
    error_html = client.post(f"/matches/{match_id}/video/attach",
                             headers={"accept": "text/html", "referer": f"http://testserver{result_path}"},
                             files=[("video_file", ("notes.txt", b"pas une video", "text/plain"))],
                             follow_redirects=False)
    assert error_html.status_code >= 400 and "formErrorBack" in error_html.text
    posts = []

    def handle(route):
        req = route.request
        path = req.url.split("http://aqua.test", 1)[-1].split("?")[0]
        if path.startswith("/static/") and (STATIC / path[len("/static/"):]).is_file():
            return route.fulfill(body=(STATIC / path[len("/static/"):]).read_bytes(),
                                 content_type="application/javascript" if path.endswith(".js") else "text/css")
        if req.method == "POST":
            posts.append(path)
            return route.fulfill(status=400, body=error_html.text, content_type="text/html")
        if path == result_path:
            return route.fulfill(body=page_html, content_type="text/html")
        return route.fulfill(body="", content_type="text/plain")

    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:
            pytest.skip(f"chromium indisponible : {exc}")
        page = browser.new_page()
        # Écouteur enregistré AVANT les scripts de la page, comme resumable-upload.js (chargé avant form-draft.js).
        page.add_init_script("""document.addEventListener('submit', e => {
            if (e.target.id !== 'attachMatchVideo') return;
            e.preventDefault();
            if (!%s) return;  // envoi annulé : rien ne part
            e.target.dataset.envoi = '1';
            setTimeout(() => HTMLFormElement.prototype.submit.call(e.target), 50);
        });""" % ("true" if envoi else "false"))
        page.route("**/*", handle)
        page.goto(f"http://aqua.test{result_path}")
        page.wait_for_load_state("load")
        page.evaluate("document.getElementById('attachVideoDetails').open = true")
        page.set_input_files("#attachMatchVideo input[type=file]", files=[{
            "name": "match.mp4", "mimeType": "video/mp4", "buffer": b"0" * 64}])
        page.click("#attachMatchVideo button[type=submit]")
        page.wait_for_timeout(500)
        draft_saved = page.evaluate("!!sessionStorage.getItem('aquametric.formDraft')")
        note = ""
        if envoi:
            page.wait_for_selector("#formErrorBack")
            page.click("#formErrorBack")
            page.wait_for_load_state("load")
            page.wait_for_timeout(400)
            note = page.evaluate("(document.querySelector('#attachMatchVideo #formDraftRestored') || {}).textContent || ''")
        browser.close()
    return posts, draft_saved, note


def test_video_form_taken_over_by_chunked_upload_still_comes_back_ready():
    client, match_id = _client_and_match()
    posts, _, note = _run_video_attach(client, match_id, envoi=True)
    assert posts == [f"/matches/{match_id}/video/attach"]
    assert "Fichiers à choisir de nouveau" in note


def test_cancelled_video_submit_keeps_no_draft():
    client, match_id = _client_and_match()
    posts, draft_saved, _ = _run_video_attach(client, match_id, envoi=False)
    assert posts == [] and draft_saved is False
