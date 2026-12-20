"""P3-726 : colonne « Temps » / « Time » (ou « Min » + « Sec ») sans sens déclaré : l'import refusait le fichier APRÈS
l'envoi (et, sur Nouvelle analyse, après création du match). Une pré-lecture (même lecture que l'import) ouvre maintenant
le réglage « sens de la colonne Temps » dès le choix du fichier, sans jamais choisir à la place de l'utilisateur."""
import json
import os
import uuid
from pathlib import Path

import pytest

from analytics.app_bridge import files_needing_time_column

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

AMBIGU = "periode,temps,equipe,type,issue\n1,5:32,A,tir,but\n1,4:10,B,tir,arret\n"
EXPLICITE = "periode,chrono,equipe,type,issue\n1,5:32,A,tir,but\n"
MIN_SEC = "Period;Min;Sec;Team;Event;Result\n1;5;32;A;shot;goal\n"
JS = Path(__file__).resolve().parents[1] / "static" / "stats-swap-files.js"


def test_only_files_the_import_would_refuse_are_listed():
    files = [("a.csv", AMBIGU.encode()), ("b.csv", EXPLICITE.encode()), ("c.csv", MIN_SEC.encode())]
    assert files_needing_time_column(files) == ["a.csv", "c.csv"]
    assert files_needing_time_column([("b.csv", EXPLICITE)]) == []
    assert files_needing_time_column([]) == []


def test_declared_direction_makes_the_same_file_importable():
    # Cohérence avec l'import : le fichier signalé passe une fois le sens déclaré (sinon la question serait inutile).
    from analytics.app_bridge import merge_csv_files
    text, parsed, errors, _ = merge_csv_files([("a.csv", AMBIGU)], time_column="chrono")
    assert not errors and len(text.strip().splitlines()) == 3


def _client():
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    from main import app
    return TestClient(app)


def test_route_needs_login_and_lists_only_ambiguous_files():
    client = _client()
    files = [("files", ("a.csv", AMBIGU.encode(), "text/csv")), ("files", ("b.csv", EXPLICITE.encode(), "text/csv")),
             ("files", ("film.mp4", b"\x00" * 10, "video/mp4"))]
    assert client.post("/stats/import/preview", files=files, follow_redirects=False).status_code in (303, 307, 401)
    client.post("/register", data={"name": "P", "email": f"p3726-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/preview", files=files)
    assert r.status_code == 200 and r.json() == {"temps_a_preciser": ["a.csv"]}
    assert client.post("/stats/import/preview", files=[("files", ("b.csv", EXPLICITE.encode(), "text/csv"))]).json() \
        == {"temps_a_preciser": []}


def test_new_analysis_form_opens_the_time_setting_in_browser():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright absent")
    client = _client()
    client.post("/register", data={"name": "P", "email": f"p3726b-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    html = client.get("/matches/new").text
    assert 'id="statsTimeColumn"' in html and "stats-swap-files.js" in html
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:
            pytest.skip(f"chromium indisponible : {exc}")
        page = browser.new_page()
        calls = []

        def handle(route):
            url = route.request.url
            if url.endswith("/static/stats-swap-files.js"):
                route.fulfill(body=JS.read_text(encoding="utf-8"), content_type="application/javascript")
            elif url.endswith("/stats/import/preview"):
                calls.append(url)
                req = route.request
                r = client.post("/stats/import/preview", content=req.post_data_buffer,
                                headers={"content-type": req.headers["content-type"]})
                route.fulfill(status=r.status_code, body=r.text, content_type="application/json")
            elif url.startswith("http://app.test/matches/new"):
                route.fulfill(body=html, content_type="text/html")
            else:
                route.fulfill(body="")
        page.route("**/*", handle)
        page.goto("http://app.test/matches/new")
        assert page.evaluate("document.getElementById('statsSettings').open") is False
        page.set_input_files("#statsFilesInput", [{"name": "b.csv", "mimeType": "text/csv",
                                                   "buffer": EXPLICITE.encode()}])
        page.wait_for_timeout(300)
        assert calls and page.evaluate("document.getElementById('statsSettings').open") is False
        page.set_input_files("#statsFilesInput", [{"name": "match.csv", "mimeType": "text/csv",
                                                   "buffer": AMBIGU.encode()}])
        page.wait_for_selector("#statsTimeColumnPreview:not([hidden])")
        assert page.evaluate("document.getElementById('statsSettings').open") is True
        note = page.inner_text("#statsTimeColumnPreview")
        assert "match.csv" in note and "refusé" in note
        assert page.input_value("#statsTimeColumn") == ""  # jamais choisi à la place de l'utilisateur
        page.select_option("#statsTimeColumn", "chrono")
        assert page.evaluate("document.getElementById('statsTimeColumnPreview').hidden") is True
        browser.close()
