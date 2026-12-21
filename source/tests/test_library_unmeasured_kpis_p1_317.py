"""P1-317 : bibliothèque d'analyse (« Mes matchs analysés ») — sans événement vérifié, les indicateurs s'affichaient
« Buts / tirs 0 / 0 », « Ballons touchés 0 »… même pour un match dont le codage donne 3 buts (non mesuré présenté comme
zéro). Ils sont remplacés par « non mesurés » et un résumé des statistiques codées / importées avec lien."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CSV = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,3,tir,but\n1,6:00,B,4,tir,but\n2,5:00,A,5,tir,but\n"
BOX = "Equipe;Bonnet;Buts;Tirs\nLyon;4;3;5\nNice;9;4;9\n"


def _card(html, match_id):
    i = html.index(f"/matches/{match_id}/statistiques")
    start = html.rfind('<article class="aq-card">', 0, i)
    return html[start:html.index("</article>", i)]


def test_library_cards_do_not_show_fake_zeros():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p1317-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    ids = []
    for name, content in (("m.csv", CSV), ("f.csv", BOX)):
        r = client.post("/stats/import/new", files=[("files", (name, content.encode(), "text/csv"))],
                        data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
        assert r.status_code == 303, r.text
        ids.append(int(r.headers["location"].split("/")[2]))
    html = client.get("/analysis-library").text
    coded, box = _card(html, ids[0]), _card(html, ids[1])
    for card in (coded, box):
        assert "data-unmeasured" in card and "Ballons touchés" not in card
        assert not re.search(r"<b>0 / 0</b>", card)
    text = lambda h: re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h))
    assert "Statistiques codées : 3 actions codées · score codé Lyon 2 – 1 Nice" in text(coded)
    assert "Statistiques importées : feuille de totaux (2 joueuses) · buts de la feuille Lyon 3 – 4 Nice" in text(box)
