"""P1-1214 : feuille par joueuse + tableau d'équipes importés ensemble avec des totaux différents (tirs 13 sur la feuille,
15 dans le tableau) : les points clés (feuille, 6/13) et le comparatif du tableau (6/15) se contredisaient sans un mot, et
« Aucune incohérence détectée ». Écart dit « à vérifier » partout ; rien n'est corrigé."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics import team_sheet

SHEET = "Equipe;Numero;Nom;Buts;Tirs;Arrets\n{t};3;Ana;4;8;\n{t};5;Bea;2;5;\n{t};1;Zoe;0;0;9\nSète;7;Cy;3;9;\nSète;1;Lou;0;0;6\n"


def _import(files):
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p11214-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Caen {uuid.uuid4().hex[:6]}"
    r = client.post("/stats/import/new", files=[("files", (n, c.format(t=team).encode(), "text/csv")) for n, c in files],
                    data={"team_name": team, "category": "Women", "opponent": "Sète"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return client, team, int(r.headers["location"].split("/")[2])


def _text(html):
    html = re.sub(r"(?s)<(style|script)[^>]*>.*?</\1>", "", html)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).replace("&#x27;", "'")


def test_box_gaps_pure():
    sheet = {"A": {"buts": 7, "tirs": 15, "exclusions": 5}, "B": {"buts": 2, "tirs": 9}}
    rows = [{"equipe": "A", "buts": 4, "tirs": 8}, {"equipe": "A", "buts": 2, "tirs": 5, "exclusions": 2},
            {"equipe": "B", "buts": 3, "tirs": 9}]
    gaps = team_sheet.box_gaps(sheet, rows, {"A": "Caen", "B": "Sète"})
    # tirs A différents ; buts A : tableau plus grand (buts sans joueuse, déjà dit) ; exclusions A : colonne partielle -> non comparée ;
    # buts B : tableau plus PETIT que la feuille -> signalé ; tirs B égaux.
    assert gaps == ["Buts : Sète 2 dans le tableau, 3 sur la feuille par joueuse",
                    "Tirs : Caen 15 dans le tableau, 13 sur la feuille par joueuse"], gaps
    assert team_sheet.box_gaps(None, rows) == [] and team_sheet.box_gaps(sheet, []) == []


def test_gaps_said_in_key_points_comparison_coherence_and_team_section():
    client, team, mid = _import([("feuille.csv", SHEET), ("bilan.csv", "Statistique;{t};Sète\nButs;6;3\nTirs;15;9\nExclusions;5;6\n")])
    t = _text(client.get(f"/matches/{mid}/statistiques").text)
    gap = f"Tirs : {team} 15 dans le tableau, 13 sur la feuille par joueuse"
    assert ("Feuille par joueuse et tableau d'équipes importés ne concordent pas (à vérifier, rien n'est corrigé ; points ci-dessus "
            f"d'après la feuille) — {gap}.") in t, t
    assert f"Écarts avec la feuille par joueuse, à vérifier (rien n'est corrigé ; comparatif ci-dessous d'après la feuille) : {gap}." in t
    assert f"Contrôles de cohérence Feuille par joueuse et tableau d'équipes importés : {gap} (à vérifier" in t
    assert f"À vérifier : {gap}" in t
    assert "Sète 9 dans le tableau" not in t  # tirs égaux : pas d'écart inventé
    rep = _text(client.get(f"/matches/{mid}/analysis/report.html").text)
    assert f"À vérifier : {gap}" in rep, rep


def test_matching_imports_say_nothing():
    client, team, mid = _import([("feuille.csv", SHEET), ("bilan.csv", "Statistique;{t};Sète\nButs;6;3\nTirs;13;9\nExclusions;5;6\n")])
    t = _text(client.get(f"/matches/{mid}/statistiques").text)
    assert "ne concordent pas" not in t and "Écarts avec la feuille par joueuse" not in t and 'coherenceImports' not in t
    assert "dans le tableau," not in t


def test_analysis_page_says_gaps():
    client, team, mid = _import([("feuille.csv", SHEET), ("bilan.csv", "Statistique;{t};Sète\nButs;6;3\nTirs;15;9\n")])
    t = _text(client.get(f"/matches/{mid}/analysis/result").text)
    assert ("Tableau de totaux par équipe importé aussi, différent de la feuille par joueuse (à vérifier, rien n’est corrigé) : "
            f"Tirs : {team} 15 dans le tableau, 13 sur la feuille par joueuse.") in t, t
    client, team, mid = _import([("feuille.csv", SHEET), ("bilan.csv", "Statistique;{t};Sète\nButs;6;3\nTirs;13;9\n")])
    assert "différent de la feuille par joueuse" not in _text(client.get(f"/matches/{mid}/analysis/result").text)
