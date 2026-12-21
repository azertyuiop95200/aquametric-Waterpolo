"""P2-732 : feuilles de totaux PAR JOUEUSE d'une période chacune, importées sans période déclarée : l'import ignore les
lignes qui se contredisent (« déjà présente … avec des valeurs différentes ») ; la pré-lecture le signale avant l'envoi
(``periode_a_preciser``), sans rien additionner ni choisir."""
import os
import uuid

import pytest

from analytics.app_bridge import box_sheets_needing_period

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

P1 = "equipe,bonnet,nom,buts,tirs\nA,5,Alice,2,4\nB,7,Berthe,1,3\n"
P2 = "equipe,bonnet,nom,buts,tirs\nA,5,Alice,1,2\nB,7,Berthe,0,1\n"
EXCL = "equipe,bonnet,nom,exclusions\nA,5,Alice,1\nB,7,Berthe,2\n"


def test_contradicting_player_sheets_ask_their_period():
    assert box_sheets_needing_period([("p1.csv", P1), ("p2.csv", P2)]) == ["p1.csv", "p2.csv"]
    # colonnes complémentaires (buts d'un côté, exclusions de l'autre) : réunies par l'import, aucune question
    assert box_sheets_needing_period([("p1.csv", P1), ("x.csv", EXCL)]) == []
    # même feuille deux fois (valeurs égales) : aucune question
    assert box_sheets_needing_period([("a.csv", P1), ("b.csv", P1)]) == []
    # une période déclarée : un seul fichier non déclaré, plus de contradiction
    assert box_sheets_needing_period([("p1.csv", P1), ("p2.csv", P2)], declared={"p1.csv": 1}) == []
    assert box_sheets_needing_period([("p1.csv", P1)]) == []


def test_route_reports_player_sheet_period_question():
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "P", "email": f"p2732-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    files = [("files", (n, t.encode(), "text/csv")) for n, t in (("p1.csv", P1), ("p2.csv", P2))]
    assert client.post("/stats/import/preview", files=files).json()["periode_a_preciser"] == ["p1.csv", "p2.csv"]
    declared = client.post("/stats/import/preview", files=files,
                           data={"periodes_fichiers": ["p1.csv=1", "p2.csv=2"]}).json()
    assert declared["periode_a_preciser"] == []
