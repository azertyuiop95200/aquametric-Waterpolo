"""P2-511 : plusieurs tableaux de totaux par équipe d'un même match importés ensemble (avant : refusés, seul le cas
« un fichier » était lu). Réunis indicateur par indicateur ; valeur différente = non lue (jamais choisie) ; scores
différents = refus expliqué (jamais additionnés)."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

SHOTS = "Statistique;Rouen;Nice\nButs;9;7\nTirs;25;20\nQ1;2;1\nQ2;3;2\nQ3;2;2\nQ4;2;2\n"
EXCL = "Statistique;Rouen;Nice\nButs;9;7\nTirs;24;20\nExclusions;6;8\n"


def test_merge_pure():
    from analytics.app_bridge import team_aliases
    from analytics.team_sheet import merge, read_team_sheet as _read
    al = team_aliases("Rouen", "Nice")

    def read_team_sheet(t):
        return _read(t, al)
    a, b = read_team_sheet(SHOTS), read_team_sheet(EXCL)
    out, why = merge([("tirs.csv", a), ("excl.csv", b)])
    assert why is None
    assert out["A"]["buts"] == 9 and out["B"]["buts"] == 7
    assert "tirs" not in out["A"] and out["B"]["tirs"] == 20  # 25 vs 24 : non lu ; 20 partout : gardé
    assert out["A"]["exclusions"] == 6 and out["periodes"][2] == {"A": 3, "B": 2}
    assert any("25 dans tirs.csv" in u and "24 dans excl.csv" in u for u in out["non_lus"])
    out, why = merge([("p1.csv", read_team_sheet("Statistique;Rouen;Nice\nButs;2;1\n")), ("m.csv", a)])
    assert out is None and "scores différents" in why and "p1.csv 2 – 1" in why


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2511-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _new(client, files):
    return client.post("/stats/import/new", files=[("files", (n, t.encode(), "text/csv")) for n, t in files],
                       data={"team_name": "Rouen", "category": "Women", "opponent": "Nice"}, follow_redirects=False)


def test_two_team_sheets_imported_together():
    client = _client()
    r = _new(client, [("tirs.csv", SHOTS), ("excl.csv", EXCL)])
    assert r.status_code == 303, r.text
    html = client.get(r.headers["location"]).text
    assert 'id="tableauEquipes"' in html and "P2 3 – 2" in html
    sec = html[html.index('id="tableauEquipes"'):]
    sec = sec[:sec.index("</section>")]
    assert "Exclusions" in sec and "non lu" in sec
    match_id = int(r.headers["location"].split("/")[2])
    assert client.get(f"/matches/{match_id}/statistiques.csv").text.count("\n") <= 1  # aucune action fabriquée


def test_team_sheets_with_different_scores_refused():
    client = _client()
    r = _new(client, [("p1.csv", "Statistique;Rouen;Nice\nButs;2;1\n"), ("p2.csv", "Statistique;Rouen;Nice\nButs;3;2\n")])
    assert r.status_code == 400
    assert "scores différents" in r.text and "additionné" in r.text


def test_add_team_sheet_to_existing_one():
    client = _client()
    r = _new(client, [("tirs.csv", SHOTS)])
    match_id = int(r.headers["location"].split("/")[2])
    r = client.post(f"/matches/{match_id}/codage/import", data={"mode": "ajouter"},
                    files=[("files", ("excl.csv", EXCL.encode(), "text/csv"))], headers={"accept": "application/json"})
    assert r.status_code == 200, r.text
    data = r.json()["tableau_equipes"]
    assert data["A"]["exclusions"] == 6 and "tirs" not in data["A"] and data["A"]["buts"] == 9
    # « Remplacer » : seul le nouveau tableau compte
    r = client.post(f"/matches/{match_id}/codage/import", data={"mode": "remplacer"},
                    files=[("files", ("excl.csv", EXCL.encode(), "text/csv"))], headers={"accept": "application/json"})
    assert r.json()["tableau_equipes"]["A"]["tirs"] == 24
