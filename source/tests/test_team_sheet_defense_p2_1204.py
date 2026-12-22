"""P2-1204 : match à tableau d'équipes seul — « Défense et gardiennes » n'affichait que des « – » alors que le tableau
importé donne arrêts et exclusions. Ils sont rappelés en tête de section (tel qu'importé, « – » = absent) ; jamais avec
un codage, jamais quand le tableau n'en donne aucun."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def _defense(files):
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21204-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Caen {uuid.uuid4().hex[:6]}"
    r = client.post("/stats/import/new", files=[("files", (n, c.format(t=team).encode(), "text/csv")) for n, c in files],
                    data={"team_name": team, "category": "Women", "opponent": "Sète"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    html = client.get(f"/matches/{int(r.headers['location'].split('/')[2])}/statistiques").text
    sec = html[html.index('<section id="defense">'):]
    sec = sec[:sec.index("</section>")]
    return team, sec, re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", sec)).replace("&#x27;", "'")


def test_defense_stats_from_team_sheet_alone():
    team, sec, t = _defense([("bilan.csv", "Statistique;Sète;{t}\nButs;9;11\nArrêts;9;6\nExclusions;4;\n")])
    assert 'id="defenseTableau"' in sec
    assert (f"Tableau d'équipes importé (tel qu'importé, sans chronologie ni joueuses ; « – » : absent, jamais zéro) — "
            f"Arrêts gardienne : {team} 6, Sète 9 · Exclusions commises : {team} –, Sète 4. Le contenu ci-dessous") in t, t


def test_no_note_without_defensive_stats_or_with_coding():
    _, sec, _ = _defense([("bilan.csv", "Statistique;Sète;{t}\nButs;9;11\nTirs;20;25\n")])
    assert 'id="defenseTableau"' not in sec
    coded = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,3,tir,but\n2,6:00,B,4,tir,arrete\n"
    _, sec, _ = _defense([("m.csv", coded), ("bilan.csv", "Statistique;{t};Sète\nButs;1;0\nArrêts;1;0\n")])
    assert 'id="defenseTableau"' not in sec


def test_shots_and_powerplay_sections_from_team_sheet_alone():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21204b-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("b.csv", "Statistique;Caen;Sète\nButs;11;9\nTirs;30;25\nButs en supériorité;3;2\n".encode(), "text/csv"))],
                    data={"team_name": "Caen", "category": "Women", "opponent": "Sète"}, follow_redirects=False)
    html = client.get(f"/matches/{int(r.headers['location'].split('/')[2])}/statistiques").text
    t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).replace("&#x27;", "'")
    assert 'id="tirsTableau"' in html and "jamais zéro) — Tirs : Caen 30, Sète 25." in t
    assert 'id="situationsTableau"' in html and "Buts en supériorité : Caen 3, Sète 2." in t
    assert 'id="passesTableau"' not in html  # aucune passe dans le tableau


def test_player_box_sheet_alone_p2_1205():
    """P2-1205 : même rappel pour une feuille de totaux par joueuse seule (sommes par équipe) + renvoi vers la feuille."""
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21205-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    box = ("Equipe;Numero;Nom;Buts;Tirs;Arrets\nCaen;1;GA;0;0;7\nCaen;3;Alice;4;8;\nSete;1;GB;0;0;5\nSete;4;Chloe;5;9;\n")
    r = client.post("/stats/import/new", files=[("files", ("box.csv", box.encode(), "text/csv"))],
                    data={"team_name": "Caen", "category": "Women", "opponent": "Sete"}, follow_redirects=False)
    html = client.get(f"/matches/{int(r.headers['location'].split('/')[2])}/statistiques").text
    t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).replace("&#x27;", "'")
    assert 'id="defenseTableau"' in html
    assert "Feuille de totaux importée (somme des lignes de joueuses, telle qu'importée, sans chronologie ; « – » : absent, jamais zéro) — Arrêts gardienne : Caen 7, Sete 5." in t
    assert "Tirs : Caen 8, Sete 9." in t
    assert 'id="joueusesFeuille"' in html
