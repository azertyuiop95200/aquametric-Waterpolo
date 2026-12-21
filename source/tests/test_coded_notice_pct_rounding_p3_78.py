"""P3-78 : bandeau « Statistiques codées » de la page du match : efficacité 2/3 affichée « 66,7 % » alors que le rapport
statistique complet dit « 67 % » (entier, arrondi moitié vers le haut) — même valeur, deux arrondis."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CSV = ("periode,chrono,equipe,joueur,type,issue,situation\n1,7:00,A,3,tir,but,\n1,6:00,A,4,tir,but,superiorite\n"
       "1,5:00,A,5,tir,arret,superiorite\n1,4:00,B,5,tir,but,\n2,6:00,A,2,tir,but,superiorite\n")


def test_notice_percent_is_integer_like_report():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p378-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": "Lionnes", "category": "Women", "opponent": "Rivales"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/")[2])
    html = client.get(f"/matches/{match_id}").text
    part = html[html.index("coded-stats-notice"):]
    part = part[:part.index("</section>")]
    assert "3 / 4 (75 %)" in part
    assert "2 / 3 (67 %)" in part and "66,7" not in part
