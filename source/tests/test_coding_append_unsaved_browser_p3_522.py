"""P3-522 : parcours navigateur « Importer » du journal de codage en mode « Ajouter » alors que le codage contient une
action NON encore enregistrée (enregistrement différé de 1,5 s) : l'action doit être enregistrée AVANT l'envoi du
formulaire, sinon le rechargement de la page la perdrait (lacune des passages 301-302 : aucun test navigateur)."""
import os
import uuid

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CSV = "periode,chrono,equipe,joueur,type,issue\n1,5:00,A,3,tir,but\n1,4:00,B,9,tir,arret\n"
EXTRA = "periode,chrono,equipe,joueur,type,issue\n2,6:00,B,11,tir,but\n"


def _client_and_match():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p3522-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return client, int(r.headers["location"].split("/")[2])


def _goal_lines(client, match_id):
    rows = client.get(f"/matches/{match_id}/statistiques.csv").text.splitlines()
    return [r for r in rows if ",but" in r or ";but" in r]


def test_append_import_saves_pending_coding_first_in_browser(tmp_path):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright absent")
    client, match_id = _client_and_match()
    extra = tmp_path / "suite.csv"
    extra.write_text(EXTRA, encoding="utf-8")
    posts = []

    def handle(route):
        req = route.request
        if not req.url.startswith("http://aqua.test"):
            return route.fulfill(body="")
        path = req.url.replace("http://aqua.test", "")
        if req.method == "POST":
            posts.append(path)
            # Playwright n'expose pas le contenu des fichiers d'une requête interceptée (partie vide) : remis ici.
            body = (req.post_data_buffer or b"").replace(
                b'filename="suite.csv"\r\nContent-Type: text/csv\r\n\r\n\r\n',
                b'filename="suite.csv"\r\nContent-Type: text/csv\r\n\r\n' + EXTRA.encode() + b'\r\n')
            resp = client.post(path, content=body, follow_redirects=True,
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
        # le filet « beforeunload » (envoi au départ de la page, non garanti par les navigateurs) est neutralisé :
        # seul l'enregistrement explicite avant l'envoi du formulaire est vérifié.
        page.add_init_script("""(() => {const add = window.addEventListener.bind(window);
            window.addEventListener = (t, f, o) => t === 'beforeunload' ? undefined : add(t, f, o);})()""")
        page.route("**/*", handle)
        dialogs, errors = [], []
        page.on("pageerror", lambda e: errors.append(str(e)))

        def on_dialog(d):
            dialogs.append((d.type, d.message))
            d.accept()
        page.on("dialog", on_dialog)
        page.goto(f"http://aqua.test/matches/{match_id}/codage")
        page.wait_for_timeout(300)
        # une action codée, pas encore enregistrée (l'enregistrement automatique attend 1,5 s)
        n = page.evaluate("""() => {const e=Object.assign({}, st.ev[0], {chrono:'2:00', joueur:'7', periode:1});
                                    st.ev.push(e); save(); return st.ev.length}""")
        assert n == 3
        assert "non enregistrées" in page.inner_text("#saveinfo")
        page.set_input_files("#imp", str(extra))
        page.wait_for_timeout(200)
        page.select_option("#serverImport select[name=mode]", "ajouter")
        page.click("#serverImport button[type=submit]")
        page.wait_for_timeout(2000)
        browser.close()
    assert not errors, errors
    # aucune demande de remplacement en mode « Ajouter »
    assert not [m for t, m in dialogs if t == "confirm" and "Remplacer" in m], dialogs
    # l'enregistrement du codage est parti AVANT l'import
    i_save = posts.index(f"/api/matches/{match_id}/codage")
    i_imp = posts.index(f"/matches/{match_id}/codage/import")
    assert i_save < i_imp, posts
    goals = _goal_lines(client, match_id)
    # 1 but d'origine + le but codé non enregistré (copie du 1er) + le but du fichier ajouté
    assert len(goals) == 3, goals


def test_unload_save_uses_keepalive_within_browser_limit():
    from pathlib import Path
    html = (Path(__file__).resolve().parents[1] / "templates" / "match_coding.html").read_text(encoding="utf-8")
    assert "window.addEventListener('beforeunload',e=>{if(dirty){push(true);" in html
    assert "keepalive:!!unload&&body.length<60000" in html
    # l'enregistrement différé et l'enregistrement avant import n'utilisent pas keepalive
    assert "timer=setTimeout(push,1500)" in html and "await push();if(!dirty)SF.submit()" in html
