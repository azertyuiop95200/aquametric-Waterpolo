"""P2-1320 : sigle de club déclaré à l'import (« LUC = notre équipe », P2-1319) gardé pour les imports suivants du même match
(« ajouter » un quart) : plus à redire, montré par la pré-lecture (``sigles_gardes``) pour pouvoir le changer, effacé par un choix
« non précisé » (« LUC= ») d'un import réussi ; un import refusé n'écrit rien."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics.app_bridge import cleared_acronyms

Q1 = 'periode;chrono;LUC;GWP;action;resultat\n1;7:30;7;;tir;but\n1;6:00;;4;tir;but\n'
Q2 = 'periode;chrono;LUC;GWP;action;resultat\n2;5:00;9;;tir;but\n2;4:00;;5;tir;but\n'
Q3_GWP = 'periode;chrono;equipe;bonnet;action\n3;5:00;GWP;6;but\n'
Q4_LUC = 'periode;chrono;equipe;bonnet;action\n4;5:00;LUC;3;but\n'
JSON = {"accept": "application/json"}


def test_cleared_acronyms():
    assert cleared_acronyms(['LUC=', 'G.W.P.=', 'GWP=A', '', 'luc=', 'TROPLONG=']) == {'luc', 'gwp'}
    assert cleared_acronyms(None) == set()


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21320-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _files(name, text):
    return [("files", (name, text.encode(), "text/csv"))]


def test_declared_acronym_kept_for_next_import_of_same_match():
    client = _client()
    team = f"Lille {uuid.uuid4().hex[:6]}"
    r = client.post("/stats/import/new", files=_files("q1.csv", Q1), data={
        "team_name": team, "category": "Women", "opponent": "Granville", "sigles_fichiers": ["LUC=A", "GWP=B"]},
        follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/")[2])

    # pré-lecture du quart suivant : rien à redemander, choix gardés montrés
    pre = client.post("/stats/import/preview", files=_files("q2.csv", Q2), data={"match_id": str(mid)}).json()
    assert pre.get("sigle_a_preciser", []) == [] and pre["sigles_gardes"] == {"GWP": "B", "LUC": "A"}, pre
    # « non précisé » choisi dans la pré-lecture : le sigle est de nouveau demandé
    pre = client.post("/stats/import/preview", files=_files("q2.csv", Q2),
                      data={"match_id": str(mid), "sigles_fichiers": ["LUC="]}).json()
    assert "LUC" in pre["sigle_a_preciser"] and pre["sigles_gardes"] == {"GWP": "B"}, pre

    # « ajouter » Q2 sans redéclarer : lu avec les choix gardés
    r = client.post(f"/matches/{mid}/codage/import", files=_files("q2.csv", Q2), data={"mode": "ajouter"}, headers=JSON)
    assert r.status_code == 200, r.text
    assert r.json()["evenements"] == 4 and not r.json()["erreurs"], r.json()

    # import refusé (« remplacer » avec les sigles remis à « non précisé » : aucune ligne lisible) : rien n'est effacé
    r = client.post(f"/matches/{mid}/codage/import", files=_files("q3.csv", 'periode;chrono;equipe;bonnet;action\n3;5:00;LUC;6;but\n'),
                    data={"mode": "remplacer", "sigles_fichiers": ["LUC="]}, headers=JSON)
    assert r.status_code == 400, r.text
    pre = client.post("/stats/import/preview", files=_files("q2.csv", Q2), data={"match_id": str(mid)}).json()
    assert pre["sigles_gardes"] == {"GWP": "B", "LUC": "A"}, pre

    # import réussi avec « LUC= » : LUC effacé, GWP gardé
    r = client.post(f"/matches/{mid}/codage/import", files=_files("q3.csv", Q3_GWP),
                    data={"mode": "ajouter", "sigles_fichiers": ["LUC="]}, headers=JSON)
    assert r.status_code == 200 and r.json()["evenements"] == 5, r.text
    pre = client.post("/stats/import/preview", files=_files("q4.csv", Q4_LUC), data={"match_id": str(mid)}).json()
    assert pre["sigles_gardes"] == {"GWP": "B"} and pre["sigle_a_preciser"] == ["LUC"], pre
    r = client.post(f"/matches/{mid}/codage/import", files=_files("q4.csv", Q4_LUC), data={"mode": "ajouter"}, headers=JSON)
    assert r.status_code == 200 and r.json()["evenements"] == 5 and "« LUC »" in r.json()["erreurs"][0], r.text

    # nouvelle déclaration contraire : remplace la précédente
    r = client.post(f"/matches/{mid}/codage/import", files=_files("q4.csv", Q4_LUC),
                    data={"mode": "ajouter", "sigles_fichiers": ["LUC=A"]}, headers=JSON)
    assert r.status_code == 200 and r.json()["evenements"] == 6, r.text


def test_kept_acronyms_belong_to_their_match_only():
    client = _client()
    team = f"Lille {uuid.uuid4().hex[:6]}"
    r = client.post("/stats/import/new", files=_files("q1.csv", Q1), data={
        "team_name": team, "category": "Women", "opponent": "Granville", "sigles_fichiers": ["LUC=A", "GWP=B"]},
        follow_redirects=False)
    assert r.status_code == 303, r.text
    r = client.post("/stats/import/new", files=_files("q1.csv", Q1), data={
        "team_name": team, "category": "Women", "opponent": "Granville"}, follow_redirects=False)
    assert r.status_code == 400  # autre match (même équipes) : rien n'est repris, jamais deviné
    other = _client()
    pre = other.post("/stats/import/preview", files=_files("q2.csv", Q2),
                     data={"team_name": team, "opponent": "Granville"}).json()
    assert "sigles_gardes" not in pre and pre["sigle_a_preciser"] == ["LUC", "GWP"], pre


def test_form_script_shows_kept_choice():
    with open(os.path.join(os.path.dirname(__file__), "..", "static", "stats-swap-files.js"), encoding="utf-8") as fh:
        js = fh.read()
    assert "sigles_gardes" in js and "data-kept" in js and "code + '='" in js
