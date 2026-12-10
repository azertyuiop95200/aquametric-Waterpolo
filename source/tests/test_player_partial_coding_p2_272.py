"""P2-272 : un match au codage partiel (période réglementaire sans aucune action codée) était compté dans les totaux de
la fiche joueuse et du cumul par joueuse sans être signalé (comptes sous-estimés). Il est signalé sur la ligne et mis
hors total, comme dans le cumul d'équipe (P2-270)."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

# match complet : Alice (3) 1 but
FULL = ("periode,chrono,equipe,joueur,type,issue,nom\n1,7:00,A,3,tir,but,Alice Martin\n2,6:00,B,4,tir,but,\n"
        "3,5:00,A,5,tir,arret,\n4,4:00,B,4,tir,hors_cadre,\n")
# match codé sur P1 seulement : Alice 2 buts -> hors total
PART = "periode,chrono,equipe,joueur,type,issue,nom\n1,7:00,A,3,tir,but,Alice Martin\n1,6:30,A,3,tir,but,Alice Martin\n1,6:00,B,4,tir,but,\n"


def _text(h):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h))


def test_partial_match_flagged_and_out_of_totals():
    from fastapi.testclient import TestClient
    from main import app
    from db import SessionLocal
    from models import Match
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2272-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Brest {uuid.uuid4().hex[:6]}"
    ids = []
    for opp, content in (("Nice", FULL), ("Sète", PART)):
        r = client.post("/stats/import/new", files=[("files", ("m.csv", content.encode(), "text/csv"))],
                        data={"team_name": team, "category": "Women", "opponent": opp}, follow_redirects=False)
        assert r.status_code == 303, r.text
        ids.append(int(r.headers["location"].split("/")[2]))
    with SessionLocal() as db:
        team_id = db.get(Match, ids[0]).team_id
    client.post(f"/teams/{team_id}/players", data={"name": "Alice Martin", "cap_number": "3"}, follow_redirects=False)
    team_html = client.get(f"/teams/{team_id}").text
    pid = int(re.search(r'href="/players/(\d+)"', team_html).group(1))
    html = client.get(f"/players/{pid}").text
    sec = html[html.index('id="codedHistory"'):]
    sec = sec[:sec.index("</section>")]
    t = _text(sec)
    assert f"/matches/{ids[1]}/statistiques" in sec  # la ligne reste visible
    assert "Codage partiel : périodes 2, 3, 4 sans action codée, hors total" in t
    foot = _text(sec[sec.index("<tfoot>"):])
    assert foot.startswith(" Total (hors 1 match au codage partiel) 1 "), foot  # 1 but (match complet), pas 3
    # cumul par joueuse de la fiche équipe : même règle
    roster = team_html[team_html.index('id="rosterTotals"'):]
    roster = _text(roster[:roster.index("</section>")])
    assert "(1 au codage partiel, hors total) 1 1 " in roster, roster
