"""P2-1199 : match dont la seule donnée est un tableau de totaux par équipe — la section « Comparatif des équipes »
n'affichait que des « – » (non codé) alors que le tableau donne buts, tirs, arrêts. Le comparatif du tableau y est repris
(tel qu'importé, comme la feuille de totaux par joueuse, P2-261) ; jamais quand des actions sont codées."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def _text(h):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h))


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21199-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _import(client, team, files):
    r = client.post("/stats/import/new", files=[("files", (n, c.encode(), "text/csv")) for n, c in files],
                    data={"team_name": team, "category": "Women", "opponent": "Sète"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].split("/")[2])


def test_comparatif_uses_team_sheet_when_alone():
    client = _client()
    team = f"Caen {uuid.uuid4().hex[:6]}"
    mid = _import(client, team, [("bilan.csv", f"Statistique;Sète;{team}\nButs;9;11\nTirs;25;30\nArrêts;9;6\n")])
    html = client.get(f"/matches/{mid}/statistiques").text
    sec = html[html.index('<section id="comparatif">'):]
    sec = sec[:sec.index("</section>")]
    assert 'id="cmpComparatifTableau"' in sec
    t = _text(sec)
    assert "D'après le tableau de totaux par équipe importé" in t.replace("&#x27;", "'")
    assert re.search(r"11 Buts 9 30 Tirs 25", t)
    assert html.count('id="cmpTableauEquipes"') == 1  # section de fin inchangée, pas d'identifiant en double


def test_comparatif_not_mixed_with_coding():
    client = _client()
    team = f"Caen {uuid.uuid4().hex[:6]}"
    coded = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,3,tir,but\n2,6:00,B,4,tir,but\n"
    mid = _import(client, team, [("m.csv", coded), ("bilan.csv", f"Statistique;{team};Sète\nButs;1;1\nTirs;3;4\n")])
    html = client.get(f"/matches/{mid}/statistiques").text
    assert 'id="cmpTableauEquipes"' in html  # tableau bien importé avec le codage
    assert 'id="cmpComparatifTableau"' not in html


def test_key_points_from_team_sheet_alone():
    client = _client()
    team = f"Caen {uuid.uuid4().hex[:6]}"
    mid = _import(client, team, [("bilan.csv", f"Statistique;Sète;{team}\nButs;9;11\nTirs;25;30\nArrêts;9;6\n")])
    t = _text(client.get(f"/matches/{mid}/statistiques").text).replace("&#x27;", "'")
    assert "Pas assez de données codées" not in t
    assert f"Réussite au tir : {team} 37 % (11/30), Sète 36 % (9/25)." in t
    # arrêts / (arrêts + buts adverses) : 6 / (6 + 9), 9 / (9 + 11)
    assert f"Arrêts % (arrêts / (arrêts + buts encaissés)) : {team} 40 % (6/15), Sète 45 % (9/20). (Tableau d'équipes importé" in t


def test_key_points_absent_values_not_invented():
    from analytics.team_sheet import key_points
    sheet = {"A": {"buts": 3}, "B": {"buts": 5, "tirs": 4}}  # tirs < buts : incohérent, rien n'est calculé
    assert key_points(sheet, {"A": "A", "B": "B"}) == []


def test_period_scores_in_dynamique_p2_1200():
    client = _client()
    team = f"Caen {uuid.uuid4().hex[:6]}"
    mid = _import(client, team, [("bilan.csv", f"Statistique;Sète;{team}\nButs;9;11\nP1;2;3\nP2;3;2\nP3;2;3\nP4;2;3\n")])
    html = client.get(f"/matches/{mid}/statistiques").text
    sec = html[html.index('<section id="periodes">'):]
    t = _text(sec[:sec.index("</section>")]).replace("&#x27;", "'")
    assert f"Score par période ({team} – Sète) : P1 3 – 2 · P2 2 – 3 · P3 3 – 2 · P4 3 – 2 (tableau d'équipes importé" in t
