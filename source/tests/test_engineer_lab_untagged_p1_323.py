"""P1-323 : page « Analyse approfondie » (/matches/{id}/intelligence) d'un match sans événement tagué (par ex. créé
depuis des fichiers de stats). Le tableau « Analyst engineer » affichait « Tirs 0, Cadrés 0, Pertes 0 » et une
« Comparaison brute » à 0 – 0, juste sous le bandeau qui annonce le score codé 2 – 1 : des zéros présentés comme
mesurés. Ces comptages sont maintenant « non mesurés » avec un renvoi au rapport statistique ; un match avec des
événements tagués garde ses chiffres."""
import json
import os
import uuid

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CSV = """periode,chrono,equipe,joueur,type,issue,situation
1,7:30,A,4,tir,but,jeu_place
1,6:55,B,7,tir,arret,jeu_place
2,5:00,B,7,tir,but,jeu_place
3,4:00,A,5,tir,but,contre_attaque
4,3:00,A,3,perte,,
"""


def _render(patch_api=None):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright absent")
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p1323-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("match.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "Rivales"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/")[2])

    def handle(route):
        req = route.request
        if not req.url.startswith("http://aqua.test"):
            return route.fulfill(body="")
        path = req.url.replace("http://aqua.test", "")
        resp = client.get(path)
        body = resp.content
        if patch_api and path.startswith("/api/matches/") and path.endswith("/performance"):
            body = json.dumps(patch_api(resp.json())).encode()
        route.fulfill(status=resp.status_code, body=body,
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
        page.goto(f"http://aqua.test/matches/{match_id}/intelligence")
        page.wait_for_selector("#engineer-performance-lab", timeout=10000)
        lab = page.inner_text("#engineer-performance-lab")
        links = page.eval_on_selector_all("#engineer-performance-lab a", "els => els.map(e => e.getAttribute('href'))")
        browser.close()
    assert not errors, errors
    return match_id, lab, links


def test_untagged_match_counts_are_not_shown_as_zero():
    match_id, lab, links = _render()
    head = lab.split("Pourquoi la possession est perdue")[0]
    assert "Tirs\n0" not in head and "Pertes\n0" not in head, head
    assert "pas « 0 »" in head and "5 action(s)" in head
    comparison = lab.split("Comparaison brute")[1]
    assert "Tirs\t0\t0" not in comparison and "pas « 0 »" in comparison, comparison
    assert f"/matches/{match_id}/statistiques" in links
    # P2-223 : plus de niveaux / clés internes bruts dans ce tableau.
    for raw in ("PRELIMINARY", "SPARSE", "max swim speed", "sprint 5m s", "ULTIMATE ANALYST", "evidence-linked"):
        assert raw not in lab, raw
    assert "Préliminaire" in lab and "Insuffisante" in lab and "Vitesse de nage max (m/s)" in lab


def test_tagged_events_keep_their_counts():
    def tagged(data):
        team = data["team_performance"]
        team["event_count"] = 4
        team["statboard"].update(shots=4, goals=2, turnovers=1)
        team["opponent_statboard"].update(shots=3, goals=1)
        return data
    _, lab, _ = _render(tagged)
    head = lab.split("Pourquoi la possession est perdue")[0]
    assert "Tirs\n4" in head and "Pertes\n1" in head and "pas « 0 »" not in head, head
    assert "Tirs\t4\t3" in lab.split("Comparaison brute")[1]
