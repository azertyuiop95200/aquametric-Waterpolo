"""P2-510 : le cumul de la fiche équipe ignorait les matchs dont la seule donnée est un tableau de totaux PAR ÉQUIPE
importé (P2-507), alors que leur score entrait au bilan. Ils comptent maintenant pour les indicateurs que le tableau
donne à l'équipe (tels qu'importés) ; un indicateur absent reste non mesuré (jamais 0)."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

# match codé sur 4 périodes : A 2 buts / 3 tirs (1 arrêt adverse)
CODED = ("periode,chrono,equipe,joueur,type,issue\n1,7:00,A,3,tir,but\n1,6:00,A,4,tir,arret\n2,5:00,A,5,tir,but\n"
         "3,4:00,B,7,tir,but\n4,3:00,B,7,tir,hors_cadre\n")


def _text(h):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h))


def _import(client, team, opp, name, content):
    r = client.post("/stats/import/new", files=[("files", (name, content.encode(), "text/csv"))],
                    data={"team_name": team, "category": "Women", "opponent": opp}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].split("/")[2])


def test_team_cumul_includes_team_sheet_only_match():
    from fastapi.testclient import TestClient
    from main import app
    from db import SessionLocal
    from models import Match
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2510-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Caen {uuid.uuid4().hex[:6]}"
    # tableau d'équipes seul, équipe suivie en 2e colonne : 6 buts / 14 tirs, 5 arrêts ; adversaire 10 cadrés
    sheet = f"Statistique;Sète;{team}\nButs;4;6\nTirs;12;14\nTirs cadrés;10;9\nArrêts;3;5\n"
    ids = [_import(client, team, "Nice", "m.csv", CODED), _import(client, team, "Sète", "bilan.csv", sheet)]
    with SessionLocal() as db:
        assert len({db.get(Match, i).team_id for i in ids}) == 1
        team_id = db.get(Match, ids[0]).team_id
    html = client.get(f"/teams/{team_id}").text
    sec = html[html.index('id="teamSeason"'):]
    sec = sec[:sec.index("</section>")]
    t = _text(sec)
    assert "Cumul sur 2 matchs" in t
    assert "Dont 1 match à tableau de totaux par équipe seul" in t

    def row(key):
        m = re.search(r'<tr data-season-key="%s">(.*?)</tr>' % key, sec)
        return _text(m.group(1)).strip() if m else None
    assert row("buts") == "Buts 8 4,0 2 / 2"  # 2 codés + 6 du tableau (côté de l'équipe, pas la 1re colonne)
    assert row("tirs") == "Tirs 17 8,5 2 / 2"
    assert row("pct_tir") == "Réussite au tir % 47 % – 2 / 2"  # 8 / 17
    assert row("cadres") == "Tirs cadrés 12 6,0 2 / 2"  # 3 codés + 9 du tableau
    # arrêts : 0 codé (1 but adverse cadré) + 5 ; % = 5 / (1 + 10) cadrés adverses
    assert row("pct_arrets") == "Arrêts % 45 % – 2 / 2"
    assert row("possessions") is None  # jamais donné : non mesuré, pas 0


def test_sheet_values_absent_stat_not_zero():
    from services.team_season_stats import _sheet_values
    sheet = {"A": {"buts": 3, "tirs": 0}, "B": {"buts": 5, "tirs_cadres": 9, "arrets": 2}}
    a = _sheet_values(sheet, "A")
    assert a["buts"] == (3, 5) and "pct_tir" not in a and "arrets" not in a and "pct_arrets" not in a
    b = _sheet_values(sheet, "B")
    assert b["arrets"] == (2, None) and "pct_arrets" not in b  # cadrés adverses absents
    assert "tirs" not in b


def test_team_match_list_names_team_sheet():
    from fastapi.testclient import TestClient
    from main import app
    from db import SessionLocal
    from models import Match
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2510b-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Lyon {uuid.uuid4().hex[:6]}"
    mid = _import(client, team, "Sète", "bilan.csv", f"Statistique;{team};Sète\nButs;7;4\nTirs;20;12\n")
    with SessionLocal() as db:
        team_id = db.get(Match, mid).team_id
    html = client.get(f"/teams/{team_id}").text
    sec = html[html.index('id="teamMatches"'):]
    sec = _text(sec[:sec.index("</section>")])
    assert "7 – 4" in sec and "tableau d’équipes" in sec


def test_match_lists_name_team_sheet_p2_512():
    """P2-512 : « Vos matchs » et le tableau de bord disaient « — » / rien pour un match à tableau d'équipes seul."""
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2512-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Nantes {uuid.uuid4().hex[:6]}"
    _import(client, team, "Sète", "bilan.csv", f"Statistique;{team};Sète\nButs;7;4\nTirs;20;12\n")
    listing = client.get("/matches").text
    assert "data-team-sheet" in listing and "tableau d’équipes" in listing
    assert "tableau d’équipes" in client.get("/dashboard").text
