"""P1-2392 (sonde du passage 679) : match dont la seule feuille par joueuse ne couvre qu'une partie du match (« Q1.csv » +
« Q2.csv » ajoutées, P3 et P4 manquantes : totaux de « Q1.csv » gardés, P1-1090) : le cumul de l'équipe, la fiche de la
joueuse et le cumul par joueuse de l'effectif les comptaient comme les totaux d'un match entier. Ils sont maintenant
hors total, et c'est dit."""
import re
import uuid

CODED = ("periode,chrono,equipe,joueur,type,issue\n1,7:00,A,4,tir,but\n1,6:00,A,4,tir,arret\n2,5:00,A,5,tir,but\n"
         "3,4:00,B,7,tir,but\n4,3:00,B,7,tir,hors_cadre\n")


def _text(h):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h))


def test_feuille_partielle_hors_cumuls():
    from fastapi.testclient import TestClient
    from main import app
    from db import SessionLocal
    from models import Match
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2392-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Caen {uuid.uuid4().hex[:6]}"
    r = client.post("/stats/import/new", files=[("files", ("m.csv", CODED.encode(), "text/csv"))],
                    data={"team_name": team, "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    coded = int(r.headers["location"].split("/")[2])
    r = client.post("/stats/import/new", data={"team_name": team, "category": "Women", "opponent": "Sète"},
                    files=[("files", ("equipes.csv", f"Statistique;{team};Sète\nButs;3;1\n".encode(), "text/csv"))],
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    part = int(r.headers["location"].split("/")[2])
    q1 = f"Equipe;Bonnet;Nom;Buts;Tirs\n{team};4;Alice;1;1\n{team};5;Léa;0;1\nSète;9;Rivale;0;1\n"
    q2 = f"Equipe;Bonnet;Nom;Buts;Tirs\n{team};4;Alice;0;1\n{team};5;Léa;1;2\nSète;9;Rivale;1;1\n"
    r = client.post(f"/matches/{part}/codage/import", data={"mode": "ajouter"},
                    files=[("files", ("Q1.csv", q1.encode(), "text/csv")), ("files", ("Q2.csv", q2.encode(), "text/csv"))])
    assert r.status_code == 200, r.text
    with SessionLocal() as db:
        assert db.get(Match, coded).team_id == db.get(Match, part).team_id
        team_id = db.get(Match, coded).team_id
    client.post(f"/teams/{team_id}/players", data={"name": "Alice", "cap_number": "4"})
    html = client.get(f"/teams/{team_id}").text
    sec = html[html.index('id="teamSeason"'):]
    sec = sec[:sec.index("</section>")]
    t = _text(sec)
    assert "Cumul sur 1 match" in t, t
    assert "1 match à feuille par joueuse d’une partie du match seulement" in t
    assert "Dont 1 match à feuille de totaux seule" not in t
    m = re.search(r'<tr data-season-key="buts">(.*?)</tr>', sec)
    assert _text(m.group(1)).strip() == "Buts 2 2,0 1 / 1"  # buts codés seulement, pas le « 1 » de Q1.csv
    roster = html[html.index('id="rosterTotals"'):]
    roster = _text(roster[:roster.index("</section>")])
    assert "(1 à feuille partielle, hors total)" in roster, roster
    from models import Player
    with SessionLocal() as db:
        pid = db.query(Player).filter(Player.team_id == team_id, Player.cap_number == 4).one().id
    page = _text(client.get(f"/players/{pid}").text)
    assert "Feuille par joueuse d’une partie du match seulement" in page
    assert "(hors 1 match à feuille partielle)" in page
