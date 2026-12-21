"""P2-268 : la fiche joueuse ignorait les matchs dont la seule donnée est une feuille de totaux par joueuse importée
(aucune action codée). Ils apparaissent maintenant, marqués « feuille de totaux importée », valeurs telles qu'importées,
colonne absente de la feuille = « – » (jamais 0) ; un match codé garde les valeurs du codage."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CODED = ("periode,chrono,equipe,joueur,type,issue,nom\n1,7:00,A,3,tir,but,Alice Martin\n1,6:00,B,4,tir,but,\n"
         "2,5:00,B,4,tir,hors_cadre,\n3,4:00,B,4,tir,hors_cadre,\n4,3:00,B,4,tir,hors_cadre,\n")  # P2-272 : 4 périodes codées
BOX = "equipe,bonnet,nom,buts,tirs,exclusions\nA,3,Alice Martin,2,5,1\nA,5,Léa,0,1,0\nB,4,Rivale,1,2,0\n"


def _text(h):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h))


def test_player_page_includes_box_score_only_match():
    from fastapi.testclient import TestClient
    from main import app
    from db import SessionLocal
    from models import Match
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2268-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Lyon {uuid.uuid4().hex[:6]}"
    ids = []
    for opp, name, content in (("Nice", "m.csv", CODED), ("Sète", "feuille.csv", BOX)):
        r = client.post("/stats/import/new", files=[("files", (name, content.encode(), "text/csv"))],
                        data={"team_name": team, "category": "Women", "opponent": opp}, follow_redirects=False)
        assert r.status_code == 303, r.text
        ids.append(int(r.headers["location"].split("/")[2]))
    with SessionLocal() as db:
        team_ids = {db.get(Match, i).team_id for i in ids}
    assert len(team_ids) == 1
    team_id = team_ids.pop()
    client.post(f"/teams/{team_id}/players", data={"name": "Alice Martin", "cap_number": "3"}, follow_redirects=False)
    page = client.get(f"/teams/{team_id}").text
    pid = int(re.search(r'href="/players/(\d+)"', page).group(1))
    html = client.get(f"/players/{pid}").text
    sec = html[html.index('id="codedHistory"'):]
    sec = sec[:sec.index("</section>")]
    for mid in ids:
        assert f"/matches/{mid}/statistiques" in sec
    assert sec.count("data-box-source") == 1
    rows = re.findall(r"<tr>(.*?)</tr>", sec[sec.index("<tbody>"):sec.index("</tbody>")])
    box_row = _text(next(r for r in rows if f"/matches/{ids[1]}/" in r))
    # Buts 2, Tirs 5, Tirs cadrés – (P2-496), Passes déc. –, Excl. provoquées –, Excl. commises 1, puis non mesuré
    assert "feuille de totaux importée 2 5 – – – 1 – – – – – – " in box_row, box_row
    foot = _text(sec[sec.index("<tfoot>"):])
    # buts : 1 (codage) + 2 (feuille) = 3 sur 2 matchs ; tirs : 5 sur 1 match (codage : aucun tir de A hors but -> 1)
    assert foot.startswith(" Total 3 "), foot
