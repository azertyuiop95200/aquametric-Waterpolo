"""P2-1213 : feuille par joueuse + tableau d'équipes importés ensemble : les indicateurs donnés par le seul tableau
(ex. exclusions) n'étaient rappelés dans aucune section (seules les sommes de la feuille l'étaient, P2-1205)."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def _stats(files):
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21213-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Caen {uuid.uuid4().hex[:6]}"
    r = client.post("/stats/import/new", files=[("files", (n, c.format(t=team).encode(), "text/csv")) for n, c in files],
                    data={"team_name": team, "category": "Women", "opponent": "Sète"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    html = client.get(f"/matches/{int(r.headers['location'].split('/')[2])}/statistiques").text
    sec = html[html.index('<section id="defense">'):]
    sec = sec[:sec.index("</section>")]
    return team, sec, re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", sec)).replace("&#x27;", "'")


SHEET = "Equipe;Numero;Nom;Buts;Tirs;Arrets\n{t};3;Ana;4;8;\n{t};1;Zoe;0;0;9\nSète;7;Cy;3;9;\nSète;1;Lou;0;0;6\n"


def test_team_sheet_only_indicators_recalled_next_to_player_sums():
    team, sec, t = _stats([("feuille.csv", SHEET), ("bilan.csv", "Statistique;{t};Sète\nButs;4;3\nExclusions;5;6\nArrêts;9;6\n")])
    assert 'id="defenseTableau"' in sec and 'id="defenseTableauEquipes"' in sec
    assert f"Arrêts gardienne : {team} 9, Sète 6." in t
    assert (f"Tableau d'équipes importé aussi, indicateurs absents de la feuille par joueuse (tel qu'importé, sans chronologie "
            f"ni joueuses ; « – » : absent, jamais zéro) — Exclusions commises : {team} 5, Sète 6.") in t, t
    assert t.count("Le contenu ci-dessous ne compte que les actions codées.") == 1
    assert "Arrêts gardienne" not in t[t.index("Tableau d'équipes importé aussi"):t.index("Exclusions commises")]


def test_player_sheet_alone_unchanged():
    _, sec, t = _stats([("feuille.csv", SHEET)])
    assert 'id="defenseTableau"' in sec and 'id="defenseTableauEquipes"' not in sec
    assert t.count("Le contenu ci-dessous ne compte que les actions codées.") == 1
