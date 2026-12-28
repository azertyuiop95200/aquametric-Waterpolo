"""P2-798 : tableaux de totaux PAR ÉQUIPE d'une période (un fichier par période) importés AVEC les fichiers d'actions.

Avant : (1) période déclarée -> 400 « seulement pour des tableaux importés sans actions codées », alors que le refus
des tableaux aux scores différents conseillait justement de déclarer la période de chaque fichier ; (2) tableaux de
période au MÊME score (1 – 0 à chaque période) réunis sans un mot comme LE tableau du match (score 1 – 0 enregistré,
4 – 0 codé). Maintenant : périodes déclarées additionnées (P1–P4 exigées) et chaque tableau contrôlé contre les buts
codés de SA période ; tableaux non déclarés dont la somme est le score codé : non enregistrés, la question est posée."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def _actions(q):
    return ("periode,chrono,equipe,joueur,type,issue\n"
            f"{q},07:00,A,4,tir,but\n{q},06:30,B,7,tir,arret\n{q},05:00,B,5,exclusion,\n")


def _sheet(goals="1;0"):
    return f"Statistique;Rouen;Nice\nButs;{goals}\nTirs;1;1\nExclusions;0;1\n"


def _import(sheets, declare):
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2798-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    files = [(f"actions_q{q}.csv", _actions(q)) for q in range(1, 5)] + [
        (f"equipes_q{q}.csv", text) for q, text in sheets.items()]
    data = {"team_name": "Rouen", "category": "Women", "opponent": "Nice"}
    if declare:
        data["periodes_fichiers"] = [f"equipes_q{q}.csv={q}" for q in sheets]
    r = client.post("/stats/import/new", files=[("files", (n, t.encode(), "text/csv")) for n, t in files],
                    data=data, follow_redirects=False)
    assert r.status_code == 303, r.text
    return client, r.headers["location"]


def test_declared_period_sheets_summed_and_checked_per_period():
    client, url = _import({q: _sheet() for q in range(1, 5)}, declare=True)
    html = client.get(url).text
    assert "tableau de totaux par équipe enregistré tel quel (score 4 – 0)" in html
    sec = html[html.index('id="tableauEquipes"'):]
    assert "P1 1 – 0 · P2 1 – 0 · P3 1 – 0 · P4 1 – 0" in sec[:sec.index("</section>")]
    # chaque tableau a le score de sa période : aucun écart de score dit
    assert "feuille de totaux par équipe (pas ajoutée aux actions" not in html and "déclaré P" not in html
    match_id = int(url.split("/")[2])
    assert client.get(f"/matches/{match_id}/statistiques.csv").text.count("\n") == 13  # 12 actions, rien d'ajouté


def test_declared_period_sheet_checked_against_its_period_only():
    sheets = {q: _sheet() for q in range(1, 5)}
    sheets[2] = _sheet("2;0")
    client, url = _import(sheets, declare=True)
    html = client.get(url).text
    assert ("equipes_q2.csv : tableau de totaux par équipe déclaré P2 — buts du tableau Rouen 2 – 0 Nice, buts codés en P2 "
            "Rouen 1 – 0 Nice : écart pour Rouen") in html  # P3-1561 : noms des équipes, plus « A » / « B »
    assert "equipes_q1.csv : tableau de totaux par équipe déclaré" not in html


def test_missing_period_not_summed_but_actions_kept():
    client, url = _import({q: _sheet() for q in (1, 2, 3)}, declare=True)
    html = client.get(url).text
    assert "tableau de totaux par équipe non enregistré — tableaux d&#x27;équipes par période : P4 manquante" in html
    assert 'id="tableauEquipes"' not in html
    match_id = int(url.split("/")[2])
    assert client.get(f"/matches/{match_id}/statistiques.csv").text.count("\n") == 13


def test_same_score_period_sheets_not_taken_as_the_match_sheet():
    client, url = _import({q: _sheet() for q in range(1, 5)}, declare=False)
    html = client.get(url).text
    assert "tableau de totaux par équipe enregistré" not in html and 'id="tableauEquipes"' not in html
    assert ("4 tableaux au même score 1 – 0 dont la somme (4 – 0) est le score codé : tableaux par période ? "
            "Rien n&#x27;est additionné ni choisi") in html


def test_same_match_sheets_still_merged():
    """Deux tableaux du match complet (récapitulatif + tableur) au score codé : toujours réunis et enregistrés."""
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2798b-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    files = [("actions.csv", _actions(1)), ("recap.csv", _sheet()), ("tableur.csv", "Statistique;Rouen;Nice\nButs;1;0\n")]
    r = client.post("/stats/import/new", files=[("files", (n, t.encode(), "text/csv")) for n, t in files],
                    data={"team_name": "Rouen", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    assert "recap.csv + tableur.csv : tableau de totaux par équipe enregistré tel quel (score 1 – 0)" in client.get(
        r.headers["location"]).text


def test_p2_803_preview_asks_the_period_of_same_score_sheets_next_to_actions():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2803-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    files = [(f"actions_q{q}.csv", _actions(q)) for q in range(1, 5)] + [
        (f"equipes_q{q}.csv", _sheet()) for q in range(1, 5)]
    form = {"team_name": "Rouen", "opponent": "Nice"}
    res = client.post("/stats/import/preview", data=form,
                      files=[("files", (n, t.encode(), "text/csv")) for n, t in files]).json()
    assert res["periode_a_preciser"] == [f"equipes_q{q}.csv" for q in range(1, 5)]
    declared = client.post("/stats/import/preview",
                           data={**form, "periodes_fichiers": [f"equipes_q{q}.csv={q}" for q in range(1, 5)]},
                           files=[("files", (n, t.encode(), "text/csv")) for n, t in files]).json()
    assert declared["periode_a_preciser"] == []
    # deux tableaux du match complet au score codé : aucune question
    full = [("actions.csv", _actions(1)), ("recap.csv", _sheet()), ("tableur.csv", _sheet())]
    res = client.post("/stats/import/preview", data=form,
                      files=[("files", (n, t.encode(), "text/csv")) for n, t in full]).json()
    assert res["periode_a_preciser"] == []
