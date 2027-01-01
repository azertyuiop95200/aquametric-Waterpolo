"""P3-1821 (sonde 622 `sonde_youtube_capture.py --feuilles mt-ecart --tableaux mt-juste`) : feuille par joueuse 2 – 1 et tableau
d'équipes importé 1 – 1 pour le même match, sans codage : la feuille est gardée (P0-926), mais l'en-tête de la page résultat
(« 2 – 1 feuille de totaux importée ») et le « Score final 2 – 1 : celui de la feuille de totaux importée » du rapport exporté
l'affirmaient sans réserve. Maintenant « à vérifier : le tableau d'équipes importé dit 1 – 1 », comme l'en-tête du rapport
statistique avec codage (P3-1771)."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

from main import app


def _pages(files):
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p31821-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Caen {uuid.uuid4().hex[:6]}"
    r = client.post("/stats/import/new", files=[("files", (n, c.format(t=team).encode(), "text/csv")) for n, c in files],
                    data={"team_name": team, "category": "Women", "opponent": "Sète"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/")[2])
    flat = lambda h: re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h)).replace("&#39;", "'").replace("&#x27;", "'")
    return (flat(client.get(f"/matches/{mid}/analysis/result").text),
            flat(client.get(f"/matches/{mid}/analysis/report.html").text))


SHEET = ("feuille.csv", "Equipe;Numero;Nom;Buts;Tirs\n{t};3;Ana;2;4\nSète;7;Cy;1;3\n")


def test_smaller_team_sheet_is_a_doubt_in_result_hero_and_report():
    res, rep = _pages([SHEET, ("bilan.csv", "Statistique;{t};Sète\nButs;1;1\n")])
    assert "feuille de totaux importée (somme des lignes de joueuses) ; à vérifier : le tableau d'équipes importé dit 1 – 1" in res, \
        res[:3000]
    assert "À vérifier : le tableau d'équipes importé dit 1 – 1." in rep, rep[-4000:]


def test_equal_team_sheet_adds_nothing():
    res, rep = _pages([SHEET, ("bilan.csv", "Statistique;{t};Sète\nButs;2;1\n")])
    assert "le tableau d'équipes importé dit" not in res and "le tableau d'équipes importé dit" not in rep


# P3-1822 : tableau d'équipes plus grand pour une équipe (buts sans joueuse), plus petit pour l'autre : le score affiché (2 – 2)
# mêle les deux fichiers ; il était donné comme « tableau d'équipes importé » alors que ce tableau dit 2 – 1.
MIXED = [("feuille.csv", "Equipe;Numero;Nom;Buts;Tirs\n{t};3;Ana;1;4\nSète;7;Cy;2;3\n"), ("bilan.csv", "Statistique;{t};Sète\nButs;2;1\n")]


def test_mixed_score_names_both_files_and_doubts_team_sheet():
    res, rep = _pages(MIXED)
    assert ("2 – 2 tableau d’équipes importé et feuille par joueuse (pour chaque équipe, le fichier qui compte le plus de buts ; "
            "feuille par joueuse : 1 – 2) ; à vérifier : le tableau d'équipes importé seul dit 2 – 1, la feuille par joueuse seule 1 – 2") in res, res[:3000]
    assert ("Score final 2 – 2 : celui du tableau de totaux par équipe importé et de la feuille par joueuse (pour chaque équipe, "
            "le fichier qui compte le plus de buts ; feuille par joueuse : 1 – 2), sans chronologie") in rep, rep[-4000:]
    assert "À vérifier : le tableau d'équipes importé seul dit 2 – 1, la feuille par joueuse seule 1 – 2." in rep


def test_stats_banner_mixed_score():
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p31822-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Caen {uuid.uuid4().hex[:6]}"
    r = client.post("/stats/import/new", files=[("files", (n, c.format(t=team).encode(), "text/csv")) for n, c in MIXED],
                    data={"team_name": team, "category": "Women", "opponent": "Sète"}, follow_redirects=False)
    mid = int(r.headers["location"].split("/")[2])
    page = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", client.get(f"/matches/{mid}/statistiques").text)).replace("&#39;", "'").replace("&#x27;", "'")
    assert (f"buts {team} 2 – 2 Sète (tableau d'équipes importé et feuille par joueuse : pour chaque équipe, le fichier qui compte "
            "le plus de buts ; à vérifier : le tableau d'équipes importé seul dit 2 – 1, la feuille par joueuse seule 1 – 2)") in page, page[:4000]
    assert f"{team} 2 – 2 feuille de totaux et tableau d'équipes Sète" in page
    assert ("Score final " + team + " 2 – 2 Sète, d'après la feuille de totaux et le tableau d'équipes importés (pour chaque équipe, "
            "le fichier qui compte le plus de buts)") in page
