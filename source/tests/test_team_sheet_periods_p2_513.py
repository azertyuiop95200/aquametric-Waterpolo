"""P2-513 : tableaux de totaux par équipe PAR PÉRIODE (un fichier par période, scores partiels). Avant : refusés
(« scores différents »). Maintenant additionnés seulement si la période de chaque fichier est DÉCLARÉE et que P1 à P4
sont toutes présentes ; une période absente n'est jamais comptée zéro ; un indicateur absent d'une période n'est pas
additionné (dit « non lu »)."""
import os
import uuid

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

P = {1: "Statistique;Rouen;Nice\nButs;2;1\nTirs;6;5\nExclusions;1;2\n",
     2: "Statistique;Rouen;Nice\nButs;3;2\nTirs;7;4\nExclusions;2;1\n",
     3: "Statistique;Rouen;Nice\nButs;1;2\nTirs;5;6\n",
     4: "Statistique;Rouen;Nice\nButs;3;2\nTirs;8;5\nExclusions;0;1\n"}


def _read(t):
    from analytics.app_bridge import team_aliases
    from analytics.team_sheet import read_team_sheet
    return read_team_sheet(t, team_aliases("Rouen", "Nice"))


def test_sum_periods_pure():
    from analytics.team_sheet import parse_declared_periods, sum_periods
    out, why = sum_periods([(f"p{p}.csv", p, _read(t)) for p, t in P.items()])
    assert why is None
    assert out["A"]["buts"] == 9 and out["B"]["buts"] == 7
    assert out["A"]["tirs"] == 26 and out["B"]["tirs"] == 20
    assert out["periodes"][2] == {"A": 3, "B": 2} and out["periodes"][3] == {"A": 1, "B": 2}
    assert "exclusions" not in out["A"]  # absent de P3 : jamais compté zéro
    assert any("absent de P3" in u for u in out["non_lus"])
    # période manquante : refus, rien additionné
    out, why = sum_periods([(f"p{p}.csv", p, _read(P[p])) for p in (1, 2, 4)])
    assert out is None and "P3" in why and "zéro" in why
    # tableau déclaré P1 mais qui détaille P2 : contredit
    out, why = sum_periods([("x.csv", 1, _read("Statistique;Rouen;Nice\nButs;5;3\nQ1;2;1\nQ2;3;2\n"))])
    assert out is None and "P2" in why
    assert parse_declared_periods(["", "a.csv=1", "b.csv=4"]) == {"a.csv": 1, "b.csv": 4}
    with pytest.raises(ValueError):
        parse_declared_periods(["a.csv=9"])


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2513-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _new(client, files, periods):
    return client.post("/stats/import/new", files=[("files", (n, t.encode(), "text/csv")) for n, t in files],
                       data={"team_name": "Rouen", "category": "Women", "opponent": "Nice",
                             "periodes_fichiers": periods}, follow_redirects=False)


def test_declared_period_sheets_imported_and_summed():
    client = _client()
    files = [(f"p{p}.csv", t) for p, t in P.items()]
    r = _new(client, files, [f"p{p}.csv={p}" for p in P] + [""])
    assert r.status_code == 303, r.text
    html = client.get(r.headers["location"]).text
    assert 'id="tableauEquipes"' in html and "P2 3 – 2" in html and "P3 1 – 2" in html
    match_id = int(r.headers["location"].split("/")[2])
    assert client.get(f"/matches/{match_id}/statistiques.csv").text.count("\n") <= 1  # aucune action fabriquée
    r = client.get(f"/matches/{match_id}/tableau_equipes.csv")
    assert r.status_code == 200 and "26" in r.text  # tirs de Rouen additionnés sur les 4 périodes


def test_period_sheets_refusals():
    client = _client()
    # sans déclaration : toujours refusé (scores différents), avec la piste de déclarer la période
    r = _new(client, [("p1.csv", P[1]), ("p2.csv", P[2])], [])
    assert r.status_code == 400 and "scores différents" in r.text and "période" in r.text
    # P3 / P4 manquantes : refus, aucun match créé
    r = _new(client, [("p1.csv", P[1]), ("p2.csv", P[2])], ["p1.csv=1", "p2.csv=2"])
    assert r.status_code == 400 and "manquante" in r.text
    # période déclarée pour un fichier absent
    r = _new(client, [("p1.csv", P[1])], ["autre.csv=1"])
    assert r.status_code == 400 and "absent" in r.text
    # période déclarée pour un fichier d'actions
    r = _new(client, [("actions.csv", "periode,temps,equipe,action,joueur\n1,7:00,A,but,7\n")], ["actions.csv=1"])
    assert r.status_code == 400 and "tableaux de totaux par équipe" in r.text
    # tableaux de période + tableau du match complet au même score : réunis ; score différent : refusé
    files = [(f"p{p}.csv", t) for p, t in P.items()]
    decl = [f"p{p}.csv={p}" for p in P]
    r = _new(client, files + [("match.csv", "Statistique;Rouen;Nice\nButs;9;7\nTirs;26;20\n")], decl)
    assert r.status_code == 303, r.text
    r = _new(client, files + [("match.csv", "Statistique;Rouen;Nice\nButs;10;7\n")], decl)
    assert r.status_code == 400 and "scores différents" in r.text
