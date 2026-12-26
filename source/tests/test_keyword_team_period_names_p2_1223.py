"""P2-1223 : fichiers / onglets « Nous Q1 » … « Eux Q4 » ou « A Q1 » … « B Q4 » (une feuille par équipe ET par quart, équipe
dite par mot-clé) : refusés (« période(s) non lue(s) », « colonne equipe absente ») alors que « Caen Q1 » (P0-953), « nous.csv »
et « A.csv » (P1-900) étaient acceptés. Mêmes mots, avec la période : acceptés ; un autre mot reste refusé."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def test_name_reading():
    from analytics.app_bridge import team_aliases, team_and_period_in_name
    al = team_aliases("Caen", "Sète", "")
    assert team_and_period_in_name("Nous Q1.csv", al) == ("A", "1")
    assert team_and_period_in_name("eux_q4.csv", al) == ("B", "4")
    assert team_and_period_in_name("A Q2.csv", al) == ("A", "2")
    assert team_and_period_in_name("classeur.xlsx › B Q3", al) == ("B", "3")
    assert team_and_period_in_name("Equipe adverse Q2.csv", al) == ("B", "2")
    assert team_and_period_in_name("Caen Q1.csv", al) == ("A", "1")  # inchangé
    assert team_and_period_in_name("Groupe A Q1.csv", al) == (None, None)  # autre mot : jamais deviné
    assert team_and_period_in_name("Nous.csv", al) == (None, None)  # sans période : lu ailleurs (P1-900), inchangé ici


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21223-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _files(us, them):
    files = []
    for q in range(1, 5):
        files.append(("files", (f"{us} Q{q}.csv", f"Numero;Nom;Buts;Tirs\n3;Ana;{q % 2 + 1};3\n".encode(), "text/csv")))
        files.append(("files", (f"{them} Q{q}.csv", f"Numero;Nom;Buts;Tirs\n7;Cy;{q % 2};2\n".encode(), "text/csv")))
    return files


def test_import_keyword_quarter_files():
    for us, them in (("Caen", "Sète"), ("Nous", "Eux"), ("A", "B")):
        client = _client()
        team = f"Caen {uuid.uuid4().hex[:6]}"
        files = _files(us, them)
        team = team if us != "Caen" else "Caen"
        pre = client.post("/stats/import/preview", files=files, data={"team_name": team, "opponent": "Sète"}).json()
        # fichiers séparés : période demandée comme pour « Caen Q1.csv » (P1-1092 : jamais lue seule sur un nom de fichier)
        assert pre["equipe_a_preciser"] == [] and len(pre["periode_a_preciser"]) == 8, pre
        periods = [f"{name}={name.split('Q')[-1][0]}" for _, (name, _, _) in files]
        r = client.post("/stats/import/new", files=files, data={"team_name": team if us != "Caen" else "Caen",
                                                               "category": "Women", "opponent": "Sète",
                                                               "periodes_fichiers": periods},
                        follow_redirects=False)
        assert r.status_code == 303, r.text
        mid = int(r.headers["location"].split("/")[2])
        text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", client.get(f"/matches/{mid}/analysis/result").text))
        assert "6 – 2" in text, (us, text[:1500])


def test_import_keyword_quarter_tabs():
    """Classeur à 8 onglets « Nous Q1 » … « Eux Q4 » : accepté sans question, comme « Caen Q1 » … (P0-953)."""
    from test_workbook_team_sheet_with_actions_p2_799 import _xlsx  # classeur minimal sans openpyxl (absent en CI)
    tabs = ([(f"Nous Q{q}", [["Numero", "Nom", "Buts", "Tirs"], [3, "Ana", q % 2 + 1, 3]]) for q in range(1, 5)]
            + [(f"Eux Q{q}", [["Numero", "Nom", "Buts", "Tirs"], [7, "Cy", q % 2, 2]]) for q in range(1, 5)])
    files = [("files", ("classeur.xlsx", _xlsx(tabs), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"))]
    client = _client()
    team = f"Caen {uuid.uuid4().hex[:6]}"
    pre = client.post("/stats/import/preview", files=files, data={"team_name": team, "opponent": "Sète"}).json()
    assert pre["equipe_a_preciser"] == [] and pre["periode_a_preciser"] == [], pre
    r = client.post("/stats/import/new", files=files, data={"team_name": team, "category": "Women", "opponent": "Sète"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/")[2])
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", client.get(f"/matches/{mid}/analysis/result").text))
    assert "6 – 2" in text, text[:1500]
