"""P1-1418 : feuille de totaux — contrôles croisés d'équipe (passes décisives > buts de l'équipe, exclusions provoquées >
exclusions commises adverses, penalties obtenus > concédés adverses, sprints > périodes) signalés « à vérifier », jamais
corrigés. Avant : « aucune incohérence » sur ces feuilles."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics.app_bridge import team_aliases
from analytics.box_score import parse_files, team_cross_checks

NAMES = {"A": "Lille", "B": "Nice"}


def _rows(text):
    rows, errors = parse_files([("f.csv", text)], aliases=team_aliases("Lille", "Nice"))
    assert not errors, errors
    return rows


SHEET = ("Équipe,Bonnet,Buts,Tirs,Passes décisives,Exclusions,Exclusions provoquées,Penalties obtenus,Penalties concédés,Sprints\n"
         "Lille,3,2,5,4,1,4,2,0,3\nLille,5,1,4,3,0,2,0,0,2\n"
         "Nice,4,2,6,1,2,0,0,1,0\nNice,7,1,3,0,3,1,0,0,0\n")


def test_impossible_team_totals_flagged():
    msgs = team_cross_checks(_rows(SHEET), NAMES)
    assert any(m.startswith("Lille : 7 passes décisives pour 3 buts de l'équipe") and "à vérifier" in m for m in msgs), msgs
    assert any(m.startswith("Lille : 6 exclusions provoquées pour 5 exclusions commises par Nice") for m in msgs), msgs
    assert any(m.startswith("Lille : 2 penalties obtenus pour 1 penalty concédé par Nice") for m in msgs), msgs
    assert any(m.startswith("5 sprints gagnés au total") and "prolongations" in m for m in msgs), msgs
    assert not any(m.startswith("Nice") for m in msgs)  # 1 passe pour 3 buts, 1 exclusion provoquée pour 1 commise : possible
    assert len(msgs) == 4


def test_consistent_or_incomplete_sheets_not_flagged():
    ok = ("Équipe,Bonnet,Buts,Passes décisives,Exclusions,Exclusions provoquées,Sprints\n"
          "Lille,3,2,2,1,1,2\nLille,5,1,1,0,0,1\nNice,4,2,1,2,0,1\nNice,7,1,0,0,1,0\n")
    assert team_cross_checks(_rows(ok), NAMES) == []
    # buts incomplets côté Lille (une ligne sans buts) : passes non comparées ; exclusions commises de Nice incomplètes : idem
    partial = ("Équipe,Bonnet,Buts,Passes décisives,Exclusions,Exclusions provoquées\n"
               "Lille,3,1,3,,4\nLille,5,,1,,0\nNice,4,2,0,1,0\nNice,7,1,0,,0\n")
    assert team_cross_checks(_rows(partial), NAMES) == []
    # buts complétés par un tableau d'équipes (buts sans joueuse) : 4 passes pour 4 buts, rien
    assert not any("passes" in m for m in team_cross_checks(_rows(SHEET), NAMES, goals={"A": 7, "B": 3}))
    # prolongations codées : 6 périodes, 5 sprints possibles
    assert not any("sprints" in m for m in team_cross_checks(_rows(SHEET), NAMES, periods=6))


def test_warning_shown_in_report():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "C", "email": f"p1418-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", SHEET.encode(), "text/csv"))],
                    data={"team_name": "Lille", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/")[2])
    page = client.get(f"/matches/{mid}/statistiques").text
    assert "7 passes décisives pour 3 buts de l&#x27;équipe" in page or "7 passes décisives pour 3 buts de l'équipe" in page
    assert "5 sprints gagnés au total sur la feuille" in page
