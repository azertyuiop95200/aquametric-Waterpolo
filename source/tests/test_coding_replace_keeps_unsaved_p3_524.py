"""P3-524 : « Importer » › « Remplacer » effaçait la copie locale des actions non enregistrées AVANT l'envoi : si l'import
était refusé, ou ne contenait qu'une feuille de totaux par joueuse (codage laissé intact), ces actions étaient perdues.
Maintenant la copie est gardée (marquée « replacing ») : codage remplacé (révision changée) = oubliée sans question ;
codage intact = proposée au retour sur la page de codage."""
import os
import uuid

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CSV = "periode,chrono,equipe,joueur,type,issue\n1,5:00,A,3,tir,but\n1,4:00,B,9,tir,arret\n"
BOX = "Equipe;Bonnet;Nom;Buts;Tirs\nLyon;4;Durand;3;5\nNice;9;Blanc;4;9\n"
NEW = "periode,chrono,equipe,joueur,type,issue\n2,6:00,B,11,tir,but\n"


def _client_and_match():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p3524-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return client, int(r.headers["location"].split("/")[2])


def _scenario(tmp_path, name, content):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright absent")
    client, match_id = _client_and_match()
    f = tmp_path / name
    f.write_text(content, encoding="utf-8")

    def handle(route):
        req = route.request
        if not req.url.startswith("http://aqua.test"):
            return route.fulfill(body="")
        path = req.url.replace("http://aqua.test", "")
        if req.method == "POST":
            head = f'filename="{name}"\r\nContent-Type: text/csv\r\n\r\n'.encode()
            body = (req.post_data_buffer or b"").replace(head + b"\r\n", head + content.encode() + b"\r\n")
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
        page.route("**/*", handle)
        dialogs, errors = [], []
        page.on("pageerror", lambda e: errors.append(str(e)))

        def on_dialog(d):
            dialogs.append((d.type, d.message))
            d.accept()
        page.on("dialog", on_dialog)
        page.goto(f"http://aqua.test/matches/{match_id}/codage")
        page.wait_for_timeout(300)
        page.evaluate("""() => {st.ev.push(Object.assign({}, st.ev[0], {chrono:'2:00', joueur:'7'})); save()}""")
        page.set_input_files("#imp", str(f))
        page.wait_for_timeout(200)
        page.select_option("#serverImport select[name=mode]", "remplacer")
        page.click("#serverImport button[type=submit]")
        page.wait_for_timeout(1500)
        before_return = len(dialogs)
        page.goto(f"http://aqua.test/matches/{match_id}/codage")
        page.wait_for_timeout(2500)  # enregistrement différé de 1,5 s si la copie est restaurée
        stored = page.evaluate(f"() => localStorage.getItem('aquametric_codage_{match_id}')")
        browser.close()
    assert not errors, errors
    goals = [e for e in client.get(f"/api/matches/{match_id}/codage").json()["events"] if e.get("issue") == "but"]
    return [m for t, m in dialogs[before_return:] if t == "confirm"], goals, stored


def test_box_sheet_replace_keeps_unsaved_actions_and_offers_them(tmp_path):
    confirms, goals, _ = _scenario(tmp_path, "feuille.csv", BOX)
    assert confirms and "n'a pas modifié le codage" in confirms[0], confirms
    # but d'origine + action restaurée puis enregistrée
    assert len(goals) == 2 and {g["joueur"] for g in goals} == {"3", "7"}, goals


def test_successful_replace_forgets_local_copy_without_question(tmp_path):
    confirms, goals, stored = _scenario(tmp_path, "nouveau.csv", NEW)
    assert not confirms, confirms
    assert [g["joueur"] for g in goals] == ["11"]
    assert stored and '"dirty":false' in stored and '"ev":[]' in stored
