"""P2-731 : la pré-lecture des fichiers de stats (P3-726…P2-730) ne disait rien des tableaux de totaux PAR ÉQUIPE aux
scores différents (un par période) : l'import les refusait (« déclarer la période de chaque fichier ») après l'envoi.
La pré-lecture le signale (``periode_a_preciser``) ; une période déclarée par fichier lève la question ; rien n'est choisi.
"""
import os
import uuid
from pathlib import Path

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

P1 = "Equipe,Buts,Tirs\nA,2,5\nB,1,4\n"
P2 = "Equipe,Buts,Tirs\nA,1,3\nB,0,2\n"
FULL = "Equipe,Buts,Tirs\nA,3,8\nB,1,6\n"
ACTIONS = "periode,temps,equipe,type,issue\n1,7:00,A,tir,but\n"


def _client():
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "P", "email": f"p2731-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _files(*pairs):
    return [("files", (n, t.encode(), "text/csv")) for n, t in pairs]


def test_team_sheets_with_different_scores_ask_their_period():
    client = _client()
    res = client.post("/stats/import/preview", files=_files(("q1.csv", P1), ("q2.csv", P2))).json()
    assert res["periode_a_preciser"] == ["q1.csv", "q2.csv"]
    # même score (récapitulatif + tableur de l'appli) : réunis par l'import, aucune question
    same = client.post("/stats/import/preview", files=_files(("a.csv", FULL), ("b.csv", FULL))).json()
    assert same["periode_a_preciser"] == []
    # périodes déclarées : question levée
    declared = client.post("/stats/import/preview", files=_files(("q1.csv", P1), ("q2.csv", P2)),
                           data={"periodes_fichiers": ["q1.csv=1", "q2.csv=2"]}).json()
    assert declared["periode_a_preciser"] == []
    # P2-798 : un fichier d'actions parmi eux : l'import lit aussi les tableaux d'équipes posés à côté (P2-794) et
    # accepte leur période déclarée -> même question (avant P2-798 : jamais posée, refus seulement après l'envoi)
    mixed = client.post("/stats/import/preview", files=_files(("q1.csv", P1), ("q2.csv", P2), ("act.csv", ACTIONS)))
    assert mixed.json()["periode_a_preciser"] == ["q1.csv", "q2.csv"]
    # un seul tableau à côté des actions : aucune question
    one = client.post("/stats/import/preview", files=_files(("q1.csv", P1), ("act.csv", ACTIONS)))
    assert one.json()["periode_a_preciser"] == []


def test_preview_matches_the_import_refusal_and_acceptance():
    client = _client()
    base = {"team_name": "Lyon", "opponent": "Nice", "category": "Women"}
    r = client.post("/stats/import/new", data=base, files=_files(("q1.csv", P1), ("q2.csv", P2)), follow_redirects=False)
    assert r.status_code == 400 and "déclarer la période de chaque fichier" in r.text
    # match créé depuis un tableau du match complet : la pré-lecture d'un import sur ce match pose la même question
    ok = client.post("/stats/import/new", data=base, files=_files(("full.csv", FULL)), follow_redirects=False)
    assert ok.status_code == 303
    match_id = ok.headers["location"].split("/")[2]
    res = client.post("/stats/import/preview", files=_files(("q1.csv", P1), ("q2.csv", P2)),
                      data={"match_id": match_id}).json()
    assert res["periode_a_preciser"] == ["q1.csv", "q2.csv"]


def test_form_script_shows_the_period_question_and_sends_declared_periods():
    js = (Path(__file__).resolve().parents[1] / "static" / "stats-swap-files.js").read_text(encoding="utf-8")
    assert "periode_a_preciser" in js
    assert "data.append('periodes_fichiers'" in js
    assert "period-preview" in js


def test_partly_declared_periods_keep_asking_the_undeclared_files():
    client = _client()
    files = _files(("q1.csv", P1), ("q2.csv", P2))
    # q1 déclaré P1 seul : l'import refuserait encore (P2–P4 manquantes) -> q2 reste à préciser
    res = client.post("/stats/import/preview", files=files, data={"periodes_fichiers": ["q1.csv=1"]}).json()
    assert res["periode_a_preciser"] == ["q2.csv"]
