"""P2-227 : la liste « Vos matchs » affichait seulement « Vidéo : Aucune · Sans vidéo » pour un match créé depuis des
fichiers de stats : son codage (actions importées) était invisible. Colonne « Statistiques » : nombre d'actions codées
(lien vers le rapport statistique) ou feuille de totaux, « — » sinon."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def test_matches_list_shows_coded_actions():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2227-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    csv = "periode,chrono,equipe,joueur,type,issue\n1,7:30,A,4,tir,but\n1,6:55,B,7,tir,arret\n2,5:00,B,7,tir,but\n"
    r = client.post("/stats/import/new", files=[("files", ("m.csv", csv.encode(), "text/csv"))],
                    data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "B"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/")[2])
    page = client.get("/matches")
    assert page.status_code == 200
    assert "<th>Statistiques</th>" in page.text
    assert f'<a href="/matches/{match_id}/statistiques">3 actions codées</a>' in page.text


def test_dashboard_resume_list_shows_coded_actions_p2_229():
    """P2-229 : « Reprendre une analyse » (tableau de bord) : « Sans vidéo » seul ; nombre d'actions codées ajouté."""
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2229-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    csv = "periode,chrono,equipe,joueur,type,issue\n1,7:30,A,4,tir,but\n1,6:55,B,7,tir,arret\n"
    r = client.post("/stats/import/new", files=[("files", ("m.csv", csv.encode(), "text/csv"))],
                    data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "B"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    page = client.get("/dashboard")
    assert page.status_code == 200
    assert "Sans vidéo</span> · 2 actions codées</span>" in page.text
