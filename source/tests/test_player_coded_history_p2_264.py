"""P2-264 : la fiche joueuse ne montrait que les événements vérifiés de l'appli ; une joueuse dont les matchs sont codés
ou importés depuis des fichiers de stats n'y avait aucune statistique. Section « Match par match » (bonnet de
l'effectif), « – » pour un indicateur non mesuré, total sur les matchs mesurés, nom lu différent signalé."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

M1 = ("periode,chrono,equipe,joueur,type,issue,nom\n1,7:00,A,3,tir,but,Alice Martin\n1,6:00,B,4,tir,but,\n"
      "2,5:00,A,3,tir,arret,Alice Martin\n2,4:00,A,5,tir,but,\n3,4:00,B,4,tir,but,\n4,3:00,B,4,tir,but,\n")
M2 = ("periode,chrono,equipe,joueur,type,issue,nom\n1,7:00,A,3,tir,but,Zoé Petit\n1,6:00,B,4,tir,but,\n"
      "2,5:00,B,4,tir,but,\n3,4:00,B,4,tir,but,\n4,3:00,B,4,tir,but,\n")  # P2-272 : 4 périodes codées, buts seuls


def _text(h):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h))


def test_player_page_lists_coded_stats_per_match():
    from fastapi.testclient import TestClient
    from main import app
    from db import SessionLocal
    from models import Match
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2264-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Lyon {uuid.uuid4().hex[:6]}"
    ids = []
    for opp, content in (("Nice", M1), ("Sète", M2)):
        r = client.post("/stats/import/new", files=[("files", ("m.csv", content.encode(), "text/csv"))],
                        data={"team_name": team, "category": "Women", "opponent": opp}, follow_redirects=False)
        assert r.status_code == 303, r.text
        ids.append(int(r.headers["location"].split("/")[2]))
    with SessionLocal() as db:
        team_ids = {db.get(Match, i).team_id for i in ids}
    assert len(team_ids) == 1, "les deux imports doivent viser la même équipe"
    team_id = team_ids.pop()
    assert client.post(f"/teams/{team_id}/players", data={"name": "Alice Martin", "cap_number": "3"},
                       follow_redirects=False).status_code == 303
    page = client.get("/teams/%d" % team_id).text
    pid = int(re.search(r'href="/players/(\d+)"', page).group(1))
    html = client.get(f"/players/{pid}").text
    assert 'id="codedHistory"' in html
    sec = html[html.index('id="codedHistory"'):]
    sec = sec[:sec.index("</section>")]
    t = _text(sec)
    assert "par le bonnet n° 3" in t
    for mid in ids:
        assert f"/matches/{mid}/statistiques" in sec
    # match 2 : seuls des buts codés -> tirs non mesurés ; nom lu différent signalé
    assert "Bonnet 3 lu au nom de « Zoé Petit » : à vérifier" in t
    foot = _text(sec[sec.index("<tfoot>"):])
    # buts : 1 + 1 = 2 sur 2 matchs ; tirs : 2 mesurés dans le match 1 seulement
    assert foot.startswith(" Total 2 2 (1 / 2 matchs mesurés)"), foot


def test_player_page_without_coded_matches_has_no_section():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2264b-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", M2.encode(), "text/csv"))],
                    data={"team_name": "Brest", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    from db import SessionLocal
    from models import Match
    with SessionLocal() as db:
        team_id = db.get(Match, int(r.headers["location"].split("/")[2])).team_id
    client.post(f"/teams/{team_id}/players", data={"name": "Inès", "cap_number": "9"}, follow_redirects=False)
    pid = int(re.search(r'href="/players/(\d+)"', client.get(f"/teams/{team_id}").text).group(1))
    assert 'id="codedHistory"' not in client.get(f"/players/{pid}").text
