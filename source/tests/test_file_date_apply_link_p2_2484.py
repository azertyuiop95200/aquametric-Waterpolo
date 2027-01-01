"""P2-2484 : date du match lue dans un fichier importé (P3-2471) : l'avis d'import disait « la renseigner sur le match »
sans chemin pour le faire. Lien vers « Modifier le match », date pré-remplie, à valider (jamais appliquée seule)."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from tests.test_result_page_rejected_rows_p2_796 import ACTIONS

GOOD = ACTIONS.replace(",rate", ",arret")


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2484-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def test_link_prefills_then_saves_only_on_submit():
    client = _client()
    r = client.post("/stats/import/new", files=[("files", ("a.csv", ("Date : 12/10/2024\n" + GOOD).encode(), "text/csv"))],
                    data={"team_name": "Rouen", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/")[2])
    html = client.get(r.headers["location"]).text
    assert 'id="fileDateApply"' in html
    href = re.search(r'id="fileDateApply"><a href="([^"]+)"', html).group(1).replace("&amp;", "&")
    assert href == f"/matches/{mid}/modifier?date=2024-10-12&retour=statistiques"
    edit = client.get(href).text
    assert 'value="2024-10-12"' in edit and "data-proposed-date" in edit and 'name="retour" value="statistiques"' in edit
    assert "exclusion 18 s" in client.get(f"/matches/{mid}/statistiques").text  # rien d'appliqué sans validation
    r = client.post(f"/matches/{mid}/modifier", data={"opponent": "Nice", "match_date": "2024-10-12",
                                                        "retour": "statistiques"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/matches/{mid}/statistiques"
    assert "exclusion 20 s" in client.get(f"/matches/{mid}/statistiques").text


def test_no_prefill_when_match_dated_and_no_link():
    client = _client()
    r = client.post("/stats/import/new", files=[("files", ("a.csv", GOOD.encode(), "text/csv"))],
                    data={"team_name": "Rouen", "category": "Women", "opponent": "Nice", "match_date": "2025-11-02"},
                    follow_redirects=False)
    mid = int(r.headers["location"].split("/")[2])
    assert 'id="fileDateApply"' not in client.get(r.headers["location"]).text
    edit = client.get(f"/matches/{mid}/modifier?date=2024-10-12").text
    assert 'value="2025-11-02"' in edit and "data-proposed-date" not in edit
    r = client.post(f"/matches/{mid}/modifier", data={"opponent": "Nice", "match_date": "2025-11-02"}, follow_redirects=False)
    assert r.headers["location"] == "/matches?modifie=1"
