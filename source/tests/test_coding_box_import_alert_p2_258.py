"""P2-258 : import rapide « Importer » de la page de codage avec une feuille de totaux par joueuse : l'alerte disait
« 0 événement importé » (codage pourtant intact, feuille enregistrée) ; la réponse JSON d'un import mixte ne donnait pas
le nombre de joueuses de la feuille."""
import os
import uuid

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CSV = "periode,chrono,equipe,joueur,type,issue\n1,5:00,A,3,tir,but\n1,4:00,B,9,tir,arret\n"
BOX = "Equipe;Bonnet;Nom;Buts;Tirs\nLyon;4;Durand;3;5\nNice;9;Blanc;4;9\n"


def _client_and_match():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2258-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return client, int(r.headers["location"].split("/")[2])


def test_mixed_import_json_reports_box_players():
    client, match_id = _client_and_match()
    r = client.post(f"/matches/{match_id}/codage/import", headers={"accept": "application/json"},
                    files=[("files", ("m.csv", CSV.encode(), "text/csv")), ("files", ("f.csv", BOX.encode(), "text/csv"))],
                    data={"mode": "remplacer"})
    assert r.status_code == 200, r.text
    assert r.json()["evenements"] == 2 and r.json()["feuille_joueuses"] == 2


def test_box_sheet_quick_import_alert_in_browser(tmp_path):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright absent")
    client, match_id = _client_and_match()
    box = tmp_path / "feuille.csv"
    box.write_text(BOX, encoding="utf-8")

    def handle(route):
        req = route.request
        if not req.url.startswith("http://aqua.test"):
            return route.fulfill(body="")
        path = req.url.replace("http://aqua.test", "")
        if req.method == "POST":
            # Playwright n'expose pas le contenu des fichiers d'une requête interceptée (partie vide) : remis ici.
            body = (req.post_data_buffer or b"").replace(
                b'filename="feuille.csv"\r\nContent-Type: text/csv\r\n\r\n\r\n',
                b'filename="feuille.csv"\r\nContent-Type: text/csv\r\n\r\n' + BOX.encode() + b'\r\n')
            resp = client.post(path, content=body,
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
        page.set_input_files("#imp", str(box))
        page.wait_for_timeout(300)
        # P3-520 : « Importer » passe le fichier au formulaire d'import complet (options par fichier), puis l'envoi
        # mène au bandeau d'import du rapport (plus complet que l'ancienne alerte).
        info = page.inner_text('#saveinfo')
        assert "1 fichier prêt" in info, info
        assert page.locator("#codingSwapFiles input[name=fichiers_inverses]").count() == 1
        page.click("#serverImport button[type=submit]")
        page.wait_for_timeout(1500)
        banner = page.inner_text("body")
        browser.close()
    assert not errors, errors
    confirm = [m for t, m in dialogs if t == "confirm"]
    assert confirm and "feuille de totaux par joueuse est enregistrée à part" in confirm[0]
    assert "Feuille de totaux : 2 joueuses enregistrées." in banner, banner[:600]
    assert "0 événement" not in banner
    # le codage est intact
    assert client.get(f"/matches/{match_id}/statistiques.csv").text.count("\n") >= 3
