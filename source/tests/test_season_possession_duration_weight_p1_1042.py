"""P1-1042 (reste de P1-1031) : la durée moyenne de possession cumulée sur la saison était pondérée par TOUTES les
possessions codées du match, y compris celles dont la durée n'est pas mesurée (ballon adverse sans fin connue de
l'attaque) ; elle l'est maintenant par les possessions mesurées."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

# match 1 : 3 possessions de A, 2 mesurées (20 s et 10 s : moyenne 15 s), celle du milieu sans fin connue
M1 = ("periode,chrono,equipe,joueur,type,issue\n1,8:00,A,,possession,tir_rate\n1,7:40,A,3,tir,arret\n"
      "1,7:30,B,7,tir,hors_cadre\n1,7:20,A,,possession,perte\n1,7:00,B,7,tir,but\n1,6:50,A,,possession,but\n"
      "1,6:40,A,4,tir,but\n1,6:30,B,7,tir,hors_cadre\n2,7:00,A,3,tir,but\n3,7:00,A,3,tir,arret\n4,7:00,B,8,tir,but\n")
# match 2 : 2 possessions de A, mesurées toutes les deux (10 s)
M2 = ("periode,chrono,equipe,joueur,type,issue\n1,8:00,A,,possession,but\n1,7:50,A,3,tir,but\n1,7:40,B,7,tir,hors_cadre\n"
      "1,7:30,A,,possession,tir_rate\n1,7:20,A,4,tir,arret\n1,7:10,B,7,tir,but\n2,7:00,A,3,tir,but\n3,7:00,A,3,tir,arret\n"
      "4,7:00,B,8,tir,but\n")


def _text(h):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h))


def test_measured_count_exposed():
    from analytics.events import load_events, compute
    ev, err = load_events(M1)
    a = compute(ev)['equipes']['A']
    assert (a['possessions'], a['duree_possession_moy'], a['duree_possession_n']) == (3, 15.0, 2)


def test_season_mean_weighted_by_measured_possessions():
    from fastapi.testclient import TestClient
    from main import app
    from db import SessionLocal
    from models import Match
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p11042-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Metz {uuid.uuid4().hex[:6]}"
    ids = []
    for opp, content in (("Nice", M1), ("Sète", M2)):
        r = client.post("/stats/import/new", files=[("files", ("m.csv", content.encode(), "text/csv"))],
                        data={"team_name": team, "category": "Women", "opponent": opp}, follow_redirects=False)
        assert r.status_code == 303, r.text
        ids.append(int(r.headers["location"].split("/")[2]))
    with SessionLocal() as db:
        team_id = db.get(Match, ids[0]).team_id
    html = client.get(f"/teams/{team_id}").text
    sec = html[html.index('id="teamSeason"'):]
    sec = sec[:sec.index("</section>")]
    m = re.search(r'<tr data-season-key="duree_possession_moy">(.*?)</tr>', sec, re.S)
    assert m, sec[:2000]
    row = _text(m.group(1))
    # (15 × 2 + 10 × 2) / 4 = 12,5 s ; avant : (15 × 3 + 10 × 2) / 5 = 13,0 s
    assert " 12,5 " in f" {row} ", row
