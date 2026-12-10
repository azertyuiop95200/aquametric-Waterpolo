"""P2-269 : une joueuse qui porte un autre bonnet dans un match (bonnet de l'effectif absent, nom lu identique) n'était
pas retrouvée. Le match est proposé « à vérifier » sur la fiche, hors des totaux — jamais fusionné tout seul."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

M1 = ("periode,chrono,equipe,joueur,type,issue,nom\n1,7:00,A,3,tir,but,Alice Martin\n1,6:00,B,4,tir,but,\n"
      "2,5:00,B,4,tir,hors_cadre,\n3,4:00,B,4,tir,hors_cadre,\n4,3:00,B,4,tir,hors_cadre,\n")  # P2-272 : 4 périodes codées
# match 2 : Alice porte le 8 ; le bonnet 3 n'existe pas
M2 = ("periode,chrono,equipe,joueur,type,issue,nom\n1,7:00,A,8,tir,but,Alice MARTIN\n1,6:30,A,8,tir,but,Alice MARTIN\n"
      "1,6:00,B,4,tir,but,\n2,5:00,B,4,tir,hors_cadre,\n3,4:00,B,4,tir,hors_cadre,\n4,3:00,B,4,tir,hors_cadre,\n")
# match 3 : bonnet 3 absent, aucun nom identique -> rien
M3 = "periode,chrono,equipe,joueur,type,issue,nom\n1,7:00,A,9,tir,but,Léa Roux\n1,6:00,B,4,tir,but,\n"


def _text(h):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h))


def test_other_cap_match_proposed_to_check_and_out_of_totals():
    from fastapi.testclient import TestClient
    from main import app
    from db import SessionLocal
    from models import Match
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2269-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Lille {uuid.uuid4().hex[:6]}"
    ids = []
    for opp, content in (("Nice", M1), ("Sète", M2), ("Pau", M3)):
        r = client.post("/stats/import/new", files=[("files", ("m.csv", content.encode(), "text/csv"))],
                        data={"team_name": team, "category": "Women", "opponent": opp}, follow_redirects=False)
        assert r.status_code == 303, r.text
        ids.append(int(r.headers["location"].split("/")[2]))
    with SessionLocal() as db:
        team_id = db.get(Match, ids[0]).team_id
    client.post(f"/teams/{team_id}/players", data={"name": "Alice Martin", "cap_number": "3"}, follow_redirects=False)
    pid = int(re.search(r'href="/players/(\d+)"', client.get(f"/teams/{team_id}").text).group(1))
    html = client.get(f"/players/{pid}").text
    sec = html[html.index('id="codedHistory"'):]
    sec = sec[:sec.index("</section>")]
    t = _text(sec)
    assert f"/matches/{ids[0]}/statistiques" in sec
    assert f"/matches/{ids[1]}/statistiques" in sec
    assert f"/matches/{ids[2]}/statistiques" not in sec
    assert "Bonnet 8 dans ce match (n° 3 dans l’effectif), rapproché par le nom : à vérifier, hors total" in t
    foot = _text(sec[sec.index("<tfoot>"):])
    # total = match 1 seulement (1 but), le match 2 (2 buts) est hors total
    assert foot.startswith(" Total (hors 1 match à vérifier) 1 "), foot


def test_cap_found_keeps_priority_over_name():
    from types import SimpleNamespace
    from services.player_coded_stats import _find_row
    p = SimpleNamespace(cap_number=3, name="Alice Martin")
    rows = [{"equipe": "X", "joueuse": "3", "nom": "Zoé"}, {"equipe": "X", "joueuse": "8", "nom": "Alice Martin"}]
    row, how = _find_row(rows, "X", p)
    assert how == "bonnet" and row["joueuse"] == "3"
    # deux lignes au même nom : ambiguë, rien proposé
    rows = [{"equipe": "X", "joueuse": "8", "nom": "Alice Martin"}, {"equipe": "X", "joueuse": "9", "nom": "alice martin"}]
    assert _find_row(rows, "X", p) == (None, "")
