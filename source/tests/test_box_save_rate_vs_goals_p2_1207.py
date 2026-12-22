"""P2-1207 : feuille de totaux par joueuse seule — % d'arrêts dans les points clés (avant : absent), et, quand la feuille
donne les arrêts mais pas les buts encaissés, calculé sur les buts de l'adversaire (comme le tableau d'équipes, P2-1199)."""
from analytics import box_score

NAMES = {'A': 'Caen', 'B': 'Sète'}


def _rows(with_conceded):
    rows = [{'equipe': 'A', 'joueur': '3', 'buts': 4, 'tirs': 8}, {'equipe': 'A', 'joueur': '5', 'buts': 2, 'tirs': 5},
            {'equipe': 'A', 'joueur': '1', 'buts': 0, 'arrets': 9},
            {'equipe': 'B', 'joueur': '7', 'buts': 3, 'tirs': 9}, {'equipe': 'B', 'joueur': '1', 'buts': 0, 'arrets': 6}]
    if with_conceded:
        rows[2]['buts_encaisses'] = 3
        rows[4]['buts_encaisses'] = 6
    return rows


def test_key_points_give_save_rate_with_conceded_goals():
    pts = ' '.join(box_score.key_points(_rows(True), NAMES))
    assert 'Arrêts % (arrêts / (arrêts + buts encaissés par les gardiennes)) : Caen 75 % (9/12), Sète 50 % (6/12).' in pts
    assert "buts de l'adversaire" not in pts


def test_key_points_fall_back_on_opponent_goals():
    rows = _rows(False)
    pts = ' '.join(box_score.key_points(rows, NAMES))
    # Caen : 9 arrêts, 3 buts de Sète -> 9/12 ; Sète : 6 arrêts, 6 buts de Caen -> 6/12.
    assert "Arrêts % (arrêts / (arrêts + buts de l'adversaire), buts encaissés absents de la feuille) : Caen 75 % (9/12), Sète 50 % (6/12)." in pts
    html = box_score.comparison_html(rows, NAMES)
    assert "Arrêts % (arrêts / (arrêts + buts de l&#x27;adversaire))" in html or "Arrêts % (arrêts / (arrêts + buts de l'adversaire))" in html
    assert "Arrêts % (arrêts / (arrêts + buts de l'adversaire)),75,50" in box_score.teams_csv(rows, NAMES).replace('"', '').replace(';', ',')


def test_never_guessed_when_opponent_goals_incomplete():
    rows = _rows(False)
    rows.append({'equipe': 'B', 'joueur': '9', 'tirs': 2})  # ligne adverse sans buts : total partiel
    pts = ' '.join(box_score.key_points(rows, NAMES))
    assert 'Caen 75 %' not in pts and 'Arrêts %' in pts  # Sète garde son % (buts de Caen complets)
    assert box_score.save_rate_vs_goals(rows, 'A') is None
    assert box_score.save_rate_vs_goals(rows, 'B') == (50, 6, 12)


def test_goals_without_player_from_team_sheet_count_as_conceded():
    """Feuille par joueuse (Caen 6 buts) + tableau d'équipes du même import (Caen 7 : un but sans joueuse) : le % d'arrêts
    de Sète compte les 7 buts encaissés (6/13), pas la seule somme des lignes."""
    import os, re, uuid
    os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21207-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Caen {uuid.uuid4().hex[:6]}"
    files = [("feuille.csv", f"Equipe;Numero;Nom;Buts;Tirs;Arrets\n{team};3;Ana;4;8;\n{team};5;Bea;2;5;\n{team};1;Zoe;0;0;9\n"
                             "Sète;7;Cy;3;9;\nSète;1;Lou;0;0;6\n"),
             ("bilan.csv", f"Statistique;{team};Sète\nButs;7;3\nTirs;14;9\nArrêts;9;6\n")]
    r = client.post("/stats/import/new", files=[("files", (n, c.encode(), "text/csv")) for n, c in files],
                    data={"team_name": team, "category": "Women", "opponent": "Sète"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/")[2])
    t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", client.get(f"/matches/{mid}/statistiques").text)).replace("&#x27;", "'")
    assert f"buts encaissés absents de la feuille) : {team} 75 % (9/12), Sète 46 % (6/13)." in t, t
    assert ",75,46" in client.get(f"/matches/{mid}/feuille_equipes.csv").text.replace(";", ",")
