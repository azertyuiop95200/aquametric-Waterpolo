"""P2-256 : bandeau « Statistiques codées » (page du match, rapport coach, analyse approfondie, tactique) — la ligne
« Supériorité (6c5) 1 / 1 (100 %) » (buts / tirs dans la situation) se lisait comme un taux de conversion des
supériorités à 100 %, alors que le rapport complet dit « 1/≥2, % non mesuré » (exclusions non codées). Ligne titrée
« Buts / tirs · … » et note qui renvoie au rapport complet pour le taux de supériorité."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CSV = "periode,chrono,equipe,joueur,type,issue,situation\n1,5:10,A,3,tir,but,superiorite\n1,6:30,B,5,tir,but,\n"


def test_situation_rows_are_labelled_as_shots():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2256-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": "Lionnes", "category": "Women", "opponent": "Rivales"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/")[2])
    html = client.get(f"/matches/{match_id}").text
    part = html[html.index("coded-stats-notice"):]
    part = part[:part.index("</section>")]
    assert "<td>Buts / tirs · Supériorité (6c5)</td>" in part
    assert "<td>Supériorité (6c5)</td>" not in part
    assert 'id="codedNoticeSituationNote"' in part and "taux de conversion des supériorités" in part
