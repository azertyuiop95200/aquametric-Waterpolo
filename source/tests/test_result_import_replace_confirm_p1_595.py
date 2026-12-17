"""P1-595 : « Importer un fichier de stats » depuis la page de résultat, mode « Remplacer le codage » (choix par défaut) :
les événements déjà codés étaient effacés sans aucune confirmation (la page de codage, elle, demande). Typique du parcours
« plusieurs fichiers de stats » importés l'un après l'autre : le 2ᵉ fichier effaçait le 1ᵉʳ en silence."""
import os
import uuid

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

pytest.importorskip("fastapi")

CSV = "periode,chrono,equipe,joueur,type,issue\n1,5:00,A,3,tir,but\n1,4:00,B,9,tir,arret\n1,3:00,A,4,tir,but\n"


def _client_and_match(with_coding):
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p1595-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": "https://www.youtube.com/watch?v=abc"},
                    follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    if with_coding:
        r = client.post(f"/matches/{match_id}/codage/import", files={"files": ("q1.csv", CSV.encode(), "text/csv")},
                        data={"mode": "remplacer"}, follow_redirects=False)
        assert r.status_code == 303, r.text
    return client, match_id


def _form_attr(html):
    form = html[html.index('id="statsImportForm"'):]
    return form[:form.index(">")]


def test_result_page_exposes_coded_count_for_confirmation():
    client, match_id = _client_and_match(True)
    html = client.get(f"/matches/{match_id}/analysis/result").text
    assert 'data-coded="3"' in _form_attr(html) and "confirm('Remplacer les '" in html
    client, match_id = _client_and_match(False)
    assert 'data-coded="0"' in _form_attr(client.get(f"/matches/{match_id}/analysis/result").text)


def test_replace_needs_confirmation_in_browser():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright absent")
    client, match_id = _client_and_match(True)
    html = client.get(f"/matches/{match_id}/analysis/result").text
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:
            pytest.skip(f"chromium indisponible : {exc}")
        page = browser.new_page()
        page.route("**/*", lambda route: route.fulfill(body=""))
        dialogs = []
        answer = {"ok": False}

        def on_dialog(d):
            dialogs.append(d.message)
            d.accept() if answer["ok"] else d.dismiss()
        page.on("dialog", on_dialog)
        page.set_content(html)
        submit = """mode => {const f = document.getElementById('statsImportForm');
            f.querySelector('select[name=mode]').value = mode; let prevented = null;
            f.addEventListener('submit', e => {prevented = e.defaultPrevented; e.preventDefault();}, {once: true});
            f.dispatchEvent(new Event('submit', {cancelable: true})); return prevented;}"""
        assert page.evaluate(submit, "remplacer") is True           # refusé : rien n'est envoyé
        assert dialogs and "Remplacer les 3 événements" in dialogs[-1]
        answer["ok"] = True
        assert page.evaluate(submit, "remplacer") is False          # confirmé : envoyé
        n = len(dialogs)
        assert page.evaluate(submit, "ajouter") is False and len(dialogs) == n  # « Ajouter » : aucune question
        browser.close()
