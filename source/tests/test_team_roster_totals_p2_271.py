"""P2-271 : la fiche équipe ne donnait aucun cumul par joueuse ; il fallait ouvrir chaque fiche joueuse. Tableau
« Cumul par joueuse de l'effectif » : mêmes totaux que la fiche joueuse (bonnet, non mesuré « – », matchs à vérifier
hors total)."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

M1 = ("periode,chrono,equipe,joueur,type,issue,nom\n1,7:00,A,3,tir,but,Alice Martin\n1,6:00,A,3,tir,arret,Alice Martin\n"
      "2,5:00,A,5,tir,but,Inès\n3,4:00,B,7,tir,but,\n4,3:00,B,7,tir,hors_cadre,\n")
# match 2 : Alice sous le 8 (bonnet 3 absent) -> à vérifier, hors total ; Inès marque encore
M2 = ("periode,chrono,equipe,joueur,type,issue,nom\n1,7:00,A,8,tir,but,Alice Martin\n2,5:00,A,5,tir,but,Inès\n"
      "3,4:00,B,7,tir,but,\n4,3:00,B,7,tir,hors_cadre,\n")
# (P2-272 : 4 périodes codées, sinon le match est au codage partiel et hors total)


def _text(h):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h))


def test_team_page_lists_roster_totals():
    from fastapi.testclient import TestClient
    from main import app
    from db import SessionLocal
    from models import Match
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2271-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Nancy {uuid.uuid4().hex[:6]}"
    ids = []
    for opp, content in (("Nice", M1), ("Sète", M2)):
        r = client.post("/stats/import/new", files=[("files", ("m.csv", content.encode(), "text/csv"))],
                        data={"team_name": team, "category": "Women", "opponent": opp}, follow_redirects=False)
        assert r.status_code == 303, r.text
        ids.append(int(r.headers["location"].split("/")[2]))
    with SessionLocal() as db:
        team_id = db.get(Match, ids[0]).team_id
    for name, cap in (("Alice Martin", "3"), ("Inès", "5"), ("Zoé", "11")):
        client.post(f"/teams/{team_id}/players", data={"name": name, "cap_number": cap}, follow_redirects=False)
    html = client.get(f"/teams/{team_id}").text
    sec = html[html.index('id="rosterTotals"'):]
    sec = sec[:sec.index("</section>")]
    rows = [_text(m).strip() for m in re.findall(r'<tr data-roster-player="\d+">(.*?)</tr>', sec)]
    # Alice : 1 match sûr (1 but / 2 tirs), 1 à vérifier ; Inès : 2 buts en 2 matchs ; Zoé (jamais lue) omise
    assert rows[0].startswith("#3 Alice Martin (1 à vérifier) 1 1 2"), rows
    assert rows[1].startswith("#5 Inès 2 2 "), rows
    assert len(rows) == 2


def test_team_page_without_roster_has_no_section():
    from fastapi.testclient import TestClient
    from main import app
    from db import SessionLocal
    from models import Match
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2271b-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", M1.encode(), "text/csv"))],
                    data={"team_name": "Vichy", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    with SessionLocal() as db:
        team_id = db.get(Match, int(r.headers["location"].split("/")[2])).team_id
    assert 'id="rosterTotals"' not in client.get(f"/teams/{team_id}").text
