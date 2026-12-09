"""P2-215 : pages historiques (rapport coach, analyse approfondie, tactique, page du match) d'un match codé/importé —
le bandeau donnait seulement le nombre d'actions et le score ; il donne maintenant buts / tirs / efficacité codés par
équipe et par situation (mêmes règles d'inconnu « ? » que le rapport statistique complet, rien d'inventé)."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

from main import app

CSV = """periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2
1,7:30,A,4,tir,but,jeu_place,4,10,
1,6:55,B,7,tir,arret,jeu_place,6,8,
2,5:00,B,7,tir,but,jeu_place,5,10,
3,4:00,A,5,tir,but,superiorite,2,10,
3,3:00,A,5,tir,arret,superiorite,2,10,
4,3:00,A,3,tir,hors_cadre,,,,
"""


def _match(csv):
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2215-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", csv.encode(), "text/csv"))],
                    data={"team_name": "Lionnes", "category": "Women", "opponent": "Rivales"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return client, int(r.headers["location"].split("/")[2])


def _notice(html):
    start = html.index("coded-stats-notice")
    return html[start:html.index("</section>", start)]


def test_notice_gives_coded_shots_efficiency_and_situations():
    client, match_id = _match(CSV)
    for page in ("report", "intelligence", "tactics", ""):
        part = _notice(client.get(f"/matches/{match_id}/{page}".rstrip("/")).text)
        assert "<th>Lionnes</th><th>Rivales</th>" in part, page
        assert "<td>2 / 4 (50 %)</td><td>1 / 2 (50 %)</td>" in part, page
        assert "Supériorité" in part and "<td>1 / 2 (50 %)</td><td>0 / 0</td>" in part, page


def test_goals_only_sheet_keeps_shots_unknown():
    csv = "periode,chrono,equipe,joueur,type,issue\n1,7:30,A,4,tir,but\n2,5:00,B,7,tir,but\n"
    client, match_id = _match(csv)
    part = _notice(client.get(f"/matches/{match_id}/report").text)
    assert "<td>1 / ?</td><td>1 / ?</td>" in part  # aucun tir manqué codé : nombre de tirs inconnu, pas d'efficacité
    assert "100 %" not in part
