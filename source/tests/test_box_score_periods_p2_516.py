"""P2-516 : feuilles de totaux PAR JOUEUSE d'une seule période (un fichier par période). Avant : refusées dès que les
valeurs différaient (« déjà présente avec des valeurs différentes »). Maintenant additionnées seulement si la période de
chaque fichier est DÉCLARÉE et que P1 à P4 sont toutes présentes ; une colonne n'est additionnée pour une joueuse que si
elle est renseignée dans toutes les périodes (jamais de zéro supposé) ; les fautes de chaque feuille deviennent les
fautes de cette période."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

H = "equipe,bonnet,nom,buts,tirs,fautes_perso\n"
P = {1: H + "A,7,Dupont,1,2,1\nB,3,Martin,0,1,0\n",
     2: H + "A,7,Dupont,0,1,0\nB,3,Martin,2,3,1\n",
     3: H + "A,7,Dupont,2,3,1\n",
     4: H + "A,7,Dupont,1,1,0\nB,3,Martin,1,1,1\n"}


def _aliases():
    from analytics.app_bridge import team_aliases
    return team_aliases("Rouen", "Nice")


def test_sum_periods_pure():
    from analytics.box_score import sum_periods
    rows, errors, unread = sum_periods([(f"p{p}.csv", p, t) for p, t in P.items()], _aliases())
    assert errors == []
    a7 = next(r for r in rows if r["equipe"] == "A")
    assert (a7["buts"], a7["tirs"], a7["fautes_perso"]) == (4, 7, 2)
    assert [a7[f"fautes_perso_p{p}"] for p in (1, 2, 3, 4)] == [1, 0, 1, 0]
    b3 = next(r for r in rows if r["equipe"] == "B")
    # absente de la feuille P3 : rien additionné (jamais compté zéro), dit ; ses fautes par période restent lues
    assert "buts" not in b3 and "tirs" not in b3 and "fautes_perso" not in b3
    assert b3["fautes_perso_p2"] == 1 and "fautes_perso_p3" not in b3
    assert any("absente de la feuille P3" in u for u in unread)


def test_sum_periods_refusals():
    from analytics.box_score import sum_periods
    rows, why, _ = sum_periods([(f"p{p}.csv", p, P[p]) for p in (1, 2, 4)], _aliases())
    assert rows is None and "P3" in why[0] and "zéro" in why[0]
    bad = "equipe,bonnet,buts,fautes_perso_p2\nA,7,1,1\n"
    rows, why, _ = sum_periods([("p1.csv", 1, bad)] + [(f"p{p}.csv", p, P[p]) for p in (2, 3, 4)], _aliases())
    assert rows is None and "autre période" in why[0]


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2516-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _new(client, files, periods):
    return client.post("/stats/import/new", files=[("files", (n, t.encode(), "text/csv")) for n, t in files],
                       data={"team_name": "Rouen", "category": "Women", "opponent": "Nice",
                             "periodes_fichiers": periods}, follow_redirects=False,
                       headers={"accept": "application/json"})


def test_declared_period_player_sheets_imported():
    client = _client()
    files = [(f"p{p}.csv", t) for p, t in P.items()]
    r = _new(client, files, [f"p{p}.csv={p}" for p in P])
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["feuille_joueuses"] == 2
    assert any("absente de la feuille P3" in w for w in data["points_a_verifier_feuille"])
    # sans déclaration : lignes aux valeurs différentes toujours ignorées et listées (aucune addition devinée)
    r = _new(client, files, [])
    assert any("valeurs différentes" in e for e in r.json()["erreurs"])
    # période manquante : refus, rien n'est additionné
    r = _new(client, files[:2], ["p1.csv=1", "p2.csv=2"])
    assert r.status_code == 400 and "manquante" in r.text
