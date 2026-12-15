"""P2-519 : feuilles de totaux PAR JOUEUSE par période : option DÉCLARÉE « joueuse absente d'une feuille de période =
n'a pas joué » (case à cocher, jamais par défaut). Cochée : la joueuse absente compte 0 pour les colonnes que la feuille
de cette période donne, et c'est dit ; une case vide ou une colonne absente de la feuille restent non additionnées."""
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


def test_absent_counted_zero_only_when_declared():
    from analytics.box_score import sum_periods
    declared = [(f"p{p}.csv", p, t) for p, t in P.items()]
    rows, _, unread = sum_periods(declared, _aliases())
    b3 = next(r for r in rows if r["equipe"] == "B")
    assert "buts" not in b3 and "fautes_perso_p3" not in b3  # par défaut : jamais de zéro supposé
    rows, errors, unread = sum_periods(declared, _aliases(), absent_is_zero=True)
    assert errors == []
    b3 = next(r for r in rows if r["equipe"] == "B")
    assert (b3["buts"], b3["tirs"], b3["fautes_perso"]) == (3, 5, 2)
    assert [b3[f"fautes_perso_p{p}"] for p in (1, 2, 3, 4)] == [0, 1, 0, 1]
    assert any("comptée 0" in u and "P3" in u and "Martin" in u for u in unread)
    a7 = next(r for r in rows if r["equipe"] == "A")
    assert (a7["buts"], a7["tirs"]) == (4, 7) and not any("Dupont" in u for u in unread)


def test_absent_zero_never_fills_missing_column_or_empty_cell():
    from analytics.box_score import sum_periods
    p3 = "equipe,bonnet,nom,buts\nA,7,Dupont,2\n"  # la feuille P3 ne donne pas les tirs
    p4 = H + "A,7,Dupont,1,,0\nB,3,Martin,1,1,1\n"  # tirs de Dupont : case vide en P4
    declared = [("p1.csv", 1, P[1]), ("p2.csv", 2, P[2]), ("p3.csv", 3, p3), ("p4.csv", 4, p4)]
    rows, _, unread = sum_periods(declared, _aliases(), absent_is_zero=True)
    b3 = next(r for r in rows if r["equipe"] == "B")
    assert b3["buts"] == 3 and "tirs" not in b3  # colonne tirs absente de la feuille P3 : non additionnée
    assert "fautes_perso_p3" not in b3  # la feuille P3 ne donne pas les fautes
    a7 = next(r for r in rows if r["equipe"] == "A")
    assert "tirs" not in a7  # case vide : jamais 0
    assert any("Martin" in u and "non additionné" in u for u in unread)


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2519-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def test_route_option_declared():
    client = _client()
    files = [("files", (f"p{p}.csv", t.encode(), "text/csv")) for p, t in P.items()]
    base = {"team_name": "Rouen", "category": "Women", "opponent": "Nice",
            "periodes_fichiers": [f"p{p}.csv={p}" for p in P]}
    r = client.post("/stats/import/new", files=files, data={**base, "periodes_absentes_zero": "1"},
                    follow_redirects=False, headers={"accept": "application/json"})
    assert r.status_code == 200, r.text
    assert any("comptée 0" in w for w in r.json()["points_a_verifier_feuille"])
    r = client.post("/stats/import/new", files=files, data={**base, "periodes_absentes_zero": "peut-être"},
                    follow_redirects=False, headers={"accept": "application/json"})
    assert r.status_code == 400 and "absente" in r.text
