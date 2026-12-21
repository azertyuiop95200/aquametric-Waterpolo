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
    assert r.status_code == 200 and r.json() == {"temps_a_preciser": ["a.csv"], "equipe_a_preciser": [], "domicile_a_preciser": [], "periode_a_preciser": []}
    assert client.post("/stats/import/preview", files=[("files", ("b.csv", EXPLICITE.encode(), "text/csv"))]).json() \
        == {"temps_a_preciser": [], "equipe_a_preciser": [], "domicile_a_preciser": [], "periode_a_preciser": []}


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
        # P3-727 : équipe des fichiers sans colonne équipe, noms saisis dans le même formulaire.
        page.fill("input[name=team_name]", "Lyon")
        page.fill("input[name=opponent]", "Nice")
        page.set_input_files("#statsFilesInput", [{"name": "x.csv", "mimeType": "text/csv",
                                                   "buffer": SANS_EQUIPE.encode()}])
        page.wait_for_selector("#statsFileTeamPreview:not([hidden])")
        assert "x.csv" in page.inner_text("#statsFileTeamPreview")
        assert page.input_value("#statsFileTeam") == ""
        browser.close()


# P3-727 : fichier d'une seule équipe (aucune colonne équipe) : équipe à déclarer, signalée avant l'envoi.
SANS_EQUIPE = "periode,chrono,type,issue\n1,5:32,tir,but\n1,4:00,tir,arret\n"


def test_team_question_only_with_both_team_names():
    from analytics.app_bridge import import_questions, team_aliases
    files = [("x.csv", SANS_EQUIPE), ("Lyon.csv", SANS_EQUIPE), ("a.csv", AMBIGU)]
    found = import_questions(files, aliases=team_aliases("Lyon", "Nice"), check_team=True)
    assert found == {"temps": ["a.csv"], "equipe": ["x.csv"], "domicile": []}  # Lyon.csv : nommé comme l'équipe, accepté par l'import
    assert import_questions(files)["equipe"] == []  # noms inconnus : jamais signalé (risque de faux refus)


def test_route_team_question_uses_owned_match_names():
    client = _client()
    client.post("/register", data={"name": "P", "email": f"p3727-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    files = [("files", ("x.csv", SANS_EQUIPE.encode(), "text/csv")),
             ("files", ("Nice.csv", SANS_EQUIPE.encode(), "text/csv"))]
    r = client.post("/stats/import/preview", files=files, data={"team_name": "Lyon", "opponent": "Nice"})
    assert r.json() == {"temps_a_preciser": [], "equipe_a_preciser": ["x.csv"], "domicile_a_preciser": [], "periode_a_preciser": []}
    assert client.post("/stats/import/preview", files=files).json()["equipe_a_preciser"] == []
    r = client.post("/analysis/url/create", data={"team_name": "Lyon", "opponent": "Nice",
                                                  "video_url": "https://www.youtube.com/watch?v=abc"},
                    follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    r = client.post("/stats/import/preview", files=files, data={"match_id": str(match_id)})
    assert r.json()["equipe_a_preciser"] == ["x.csv"]
    other = _client()
    other.post("/register", data={"name": "Q", "email": f"p3727o-{uuid.uuid4().hex[:10]}@example.com",
                                  "password": "password123"})
    assert other.post("/stats/import/preview", files=files, data={"match_id": str(match_id)}).status_code == 404
    # Cohérence avec l'import réel : le fichier signalé est refusé sans déclaration, accepté avec.
    r = client.post(f"/matches/{match_id}/codage/import", files=[files[0]], follow_redirects=False)
    assert r.status_code == 400 and "équipe" in r.text
    r = client.post(f"/matches/{match_id}/codage/import", files=[files[0]], data={"equipe_fichiers": "A"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text


# P3-729 : un fichier sans sens de temps NI équipe : la question d'équipe vient une fois le sens de « Temps » choisi.
NI_TEMPS_NI_EQUIPE = "periode,temps,type,issue\n1,5:32,tir,but\n"


def test_team_question_follows_the_declared_time_direction():
    from analytics.app_bridge import import_questions, team_aliases
    files, aliases = [("x.csv", NI_TEMPS_NI_EQUIPE)], team_aliases("Lyon", "Nice")
    assert import_questions(files, aliases, True) == {"temps": ["x.csv"], "equipe": [], "domicile": []}
    assert import_questions(files, aliases, True, time_column="chrono") == {"temps": [], "equipe": ["x.csv"], "domicile": []}


def test_route_reads_declared_time_direction_and_ignores_invalid_value():
    client = _client()
    client.post("/register", data={"name": "P", "email": f"p3729-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    files = [("files", ("x.csv", NI_TEMPS_NI_EQUIPE.encode(), "text/csv"))]
    base = {"team_name": "Lyon", "opponent": "Nice"}
    assert client.post("/stats/import/preview", files=files, data={**base, "colonne_temps": "chrono"}).json() == {
        "temps_a_preciser": [], "equipe_a_preciser": ["x.csv"], "domicile_a_preciser": [], "periode_a_preciser": []}
    assert client.post("/stats/import/preview", files=files, data={**base, "colonne_temps": "nimporte"}).json() == {
        "temps_a_preciser": ["x.csv"], "equipe_a_preciser": [], "domicile_a_preciser": [], "periode_a_preciser": []}


def test_coding_page_asks_team_after_time_in_browser():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright absent")
    client = _client()
    client.post("/register", data={"name": "P", "email": f"p3729b-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/analysis/url/create", data={"team_name": "Lyon", "opponent": "Nice",
                                                  "video_url": "https://www.youtube.com/watch?v=abc"},
                    follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    html = client.get(f"/matches/{match_id}/codage").text
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:
            pytest.skip(f"chromium indisponible : {exc}")
        page = browser.new_page()

        def handle(route):
            req = route.request
            if req.url.endswith("/static/stats-swap-files.js"):
                route.fulfill(body=JS.read_text(encoding="utf-8"), content_type="application/javascript")
            elif req.url.endswith("/stats/import/preview"):
                r = client.post("/stats/import/preview", content=req.post_data_buffer,
                                headers={"content-type": req.headers["content-type"]})
                route.fulfill(status=r.status_code, body=r.text, content_type="application/json")
            elif req.url.startswith(f"http://app.test/matches/{match_id}/codage"):
                route.fulfill(body=html, content_type="text/html")
            else:
                route.fulfill(body="")
        page.route("**/*", handle)
        page.goto(f"http://app.test/matches/{match_id}/codage")
        page.set_input_files("input[name=files]", [{"name": "x.csv", "mimeType": "text/csv",
                                                    "buffer": NI_TEMPS_NI_EQUIPE.encode()}])
        page.wait_for_selector("#timeColumnPreview:not([hidden])")
        assert page.evaluate("document.getElementById('fileTeamPreview').hidden") is True
        page.select_option("#timeColumn", "chrono")
        page.wait_for_selector("#fileTeamPreview:not([hidden])")
        assert page.evaluate("document.getElementById('timeColumnPreview').hidden") is True
        assert page.input_value("#fileTeam") == ""
        browser.close()
