"""P2-1421 : buts (tirs) en supériorité + sur penalty + en contre-attaque > buts (tirs) au total — feuille par joueuse et
tableau par équipe : signalé « à vérifier », jamais corrigé ni refusé. Avant : « 1 + 1 + 1 pour 2 buts » accepté sans un mot."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics import team_sheet
from analytics.app_bridge import team_aliases
from analytics.box_score import parse_files, situation_sum_checks

NAMES = {"A": "Lille", "B": "Nice"}
SHEET = ("Équipe,Bonnet,Buts,Tirs,Buts sup.,Tirs sup.,Buts pen.,Tirs pen.,Buts c-a.,Tirs c-a.\n"
         "Lille,3,2,6,1,2,1,1,1,1\nNice,4,1,5,0,1,0,0,1,2\n")


def _rows(text):
    rows, errors = parse_files([("f.csv", text)], aliases=team_aliases("Lille", "Nice"))
    assert not errors, errors
    return rows


def test_player_situations_over_total_flagged():
    msgs = situation_sum_checks(_rows(SHEET), NAMES)
    assert len(msgs) == 1, msgs
    assert msgs[0].startswith("Lille #3 : buts 1 en supériorité + 1 en penalty + 1 en contre-attaque = 3, plus que ses 2 buts"), msgs
    assert "à vérifier" in msgs[0]


def test_team_sheet_situations_over_total_flagged():
    al = team_aliases("Caen", "Sète")
    bad = team_sheet.read_team_sheet("indicateur;Caen;Sète\nButs;5;4\nTirs;12;10\nButs en supériorité;3;1\n"
                                     "Buts sur penalty;2;0\nButs en contre-attaque;1;1\n", al)
    assert any(m.startswith("équipe A : buts en supériorité / sur penalty / en contre-attaque = 6, plus que les 5 buts")
               for m in bad["verifier"]), bad["verifier"]
    assert not any(m.startswith("équipe B") for m in bad["verifier"]), bad["verifier"]


def test_warning_shown_in_report():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "C", "email": f"p1421-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", SHEET.encode(), "text/csv"))],
                    data={"team_name": "Lille", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/")[2])
    page = client.get(f"/matches/{mid}/statistiques").text
    assert "= 3, plus que ses 2 buts" in page
