"""P2-1221 : classeur Excel à DEUX onglets sans colonne équipe (« Feuil1 » = notre équipe, « Feuil2 » = l'adversaire) : la
pré-lecture ne nommait que le classeur (« classeur.xlsx ») et la liste des fichiers n'offrait aucun choix par onglet ; un
seul choix commun mettait les deux onglets à la même équipe. Question posée onglet par onglet (« classeur.xlsx › Feuil1 »),
jamais devinée ; l'import lisait déjà ces déclarations (`team_for`)."""
import io
import os
import re
import uuid
from pathlib import Path

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

JS = Path(__file__).resolve().parents[1] / "static" / "stats-swap-files.js"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _workbook(second_with_team=False):
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Feuil1"
    for row in (["Numero", "Nom", "Buts", "Tirs"], [3, "Ana", 4, 8], [5, "Bea", 2, 5]):
        ws.append(row)
    ws2 = wb.create_sheet("Feuil2")
    rows = ((["Equipe", "Numero", "Nom", "Buts", "Tirs"], ["B", 7, "Cy", 3, 9], ["B", 9, "Di", 1, 4]) if second_with_team
            else (["Numero", "Nom", "Buts", "Tirs"], [7, "Cy", 3, 9], [9, "Di", 1, 4]))
    for row in rows:
        ws2.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21221-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def test_questions_name_each_sheet():
    from analytics.app_bridge import import_questions, team_aliases
    found = import_questions([("classeur.xlsx", _workbook())], team_aliases("Caen", "Sète"), True)
    assert found["equipe"] == ["classeur.xlsx › Feuil1", "classeur.xlsx › Feuil2"], found
    # Un seul onglet sans colonne équipe : le classeur entier (choix commun), comme avant.
    found = import_questions([("classeur.xlsx", _workbook(second_with_team=True))], team_aliases("Caen", "Sète"), True)
    assert found["equipe"] == ["classeur.xlsx"], found


def test_preview_then_import_per_sheet():
    client = _client()
    team = f"Caen {uuid.uuid4().hex[:6]}"
    files = [("files", ("classeur.xlsx", _workbook(), XLSX))]
    pre = client.post("/stats/import/preview", files=files, data={"team_name": team, "opponent": "Sète"}).json()
    assert pre["equipe_a_preciser"] == ["classeur.xlsx › Feuil1", "classeur.xlsx › Feuil2"], pre
    said = ["classeur.xlsx › Feuil1=A", "classeur.xlsx › Feuil2=B"]
    pre = client.post("/stats/import/preview", files=files, data={
        "team_name": team, "opponent": "Sète", "equipes_fichiers": said[:1]}).json()
    assert pre["equipe_a_preciser"] == ["classeur.xlsx › Feuil2"], pre
    pre = client.post("/stats/import/preview", files=files, data={
        "team_name": team, "opponent": "Sète", "equipes_fichiers": ["classeur.xlsx=A"]}).json()
    assert pre["equipe_a_preciser"] == [], pre  # classeur entier déclaré : plus de question
    r = client.post("/stats/import/new", files=files, data={
        "team_name": team, "category": "Women", "opponent": "Sète", "equipes_fichiers": said}, follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/")[2])
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", client.get(f"/matches/{mid}/analysis/result").text))
    assert "6 – 4" in text, text[:2000]


def test_sheet_choices_shown_in_browser():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright absent")
    client = _client()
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
        sent = []

        def handle(route):
            req = route.request
            if req.url.endswith("/static/stats-swap-files.js"):
                route.fulfill(body=JS.read_text(encoding="utf-8"), content_type="application/javascript")
            elif req.url.endswith("/stats/import/preview"):
                sent.append(req.post_data_buffer)
                r = client.post("/stats/import/preview", content=req.post_data_buffer,
                                headers={"content-type": req.headers["content-type"]})
                route.fulfill(status=r.status_code, body=r.text, content_type="application/json")
            elif req.url.startswith(f"http://app.test/matches/{match_id}/codage"):
                route.fulfill(body=html, content_type="text/html")
            else:
                route.fulfill(body="")
        page.route("**/*", handle)
        page.goto(f"http://app.test/matches/{match_id}/codage")
        page.set_input_files("input[name=files]", [{"name": "classeur.xlsx", "mimeType": XLSX, "buffer": _workbook()}])
        sel1 = 'label.team-file[data-file="classeur.xlsx › Feuil1"]:not([hidden])'
        sel2 = 'label.team-file[data-file="classeur.xlsx › Feuil2"]:not([hidden])'
        page.wait_for_selector(sel1)
        page.wait_for_selector(sel2)
        assert page.input_value(sel1 + " select") == ""  # jamais choisie à la place de l'utilisateur
        page.select_option(sel1 + " select", "classeur.xlsx › Feuil1=A")
        for _ in range(50):
            if len(sent) >= 2:
                break
            page.wait_for_timeout(100)
        assert "classeur.xlsx › Feuil1=A".encode() in sent[-1]
        assert page.locator('label.team-file[data-file="classeur.xlsx › Feuil1"]').count() == 1  # pas de doublon
        page.wait_for_timeout(300)
        assert page.locator(sel2).count() == 1  # l'autre onglet, encore à préciser, reste montré
        browser.close()


def test_action_journal_workbook_per_sheet():
    import openpyxl
    from analytics.app_bridge import import_questions, team_aliases
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Feuil1"
    for row in (["periode", "chrono", "joueur", "type", "issue"], [1, "7:00", 3, "tir", "but"]):
        ws.append(row)
    ws2 = wb.create_sheet("Feuil2")
    for row in (["periode", "chrono", "joueur", "type", "issue"], [1, "6:00", 7, "tir", "but"]):
        ws2.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    found = import_questions([("journal.xlsx", buf.getvalue())], team_aliases("Caen", "Sète"), True)
    assert found["equipe"] == ["journal.xlsx › Feuil1", "journal.xlsx › Feuil2"], found
