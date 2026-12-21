"""P1-584 : identifiant hors de la plage d'un entier SQL (« 999999999999999999999 ») dans l'URL, un formulaire ou une
requête : avant, ``db.get`` levait OverflowError (« Python int too large to convert to SQLite INTEGER ») -> erreur 500 sur
une quarantaine de routes (rapport, résultat, progression, export, équipes, joueuses…) et sur la création d'un match avec
``team_id``. Maintenant : 404 (ressource introuvable) ou 400 (équipe / club non disponible), jamais 500."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import pytest

from security import MAX_SQL_ID, oversized_numeric_segment, sql_id_in_range

BIG = "999999999999999999999"


def test_oversized_segment_detection():
    assert oversized_numeric_segment(f"/matches/{BIG}/analysis/result")
    assert oversized_numeric_segment(f"/teams/-{BIG}")
    assert oversized_numeric_segment(f"/players/+{BIG}/modifier")
    assert not oversized_numeric_segment(f"/matches/{MAX_SQL_ID}/analysis/result")  # encore un identifiant possible
    assert not oversized_numeric_segment("/matches/12/analysis/result")
    assert not oversized_numeric_segment("/matches/" + "0" * 40 + "7")  # zéros de tête : valeur 7
    assert not oversized_numeric_segment(f"/static/{BIG}.png")  # noms de fichiers statiques libres
    assert not oversized_numeric_segment("/matches/１２３４５６７８９０１２３４５６７８９０１")  # chiffres non ASCII : pas un entier


def test_sql_id_in_range():
    assert sql_id_in_range(1) and sql_id_in_range(MAX_SQL_ID) and sql_id_in_range(-5)
    assert not sql_id_in_range(MAX_SQL_ID + 1)
    assert not sql_id_in_range(int(BIG))
    assert not sql_id_in_range(None)
    assert not sql_id_in_range("abc")


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient
    from main import app
    with TestClient(app, raise_server_exceptions=False) as c:
        c.post("/register", data={"name": "Coach", "email": f"p1584-{uuid.uuid4().hex[:10]}@example.com",
                                  "password": "password123"})
        yield c


@pytest.mark.parametrize("path", [
    f"/matches/{BIG}", f"/matches/{BIG}/analysis/result", f"/matches/{BIG}/analysis/progress",
    f"/matches/{BIG}/analysis/report.html", f"/matches/{BIG}/analysis/export.zip", f"/matches/{BIG}/report",
    f"/teams/{BIG}", f"/players/{BIG}", f"/matches/{BIG}/codage", f"/matches/{BIG}/statistiques",
])
def test_oversized_path_id_is_not_found(client, path):
    r = client.get(path, follow_redirects=False)
    assert r.status_code == 404, (path, r.status_code)
    assert r.headers.get("X-Content-Type-Options") == "nosniff"  # en-têtes de sécurité conservés


def test_oversized_path_id_post_is_not_found(client):
    r = client.post(f"/matches/{BIG}/analysis/start", follow_redirects=False)
    assert r.status_code == 404


def test_oversized_team_id_on_match_creation(client):
    ok = b"equipe;nom;buts\nA;Dupont;2\n"
    r = client.post("/stats/import/new", data={"team_id": BIG, "team_name": "Metz", "opponent": "Nice"},
                    files=[("files", ("a.csv", ok, "text/csv"))], follow_redirects=False)
    assert r.status_code == 400, r.text
    r = client.post("/matches", data={"team_id": BIG, "team_name": "Metz", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 400, r.text
    assert "équipe" in r.text.lower()


def test_oversized_club_id_on_team_creation(client):
    r = client.post("/teams", data={"name": "Metz", "club_id": BIG}, follow_redirects=False)
    assert r.status_code == 400, r.text


def test_oversized_query_match_id(client):
    r = client.get("/analysis/video-session-elite", params={"match_id": BIG}, follow_redirects=False)
    assert r.status_code == 404, r.text
