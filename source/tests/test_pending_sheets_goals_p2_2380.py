"""P2-2380 (sonde 678, `sonde_deux_fichiers.py --sans-xml --feuilles q12`) : feuilles par joueuse « Q1.csv » + « Q2.csv » seulement, sans
codage. Le rapport disait les totaux de Q1 « lus comme ceux du match » (contraire au score final « non mesuré » et aux points clés), les
buts de Q2.csv n'apparaissaient nulle part, et « Écarts ci-dessus : feuille comparée aux seules actions codées en P1 » sans aucune action."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

Q1 = 'Equipe;Bonnet;Buts;Tirs\nGranville;4;1;2\nGranville;7;0;0\nLille;9;0;1\n'
Q2 = 'Equipe;Bonnet;Buts;Tirs\nGranville;4;0;1\nGranville;7;1;2\nLille;9;1;1\n'
Q2_BLANK = 'Equipe;Bonnet;Buts;Tirs\nGranville;4;0;1\nGranville;7;1;2\nLille;9;;1\n'


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p22380-{uuid.uuid4().hex[:10]}@example.com", "password": "password123"})
    return client


def _match(client, q2):
    r = client.post("/stats/import/new", files=[("files", ("Q1.csv", Q1.encode(), "text/csv"))],
                    data={"team_name": "Granville", "category": "Women", "opponent": "Lille"}, follow_redirects=False)
    assert r.status_code == 303, r.text[:400]
    mid = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    r = client.post(f"/matches/{mid}/codage/import", data={"mode": "ajouter"}, files=[("files", ("Q2.csv", q2.encode(), "text/csv"))],
                    headers={"accept": "application/json"})
    assert r.status_code == 200, r.text[:400]
    return mid, r.json()


def test_partial_sheets_goals_listed_and_not_read_as_match():
    client = _client()
    mid, added = _match(client, Q2)
    assert not any("lue comme les totaux du MATCH" in w for w in added["points_a_verifier_feuille"])
    page = client.get(f"/matches/{mid}/statistiques").text
    assert "lus comme ceux du match" not in page
    assert "« Q1.csv » seulement (pas ceux du match entier)" in page
    assert ("Buts par feuille reçue : P1 (« Q1.csv ») Granville 1 – 0 Lille ; P2 (« Q2.csv ») Granville 1 – 1 Lille — total des "
            "périodes reçues (P1, P2) : Granville 2 – 1 Lille") in page.replace("&#39;", "'")
    assert "Écarts ci-dessus" not in page  # aucune action codée


def test_blank_goal_cell_is_unknown_not_zero():
    client = _client()
    mid, _ = _match(client, Q2_BLANK)
    page = client.get(f"/matches/{mid}/statistiques").text
    assert "P2 (« Q2.csv ») Granville 1 – ? Lille" in page
    assert "total des périodes reçues (P1, P2) : Granville 2 – ? Lille" in page
