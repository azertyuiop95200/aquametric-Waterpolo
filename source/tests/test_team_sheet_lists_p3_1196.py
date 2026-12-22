"""P3-1196 : un match importé avec son seul tableau de totaux PAR ÉQUIPE (P2-507) était signalé dans « Vos matchs » et
le tableau de bord (« tableau d’équipes »), mais l'historique des analyses et « Mon équipe » n'en disaient rien
(« — », pas de bouton Statistiques)."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def _text(h):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h))


def test_history_and_my_team_name_team_sheet_only_match():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p31196-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Caen {uuid.uuid4().hex[:6]}"
    sheet = f"Statistique;Sète;{team}\nButs;4;6\nTirs;12;14\n"
    r = client.post("/stats/import/new", files=[("files", ("bilan.csv", sheet.encode(), "text/csv"))],
                    data={"team_name": team, "category": "Women", "opponent": "Sète"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/")[2])

    html = client.get("/analysis-history").text
    card = html[html.index(f'data-match-id="{mid}"'):]
    card = card[:card.index("</article>")]
    assert "data-team-sheet" in card and "tableau d’équipes" in _text(card)
    assert f'href="/matches/{mid}/statistiques">Statistiques</a>' in card

    html = client.get("/my-team").text
    sec = html[html.index('id="analysedMatches"'):]
    sec = sec[:sec.index("</section>")]
    row = [tr for tr in sec.split("<tr>") if f"/matches/{mid}/analysis/result" in tr]
    assert row, sec
    assert f'<a href="/matches/{mid}/statistiques" data-team-sheet>tableau d’équipes</a>' in row[0]
