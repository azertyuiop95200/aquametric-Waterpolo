"""P2-796 : la page résultat affichait « tirs 10 – 14 » sans dire que des tirs rejetés au dernier import manquaient
(réussite au tir surestimée) ; seul le rapport statistique le disait."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

ACTIONS = ("periode,chrono,equipe,joueur,type,issue\n1,07:00,A,4,tir,but\n1,06:30,B,7,tir,rate\n"
           "1,06:00,B,5,tir,arret\n2,05:00,A,4,tir,but\n")


def _match(text):
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2796-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("a.csv", text.encode(), "text/csv"))],
                    data={"team_name": "Rouen", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return client, int(r.headers["location"].split("/")[2])


def test_result_page_recalls_rejected_shots():
    client, match_id = _match(ACTIONS)
    html = client.get(f"/matches/{match_id}/analysis/result").text
    assert 'id="lastImportRejected"' in html
    note = html[html.index('id="lastImportRejected"'):]
    note = note[:note.index("</p>")]
    assert "1 ligne ou fichier rejeté, non compté, dont 1 tir : tirs, réussite au tir et cadrage calculés sans lui" in note
    assert f'href="/matches/{match_id}/statistiques"' in note


def test_no_note_without_rejected_rows():
    client, match_id = _match(ACTIONS.replace(",rate", ",arret"))
    assert 'id="lastImportRejected"' not in client.get(f"/matches/{match_id}/analysis/result").text
