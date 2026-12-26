"""P2-1451 : page « Coder le match » (sonde Chromium du passage 541).

- toucher le bonnet déjà sélectionné le désélectionnait (bascule) : deux tirs de suite de #7, ou le tir de la receveuse
  sélectionnée après une passe, puis « 7 » touché → but enregistré SANS buteuse (« #? » dans la liste des buts) ;
- changer d'équipe gardait le bonnet de l'autre équipe : tir de B sans bonnet choisi enregistré « B #7 » ;
- un temps mort reprenait le bonnet sélectionné (« #9 Temps mort » dans le journal et l'export CSV).
"""
import os
import uuid

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def _coded_events(steps=None):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright absent")
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21451-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/matches", data={"team_name": f"Lille {uuid.uuid4().hex[:6]}", "opponent": "Nice",
                                      "category": "femmes"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/")[2])

    def handle(route):
        url = route.request.url
        if not url.startswith("http://aqua.test") or route.request.method != "GET":
            return route.fulfill(status=200, body="{}", headers={"content-type": "application/json"})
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
        page.on("dialog", lambda d: d.accept(""))
        page.goto(f"http://aqua.test/matches/{match_id}/codage")
        page.wait_for_timeout(300)

        def cap(n):
            page.locator("#caps button").nth(n - 1).click()

        msgs = []

        def ev(label):
            page.locator("#evs button", has_text=label).first.click()
            msgs.append(page.inner_text("#msg"))

        if steps:
            steps(page, cap, ev)
        else:
            page.fill("#clock", "7:00"); page.click("#tA"); cap(7); ev("Tir : arrêt")
            page.fill("#clock", "6:50"); cap(7); ev("Tir : but")          # 2e tir de #7
            page.fill("#clock", "6:30"); cap(4); ev("Passe réussie"); cap(9)  # passe 4 → 9 (9 sélectionnée)
            page.fill("#clock", "6:28"); cap(9); ev("Tir : but")          # tir de la receveuse
            page.fill("#clock", "6:00"); page.click("#tB"); ev("Tir : hors cadre")  # B, aucun bonnet choisi
            page.fill("#clock", "5:00"); cap(3); ev("Temps mort")
            page.fill("#clock", "4:00"); cap(3); page.click("#capNone"); ev("Tir : poteau")
        events = page.evaluate("() => st.ev.map(e => [e.chrono, e.equipe, e.joueur, e.type, e.issue, e.joueur2])")
        browser.close()
    assert not errors, errors
    return (events, msgs) if steps else events


def test_bonnet_touche_reste_selectionne_et_vide_au_changement_d_equipe():
    events = _coded_events()
    assert events == [
        ["7:00", "A", "7", "tir", "arret", ""],
        ["6:50", "A", "7", "tir", "but", ""],
        ["6:30", "A", "4", "passe", "reussie", "9"],
        ["6:28", "A", "9", "tir", "but", ""],
        ["6:00", "B", "", "tir", "hors_cadre", ""],
        ["5:00", "B", "", "temps_mort", "", ""],
        ["4:00", "B", "", "tir", "poteau", ""],
    ], events


def test_passe_en_attente_enregistree_sans_receveuse_avant_l_action_suivante_p2_1452():
    """P2-1452 : passe de #4 en attente de sa receveuse, puis tir de #4 : la passe restait en attente et le bonnet touché
    ensuite (#3 de l'équipe adverse, pour une faute) devenait sa receveuse, la passe rangée APRÈS le tir. Elle est
    enregistrée avant le tir, sans receveuse ; idem au changement d'équipe."""
    def steps(page, cap, ev):
        page.fill("#clock", "7:00"); cap(4); ev("Passe réussie")
        page.fill("#clock", "6:55"); ev("Tir : but")
        page.fill("#clock", "5:00"); page.click("#tB"); cap(3); ev("Faute ordinaire")
        page.fill("#clock", "4:00"); cap(5); ev("Passe réussie"); page.click("#tA")
        page.fill("#clock", "3:00"); cap(2); ev("Tir : arrêt")
    events, msgs = _coded_events(steps)
    assert events == [
        ["7:00", "A", "4", "passe", "reussie", ""],
        ["6:55", "A", "4", "tir", "but", ""],
        ["5:00", "B", "3", "faute", "", ""],
        ["4:00", "B", "5", "passe", "reussie", ""],
        ["3:00", "A", "2", "tir", "arret", ""],
    ], events
    assert "passe de #4 enregistrée sans receveuse" in msgs[1], msgs


def test_periode_suivante_chrono_a_zero_remis_a_la_duree_reglee_p3_1456():
    """P3-1456 : sans vidéo, période suivante choisie avec « Restant » à 0:00 : les actions étaient codées à « 0:00 »
    tant que le chrono n'était pas retapé. Il repart de la durée réglée (prolongation : la sienne) ; un chrono entamé
    (correction de période) n'est pas touché."""
    def steps(page, cap, ev):
        page.fill("#clock", "0:00"); page.select_option("#per", "2"); cap(5); ev("Tir : but")
        page.select_option("#perLen", "7"); page.fill("#clock", "0:00"); page.select_option("#per", "3"); ev("Tir : arrêt")
        page.select_option("#otLen", "3"); page.fill("#clock", "0:00"); page.select_option("#per", "5"); ev("Tir : poteau")
        page.fill("#clock", "2:10"); page.select_option("#per", "6"); ev("Tir : hors cadre")
    events, msgs = _coded_events(steps)
    assert [e[0] for e in events] == ["8:00", "7:00", "3:00", "2:10"], events
