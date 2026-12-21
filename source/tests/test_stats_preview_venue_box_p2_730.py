"""P2-730 : la pré-lecture des fichiers de stats (P3-726 / P3-727) ne posait pas deux questions que l'import pose :
« Notre équipe » (colonne équipe « Home / Away » ou « Blanc / Bleu ») et l'équipe d'une FEUILLE DE TOTAUX par joueuse
sans colonne équipe (lue par `box_score.parse_files`, pas par la fusion d'actions). Aucune valeur n'est jamais choisie.
"""
import os
import uuid
from pathlib import Path

import pytest

from analytics.app_bridge import import_questions, merge_csv_files, team_aliases

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

HOME_AWAY = "periode,chrono,equipe,bonnet,type,issue\n1,7:00,Home,5,tir,but\n1,6:00,Away,3,tir,arret\n"
BOX_NO_TEAM = "bonnet,nom,buts,tirs\n5,Alice,2,4\n7,Berthe,1,3\n"
BOX_HOME = "equipe,bonnet,nom,buts,tirs\nHome,5,Alice,2,4\nAway,7,Berthe,1,3\n"
BOX_OK = "equipe,bonnet,nom,buts,tirs\nA,5,Alice,2,4\nB,7,Berthe,1,3\n"


def test_home_away_column_asks_our_team_even_without_team_names():
    assert import_questions([("ha.csv", HOME_AWAY)])["domicile"] == ["ha.csv"]
    # cohérence avec l'import : refusé sans réglage, lu avec
    assert merge_csv_files([("ha.csv", HOME_AWAY)])[1] == []
    assert len(merge_csv_files([("ha.csv", HOME_AWAY)], aliases=team_aliases("", "", "domicile"))[1]) == 2


def test_player_totals_sheets_ask_team_and_venue_like_the_import():
    found = import_questions([("x.csv", BOX_NO_TEAM), ("bh.csv", BOX_HOME), ("ok.csv", BOX_OK)],
                             team_aliases("Lyon", "Nice"), check_team=True)
    assert found == {"temps": [], "equipe": ["x.csv"], "domicile": ["bh.csv"]}
    # noms d'équipe inconnus : la question d'équipe n'est pas posée (P3-727), celle du domicile si
    assert import_questions([("x.csv", BOX_NO_TEAM), ("bh.csv", BOX_HOME)]) == {
        "temps": [], "equipe": [], "domicile": ["bh.csv"]}


def test_workbook_with_actions_and_totals_sheets_is_read_both_ways():
    openpyxl = pytest.importorskip("openpyxl")
    import io
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Actions"
    for row in (["periode", "temps", "equipe", "type", "issue"], [1, "7:00", "A", "tir", "but"]):
        ws.append(row)
    totals = wb.create_sheet("Totaux")
    for row in (["bonnet", "nom", "buts", "tirs"], [5, "Alice", 2, 4]):
        totals.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    found = import_questions([("m.xlsx", buf.getvalue())], team_aliases("Lyon", "Nice"), check_team=True)
    assert found == {"temps": ["m.xlsx"], "equipe": ["m.xlsx"], "domicile": []}


def test_route_reports_venue_question_and_reads_the_declared_venue():
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "P", "email": f"p2730-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    files = [("files", ("ha.csv", HOME_AWAY.encode(), "text/csv"))]
    assert client.post("/stats/import/preview", files=files).json()["domicile_a_preciser"] == ["ha.csv"]
    assert client.post("/stats/import/preview", files=files,
                       data={"notre_equipe": "domicile"}).json()["domicile_a_preciser"] == []
    # identifiant de match hors plage : introuvable, pas une erreur 500
    assert client.post("/stats/import/preview", files=files, data={"match_id": str(2 ** 70)}).status_code == 404


def test_form_script_asks_the_our_team_setting():
    js = (Path(__file__).resolve().parents[1] / "static" / "stats-swap-files.js").read_text(encoding="utf-8")
    assert "domicile_a_preciser" in js and "field: 'notre_equipe'" in js
