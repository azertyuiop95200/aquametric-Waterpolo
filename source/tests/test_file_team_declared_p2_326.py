"""P2-326 : un fichier de stats d'une seule équipe, sans colonne equipe ni titre / nom de fichier qui la nomme
(« feuille.xlsx », « export.csv »), était refusé : il fallait renommer le fichier. L'utilisateur peut maintenant
DÉCLARER à l'import l'équipe de ces fichiers (notre équipe = A, adversaire = B). Sans déclaration, le refus reste
(rien n'est deviné) ; une colonne equipe ou un nom de fichier explicite priment ; jamais appliqué à deux tableaux
côte à côte."""
import os
import uuid

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics import box_score  # noqa: E402
from analytics.app_bridge import merge_csv_files, normalize_file_team, team_aliases  # noqa: E402

BOX = "bonnet,nom,buts,tirs\n3,Alice,2,4\n5,Léa,1,3\n"
EVENTS = "periode,chrono,joueur,type,issue\n1,7:00,4,tir,but\n2,5:00,7,tir,arrete\n"


def test_normalize_file_team():
    assert normalize_file_team("") is None and normalize_file_team(None) is None
    assert normalize_file_team(" a ") == "A" and normalize_file_team("B") == "B"
    with pytest.raises(ValueError):
        normalize_file_team("C")


def test_events_without_team_column_use_declared_team_only():
    _, parsed, errors, _ = merge_csv_files([("export.csv", EVENTS)])
    assert not parsed and "equipe" in errors[0] and "choisir à l'import" in errors[0]
    _, parsed, errors, _ = merge_csv_files([("export.csv", EVENTS)], file_team="B")
    assert not errors and [e["equipe"] for e in parsed] == ["B", "B"]


def test_file_name_and_team_column_win_over_declared_team():
    aliases = team_aliases("Rouen", "Nice")
    with_col = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,4,tir,but\n"
    _, parsed, errors, _ = merge_csv_files([("Nice.csv", EVENTS), ("x.csv", with_col)], aliases=aliases, file_team="A")
    assert not errors and sorted(e["equipe"] for e in parsed) == ["A", "B", "B"]


def test_box_score_declared_team_but_never_for_side_by_side_tables():
    rows, errors = box_score.parse_files([("feuille.csv", BOX)])
    assert not rows and "choisir l'équipe de ces fichiers" in errors[0]
    rows, errors = box_score.parse_files([("feuille.csv", BOX)], file_team="A")
    assert not errors and {r["equipe"] for r in rows} == {"A"} and sum(r["buts"] for r in rows) == 3
    side = "bonnet,nom,buts,,bonnet,nom,buts\n3,Alice,2,,4,Rivale,1\n"
    rows, errors = box_score.parse_files([("cote.csv", side)], file_team="A")
    assert not rows and errors and all("équipe inconnue" in e for e in errors)


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2326-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _new(client, files, **extra):
    data = {"team_name": "Rouen", "category": "Women", "opponent": "Nice", **extra}
    return client.post("/stats/import/new", files=[("files", (n, x.encode(), "text/csv")) for n, x in files],
                       data=data, follow_redirects=False)


def test_new_match_from_single_team_sheet_with_declared_team():
    client = _client()
    assert _new(client, [("feuille.csv", BOX)]).status_code == 400  # non déclarée : refus, rien de deviné
    assert _new(client, [("feuille.csv", BOX)], equipe_fichiers="Z").status_code == 400
    r = _new(client, [("feuille.csv", BOX)], equipe_fichiers="A")
    assert r.status_code == 303, r.text
    html = client.get(r.headers["location"]).text
    assert "Alice" in html and "Rouen" in html


def test_coding_import_events_with_declared_opponent():
    client = _client()
    r = _new(client, [("Rouen.csv", "periode,chrono,joueur,type,issue\n1,6:00,9,tir,but\n")])
    assert r.status_code == 303, r.text
    match_id = r.headers["location"].split("/")[2]
    r = client.post(f"/matches/{match_id}/codage/import", files=[("files", ("export.csv", EVENTS.encode(), "text/csv"))],
                    data={"mode": "ajouter", "equipe_fichiers": "B"}, headers={"accept": "application/json"})
    assert r.status_code == 200, r.text
    assert r.json()["evenements"] == 3
    html = client.get(f"/matches/{match_id}/statistiques").text
    assert "1 – 1" in html  # 1 but de Rouen (fichier nommé) + 1 but de Nice (équipe déclarée)
