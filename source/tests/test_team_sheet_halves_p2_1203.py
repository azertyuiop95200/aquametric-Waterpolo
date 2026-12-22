"""P2-1203 : tableau d'équipes écrit par MI-TEMPS (« Caen MT1 ; Caen MT2 ; … ») — le score de chaque mi-temps était perdu
(seul le total gardé) : « Dynamique par période » disait « Aucune action codée ». Il est gardé et affiché comme tel ;
jamais transformé en score par quart."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

SHEET = ("Statistique;{t} MT1;{t} MT2;Sète MT1;Sète MT2\nButs;5;6;4;5\nTirs;14;16;12;13\n")


def test_halves_kept_and_round_trip():
    from analytics import team_sheet
    from analytics.app_bridge import team_aliases
    sheet = team_sheet.read_team_sheet(SHEET.format(t="Caen"), team_aliases("Caen", "Sète"))
    assert sheet["A"]["buts"] == 11 and sheet["B"]["buts"] == 9
    assert not sheet.get("periodes")  # score par quart inconnu : jamais inventé
    assert sheet["mi_temps"] == {1: {"A": 5, "B": 4}, 2: {"A": 6, "B": 5}}
    again = team_sheet.from_json(team_sheet.to_json(sheet))
    assert again["mi_temps"] == sheet["mi_temps"]
    assert team_sheet.periods_text(again, {"A": "Caen", "B": "Sète"}) == \
        "Score par mi-temps (Caen – Sète) : 1re mi-temps 5 – 4 · 2e mi-temps 6 – 5"


def test_quarter_sheet_unchanged():
    from analytics import team_sheet
    assert "mi_temps" not in team_sheet.from_json(team_sheet.to_json({"A": {"buts": 1}, "B": {"buts": 0}, "periodes": {1: {"A": 1, "B": 0}}}))


def test_stats_page_shows_halves():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21203-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Caen {uuid.uuid4().hex[:6]}"
    r = client.post("/stats/import/new", files=[("files", ("mt.csv", SHEET.format(t=team).encode(), "text/csv"))],
                    data={"team_name": team, "category": "Women", "opponent": "Sète"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/")[2])
    html = client.get(f"/matches/{mid}/statistiques").text
    sec = html[html.index('<section id="periodes">'):]
    t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", sec[:sec.index("</section>")])).replace("&#x27;", "'")
    assert f"Score par mi-temps ({team} – Sète) : 1re mi-temps 5 – 4 · 2e mi-temps 6 – 5 (tableau d'équipes importé" in t
