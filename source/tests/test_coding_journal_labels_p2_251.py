"""P2-251 : journal de la page de codage — codes internes affichés bruts (« hors_cadre », « jeu_place »,
« superiorite », « exclusion_obtenue ») et nom importé absent. Le journal affiche maintenant les libellés des
boutons (le code reste en infobulle, dans les données et dans l'export CSV) et le nom à côté du bonnet ; tout texte
importé est échappé."""
import os
import uuid

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CSV = """periode;chrono;equipe;joueur;nom;type;issue;situation
1;7:30;A;4;Alice Martin;tir;but;jeu placé
1;6:10;B;9;<b>Zoe</b>;tir;hors cadre;supériorité
2;5:00;A;;;possession;exclusion obtenue;jeu placé
"""


def test_coding_journal_shows_french_labels_and_names():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright absent")
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2251-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("match.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "Rivales"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/")[2])

    def handle(route):
        url = route.request.url
        if not url.startswith("http://aqua.test"):
            return route.fulfill(body="")
        resp = client.get(url.replace("http://aqua.test", ""))
        route.fulfill(status=resp.status_code, body=resp.content,
                      headers={"content-type": resp.headers.get("content-type", "text/html")})

    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:  # navigateur non installé sur la machine de test
            pytest.skip(f"chromium indisponible : {exc}")
        page = browser.new_page()
        page.route("**/*", handle)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(f"http://aqua.test/matches/{match_id}/codage")
        page.wait_for_timeout(300)
        journal = page.inner_text("#tb")
        bold = page.locator("#tb b").count()
        browser.close()
    assert not errors, errors
    for raw in ("hors_cadre", "jeu_place", "superiorite", "exclusion_obtenue"):
        assert raw not in journal, (raw, journal)
    for label in ("hors cadre", "Jeu placé", "Supériorité 6c5", "exclusion obtenue", "Tir", "Possession",
                  "Alice Martin"):
        assert label in journal, (label, journal)
    assert "<b>Zoe</b>" in journal and bold == 0  # nom importé affiché comme texte, jamais interprété


def test_import_help_is_folded_p3_72():
    """P3-72 : la longue aide des formats d'import (≈ 25 lignes à l'écran) est repliée sous une phrase courte."""
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p372-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("match.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "Rivales"},
                    follow_redirects=False)
    page = client.get(r.headers["location"].replace("/statistiques?import=1", "/codage")).text
    short, folded, form = (page.index('id="importShort"'), page.index('<details id="importFormats">'),
                           page.index('/codage/import" enctype'))
    assert short < folded < page.index("En-têtes anglais acceptés") < page.index("</details>", folded) < form
