"""P2-266 : la fiche équipe ne listait aucun match analysé ni bilan. Section « Matchs de … » (score codé, lien
statistiques) + bilan V / N / D et buts pour / contre calculé seulement sur les matchs aux deux scores connus."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

H = "periode,chrono,equipe,joueur,type,issue\n"
# P2-267 : les 4 périodes ont au moins une action (sinon score partiel, hors bilan)
FILL = "3,5:00,A,6,tir,arret\n4,5:00,B,7,tir,arret\n"
WIN = H + "1,7:00,A,3,tir,but\n1,6:00,A,4,tir,but\n2,5:00,B,5,tir,but\n" + FILL
DRAW = H + "1,7:00,A,3,tir,but\n2,6:00,B,4,tir,but\n" + FILL
ONE_SIDE = H + "1,7:00,A,3,tir,but\n2,6:00,A,3,tir,arret\n3,6:00,A,3,tir,arret\n4,6:00,A,3,tir,arret\n"
PARTIAL = H + "1,7:00,A,3,tir,but\n1,6:00,B,4,tir,arret\n"


def _text(h):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h))


def test_team_page_lists_matches_and_record():
    from fastapi.testclient import TestClient
    from main import app
    from db import SessionLocal
    from models import Match
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2266-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Lyon {uuid.uuid4().hex[:6]}"
    ids = []
    for opp, content in (("Nice", WIN), ("Sète", DRAW), ("Lille", ONE_SIDE), ("Brest", PARTIAL)):
        r = client.post("/stats/import/new", files=[("files", ("m.csv", content.encode(), "text/csv"))],
                        data={"team_name": team, "category": "Women", "opponent": opp}, follow_redirects=False)
        assert r.status_code == 303, r.text
        ids.append(int(r.headers["location"].split("/")[2]))
    with SessionLocal() as db:
        team_id = db.get(Match, ids[0]).team_id
    html = client.get(f"/teams/{team_id}").text
    sec = html[html.index('id="teamMatches"'):].split("</section>")[0]
    t = _text(sec)
    for mid in ids:
        assert f"/matches/{mid}/statistiques" in sec
    assert "2 – 1" in t and "1 – 1" in t
    rec = _text(re.search(r"<p data-team-record>.*?</p>", sec).group(0))
    # P1-318 : ONE_SIDE (aucune action de Lille codée) n'est plus compté comme une victoire 1 – 0 : hors bilan, signalé
    assert "2 matchs · 1 victoire, 1 nul, 0 défaite · buts 3 – 2" in rec, rec
    assert "1 match codé pour une seule équipe (aucune action adverse codée : score adverse non mesuré) hors bilan" in t
    assert "1 match au codage partiel (période sans aucune action codée) hors bilan" in t
    assert "partiel : périodes 2, 3, 4 non codées" in t


def test_team_record_skips_unknown_scores_and_unrecognised_side():
    from types import SimpleNamespace
    from main import _team_record
    team = SimpleNamespace(name="Lyon")
    ms = [SimpleNamespace(id=i) for i in range(1, 6)]
    scores = {1: {"a": "5", "b": "7", "name_a": "Lyon", "name_b": "Nice"},
              2: {"a": "?", "b": "3", "name_a": "Lyon", "name_b": "Sète"},
              3: {"a": "4", "b": "2", "name_a": "Équipe A", "name_b": "Équipe B"},
              4: {"a": "6", "b": "6", "name_a": "Lille", "name_b": "Lyon"}}
    scores[5] = {"a": "3", "b": "0", "name_a": "Lyon", "name_b": "Brest", "missing_periods": [3, 4]}
    rec = _team_record(team, ms, scores)
    assert rec == {"played": 2, "won": 0, "drawn": 1, "lost": 1, "gf": 11, "ga": 13, "skipped": 2, "partial": 1,
                   "one_team": 0, "doubt": 0}  # P2-2431 : compteur des scores « à vérifier » (feuille incohérente)
