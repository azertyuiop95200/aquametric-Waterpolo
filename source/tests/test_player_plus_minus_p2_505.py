"""P2-505 : fiche joueuse — colonne « +/- » lue de la feuille de totaux importée (P2-504) : valeur signée telle
qu'importée, « – » quand la feuille ne la donne pas."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

BOX = "equipe,bonnet,nom,buts,tirs,+/-\nA,3,Alice Martin,2,5,-2\nA,5,Léa,0,1,+1\nB,4,Rivale,1,2,\n"


def _text(h):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h))


def test_player_page_shows_signed_plus_minus_from_box_sheet():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2505-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Lyon {uuid.uuid4().hex[:6]}"
    r = client.post("/stats/import/new", files=[("files", ("feuille.csv", BOX.encode(), "text/csv"))],
                    data={"team_name": team, "category": "Women", "opponent": "Sète"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/")[2])
    stats = client.get(f"/matches/{mid}/statistiques").text
    assert "<th>+/-</th>" in stats and "<td>-2</td>" in stats and "<td>+1</td>" in stats
    from db import SessionLocal
    from models import Match
    with SessionLocal() as db:
        team_id = db.get(Match, mid).team_id
    client.post(f"/teams/{team_id}/players", data={"name": "Alice Martin", "cap_number": "3"}, follow_redirects=False)
    page = client.get(f"/teams/{team_id}").text
    pid = int(re.search(r'href="/players/(\d+)"', page).group(1))
    html = client.get(f"/players/{pid}").text
    sec = html[html.index('id="codedHistory"'):]
    sec = sec[:sec.index("</section>")]
    assert "<th>+/-</th>" in sec
    row = _text(sec[sec.index("<tbody>"):sec.index("</tbody>")])
    assert " -2 " in row, row
