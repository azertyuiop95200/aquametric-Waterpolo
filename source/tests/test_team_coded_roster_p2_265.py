"""P2-265 : une équipe créée depuis des fichiers de stats avait un effectif vide alors que ses joueuses (bonnets, noms)
sont lues dans les matchs codés : la fiche équipe propose de les ajouter (confirmation par l'utilisateur), sans
reprendre celles déjà dans l'effectif ni les joueuses adverses."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

M1 = ("periode,chrono,equipe,joueur,type,issue,nom\n1,7:00,A,3,tir,but,Alice Martin\n1,6:00,B,4,tir,but,Nina Opp\n"
      "2,5:00,A,5,tir,but,\n")
M2 = "periode,chrono,equipe,joueur,type,issue,nom\n1,7:00,A,3,tir,but,Alice Martin\n1,5:00,A,8,tir,arret,Léa Roux\n"


def test_team_page_offers_players_read_in_coded_matches():
    from fastapi.testclient import TestClient
    from main import app
    from db import SessionLocal
    from models import Match
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2265-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Lyon {uuid.uuid4().hex[:6]}"
    ids = []
    for opp, content in (("Nice", M1), ("Sète", M2)):
        r = client.post("/stats/import/new", files=[("files", ("m.csv", content.encode(), "text/csv"))],
                        data={"team_name": team, "category": "Women", "opponent": opp}, follow_redirects=False)
        assert r.status_code == 303, r.text
        ids.append(int(r.headers["location"].split("/")[2]))
    with SessionLocal() as db:
        team_id = db.get(Match, ids[0]).team_id
    client.post(f"/teams/{team_id}/players", data={"name": "Léa Roux", "cap_number": "8"}, follow_redirects=False)
    html = client.get(f"/teams/{team_id}").text
    sec = html[html.index('id="codedRoster"'):]
    sec = sec[:sec.index("</section>")]
    forms = re.findall(r"<form[^>]*data-coded-player>.*?</form>", sec)
    caps = [re.search(r'name="cap_number" value="([^"]*)"', f).group(1) for f in forms]
    assert caps == ["3", "5"], caps  # 8 déjà dans l'effectif, 4 = adverse
    assert 'value="Alice Martin"' in forms[0] and "2 matchs" in forms[0]
    assert 'name="name" value=""' in forms[1] and "required" in forms[1]
    assert "Rien n’est ajouté sans votre confirmation" in sec
    # ajout confirmé -> disparaît de la liste
    client.post(f"/teams/{team_id}/players", data={"name": "Alice Martin", "cap_number": "3"}, follow_redirects=False)
    html = client.get(f"/teams/{team_id}").text
    sec = html[html.index('id="codedRoster"'):].split("</section>")[0]
    assert 'name="cap_number" value="3"' not in sec and 'name="cap_number" value="5"' in sec
