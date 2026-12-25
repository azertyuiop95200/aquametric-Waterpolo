"""P1-1415 : feuille de totaux — plus de 3 fautes personnelles pour une joueuse (exclusions commises + penalties concédés,
ou colonne « fautes personnelles ») : impossible (la 3e exclut pour le reste du match), signalé « à vérifier », jamais
corrigé. Avant : « 4 » exclusions affichées sans un mot."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics.app_bridge import team_aliases
from analytics.box_score import foul_checks, parse_files

NAMES = {"A": "Lille", "B": "Nice"}


def _rows(text):
    rows, errors = parse_files([("f.csv", text)], aliases=team_aliases("Lille", "Nice"))
    assert not errors, errors
    return rows


def test_more_than_three_personal_fouls_flagged():
    rows = _rows("Équipe,Bonnet,Buts,Exclusions,Penalties concédés,Fautes personnelles\n"
                 "Lille,4,3,4,,\nLille,6,0,2,2,\nLille,7,1,,,5\nNice,5,2,3,,\nNice,8,0,2,1,\nNice,9,0,,,3\n")
    msgs = foul_checks(rows, NAMES)
    assert len(msgs) == 3, msgs
    assert any(m.startswith("Lille #4 : 4 exclusions commises sur la feuille") and "à vérifier" in m for m in msgs)
    assert any(m.startswith("Lille #6 : 4 exclusions commises + penalties concédés") for m in msgs)
    assert any(m.startswith("Lille #7 : 5 fautes personnelles") for m in msgs)
    assert not any(m.startswith("Nice") for m in msgs)  # 3 au plus : possible (3e faute)


def test_warning_shown_in_report():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "C", "email": f"p1415-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    csv = "Équipe,Bonnet,Buts,Tirs,Exclusions\nLille,4,3,5,4\nLille,7,1,2,1\nNice,5,2,6,1\n"
    r = client.post("/stats/import/new", files=[("files", ("m.csv", csv.encode(), "text/csv"))],
                    data={"team_name": "Lille", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/")[2])
    page = client.get(f"/matches/{mid}/statistiques").text
    assert "#4 : 4 exclusions commises sur la feuille, plus que les 3 fautes" in page
