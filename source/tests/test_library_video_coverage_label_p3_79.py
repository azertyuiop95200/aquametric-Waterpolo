"""P3-79 : la carte d'un match de la bibliothèque affichait « SPARSE · 0 % » (anglais brut) sans dire que cette
couverture ne compte que les preuves vidéo vérifiées — un match entièrement codé semblait n'avoir aucune donnée."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CSV = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,3,tir,but\n1,6:00,B,4,tir,but\n"


def test_library_card_coverage_is_titled_video_and_translated():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p379-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/")[2])
    html = client.get("/analysis-library").text
    i = html.index(f"/matches/{mid}/statistiques")
    card = html[html.rfind('<article class="aq-card">', 0, i):html.index("</article>", i)]
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", card))
    assert "SPARSE" not in text
    assert "Preuves vidéo : Insuffisante · 0" in text
    assert "data-video-coverage" in card and "statistiques codées ou importées n’y sont pas comptées" in card
