"""P3-2152 (sonde 655, `sonde_deux_fichiers.py --duree 7:00 --q2-start 300 --doublon xml2 --lille-goal-unfilmed --code-lille 6:50
--feuilles juste --tableaux mt-ecart`) : « Feuille de totaux importée : 3 joueuses, buts 3 – 1 (tableau d’équipes importé, qui compte
aussi des buts sans joueuse) » lisait comme si la feuille par joueuse comptait 3 – 1, alors qu'elle dit 2 – 1 (l'en-tête et le
rapport exporté donnaient déjà la somme de la feuille) : la somme de la feuille est rappelée (page résultat, rapport exporté,
bandeau de la page Statistiques sans codage)."""
import html
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from tests.test_box_goals_from_team_sheet_said_p2_1209 import SHEET


def test_player_sum_said_beside_team_sheet_goals():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p32152-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Caen {uuid.uuid4().hex[:6]}"
    files = [("feuille.csv", SHEET), ("bilan.csv", "Statistique;{t};Sète\nButs;7;3\nTirs;14;9\n")]
    r = client.post("/stats/import/new", files=[("files", (n, c.format(t=team).encode(), "text/csv")) for n, c in files],
                    data={"team_name": team, "category": "Women", "opponent": "Sète"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/")[2])
    txt = lambda h: html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h)))  # noqa: E731
    stats = txt(client.get(f"/matches/{mid}/statistiques").text)
    assert (f"buts {team} 7 – 3 Sète (tableau d'équipes importé, qui compte aussi des buts sans joueuse ; feuille par "
            "joueuse : 6 – 3)") in stats, stats[:6000]
    for page in (txt(client.get(f"/matches/{mid}/analysis/result").text),
                 txt(client.get(f"/matches/{mid}/analysis/report.html").text)):
        assert "buts 7 – 3 (tableau d’équipes importé, qui compte aussi des buts sans joueuse ; feuille par joueuse : 6 – 3)" in page
