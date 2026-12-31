"""P2-262 : « Mon historique d'analyses » affichait « 0 événement codé » pour un match codé ou importé depuis des
fichiers de stats (seuls les événements tagués dans l'appli étaient comptés), sans lien vers son rapport statistique, et
invitait à « lancer l'analyse vidéo » d'un match sans vidéo."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CSV = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,3,tir,but\n1,6:00,B,4,tir,but\n2,5:00,A,5,tir,but\n"
BOX = "Equipe;Bonnet;Buts;Tirs\nLyon;4;3;5\nNice;9;4;9\n"


def test_history_shows_coding_sheet_and_stats_link():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2262-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    ids = []
    for name, content in (("m.csv", CSV), ("f.csv", BOX)):
        r = client.post("/stats/import/new", files=[("files", (name, content.encode(), "text/csv"))],
                        data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
        assert r.status_code == 303, r.text
        ids.append(int(r.headers["location"].split("/")[2]))
    html = client.get("/analysis-history").text
    coded = html[html.index(f'data-match-id="{ids[0]}"'):]
    coded = coded[:coded.index("</article>")]
    box = html[html.index(f'data-match-id="{ids[1]}"'):]
    box = box[:box.index("</article>")]
    # P2-2441 : ce codage n'a aucune action en périodes 3 et 4 : le score est dit partiel dans l'historique aussi
    assert ("3 actions codées · score codé Lyon 2 – 1 Nice <small class=\"muted\" data-partial>partiel : périodes 3, 4 non codées"
            "</small> · 0 <span") in coded, coded
    assert "événement codé" not in coded and ">événement tagué</span>" in coded
    assert f'href="/matches/{ids[0]}/statistiques"' in coded
    assert "feuille de totaux (2 joueuses) · buts de la feuille Lyon 3 – 4 Nice" in box
    assert f'href="/matches/{ids[1]}/statistiques"' in box
    assert "lancez l'analyse vidéo" not in coded and "Match sans vidéo" in coded
