"""P3-64 : les pages d'un match masculin (tactique, résultat, export HTML…) disaient « la gardienne », « les joueuses »."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

from analytics.wording import masculinize_text
from main import app
from services.match_wording_middleware import masculinize_page

CSV = """periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2
1,7:30,A,4,tir,but,jeu_place,4,10,
2,5:00,B,7,tir,but,jeu_place,5,10,
"""


def _match(category):
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p364-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": category, "opponent": "Adv"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    return client, int(r.headers["location"].split("/")[2])


def test_men_match_pages_are_masculine_but_navigation_is_unchanged():
    client, match_id = _match("Men")
    tactics = client.get(f"/matches/{match_id}/tactics")
    assert tactics.status_code == 200
    html = tactics.text
    main = html.split("</aside>", 1)[-1]
    assert "la gardienne" not in main and "le gardien" in main
    assert "l'exclue" not in main and "l&#39;exclue" not in main and "l&#39;exclu" in main  # Jinja échappe l'apostrophe
    # La navigation commune du site garde ses libellés.
    assert "Fiches joueuses" in html
    # Les autres méthodes et les réponses non HTML ne sont pas touchées.
    assert client.get(f"/matches/{match_id}/statistiques.csv").status_code == 200


def test_women_match_pages_unchanged():
    client, match_id = _match("Women")
    main = client.get(f"/matches/{match_id}/tactics").text.split("</aside>", 1)[-1]
    assert "la gardienne" in main


def test_page_rewrite_skips_aside_and_rewrites_the_rest():
    html = "<aside><a>Fiches joueuses</a></aside><main><p>Rapport joueuse</p></main>"
    assert masculinize_page(html) == "<aside><a>Fiches joueuses</a></aside><main><p>Rapport joueur</p></main>"
    assert masculinize_text("suivre la rentrée de l’exclue") == "suivre la rentrée de l’exclu"
    assert masculinize_text("de l&#39;exclue") == "de l&#39;exclu"
