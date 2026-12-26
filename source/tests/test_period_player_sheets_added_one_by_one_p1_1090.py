"""P1-1090 : feuilles par joueuse d'UNE période (« Q1.csv » … « Q4.csv », « MT1.csv » / « MT2.csv ») importées une par une (« Ajouter ») :
avant, jamais additionnées (chaque quart ajouté refusé « valeurs différentes »). Elles sont maintenant gardées et additionnées dès que
toutes les périodes sont là, avec le même résultat que l'import des quatre ensemble ; tant qu'une période manque, rien n'est additionné
et le bandeau du rapport le dit."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

Q = {1: 'Equipe;Bonnet;Buts;Tirs\nGranville;5;1;2\nLille;4;0;1\n', 2: 'Equipe;Bonnet;Buts;Tirs\nGranville;5;2;3\nLille;4;1;1\n',
     3: 'Equipe;Bonnet;Buts;Tirs\nGranville;5;0;1\nLille;4;1;2\n', 4: 'Equipe;Bonnet;Buts;Tirs\nGranville;5;1;1\nLille;4;0;0\n'}
MT = {1: 'Equipe;Bonnet;Buts;Tirs\nGranville;5;3;5\nLille;4;1;2\n', 2: 'Equipe;Bonnet;Buts;Tirs\nGranville;5;1;2\nLille;4;1;2\n'}
FULL = 'Equipe;Bonnet;Buts;Tirs\nGranville;5;4;7\nLille;4;2;4\n'


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p11090-{uuid.uuid4().hex[:10]}@example.com", "password": "password123"})
    return client


def _new(client):
    r = client.post("/stats/import/new", files=[("files", ("feuille.csv", FULL.encode(), "text/csv"))],
                    data={"team_name": "Granville", "category": "Women", "opponent": "Lille"}, follow_redirects=False)
    assert r.status_code == 303, r.text[:400]
    return int(r.headers["location"].split("/matches/")[1].split("/")[0])


def _import(client, mid, files, mode):
    r = client.post(f"/matches/{mid}/codage/import", data={"mode": mode},
                    files=[("files", (n, t.encode(), "text/csv")) for n, t in files], headers={"accept": "application/json"})
    assert r.status_code == 200, r.text[:400]
    return r.json()


def _box(mid):
    from db import SessionLocal
    from match_stats_models import MatchBoxScore
    from sqlalchemy import select
    from analytics import box_score
    db = SessionLocal()
    try:
        box = db.scalar(select(MatchBoxScore).where(MatchBoxScore.match_id == mid))
        return sorted((r.get("equipe"), r.get("bonnet") or r.get("joueur"), r.get("buts"), r.get("tirs")) for r in box_score.from_csv(box.csv_text))
    finally:
        db.close()


def test_quarters_added_one_by_one_equal_quarters_together():
    client = _client()
    together = _new(client)
    _import(client, together, [(f"Q{q}.csv", Q[q]) for q in Q], "remplacer")
    expected = _box(together)
    assert expected == _box(_reference(client))
    for order in ((1, 2, 3, 4), (3, 1, 4, 2)):
        mid = _new(client)
        _import(client, mid, [(f"Q{order[0]}.csv", Q[order[0]])], "remplacer")
        for i, q in enumerate(order[1:]):
            out = _import(client, mid, [(f"Q{q}.csv", Q[q])], "ajouter")
            if i < 2:
                assert not out["erreurs"], out
                assert any("manque" in w and "Rien n'est additionné" in w for w in out["points_a_verifier_feuille"]), out
                assert _box(mid) == _box_of_single(client, order[0])
                page = client.get(f"/matches/{mid}/statistiques").text
                assert "une partie du match seulement" in page
        assert any("somme des feuilles par joueuse P1, P2, P3, P4" in w for w in out["points_a_verifier_feuille"]), out
        assert _box(mid) == expected
        page = client.get(f"/matches/{mid}/statistiques").text
        assert "une partie du match seulement" not in page


def _reference(client):
    mid = _new(client)
    return mid


def _box_of_single(client, q):
    mid = _new(client)
    _import(client, mid, [(f"Q{q}.csv", Q[q])], "remplacer")
    return _box(mid)


def test_two_then_two_and_halves_added():
    client = _client()
    mid = _new(client)
    _import(client, mid, [("Q1.csv", Q[1])], "remplacer")
    out = _import(client, mid, [("Q2.csv", Q[2]), ("Q3.csv", Q[3])], "ajouter")
    assert any("manque(nt) : P4" in w for w in out["points_a_verifier_feuille"]), out
    _import(client, mid, [("Q4.csv", Q[4])], "ajouter")
    assert _box(mid) == [("A", "5", 4, 7), ("B", "4", 2, 4)] or [r[2:] for r in _box(mid)] == [(4, 7), (2, 4)]
    halves = _new(client)
    _import(client, halves, [("MT2.csv", MT[2])], "remplacer")
    out = _import(client, halves, [("MT1.csv", MT[1])], "ajouter")
    assert any("somme des feuilles par joueuse MT1, MT2" in w for w in out["points_a_verifier_feuille"]), out
    assert [r[2:] for r in _box(halves)] == [(4, 7), (2, 4)]


def test_same_quarter_twice_or_other_sheet_in_between_is_not_summed():
    client = _client()
    mid = _new(client)
    _import(client, mid, [("Q1.csv", Q[1])], "remplacer")
    # le même quart ajouté deux fois : jamais compté deux fois (comportement d'avant : réuni avec la feuille enregistrée)
    _import(client, mid, [("Q1.csv", Q[1])], "ajouter")
    assert [r[2:] for r in _box(mid)] == [(1, 2), (0, 1)]
    # une feuille complète importée entre-temps rend les quarts gardés caducs : rien d'additionné avec eux
    _import(client, mid, [("feuille.csv", FULL)], "remplacer")
    for q in (2, 3, 4):
        out = _import(client, mid, [(f"Q{q}.csv", Q[q])], "ajouter")
        assert not any("somme des feuilles par joueuse" in w for w in out["points_a_verifier_feuille"])


def test_partial_sheet_said_beside_a_coding():
    client = _client()
    mid = _new(client)
    r = client.post(f"/matches/{mid}/codage/import", data={"mode": "remplacer"}, headers={"accept": "application/json"},
                    files=[("files", ("actions.csv", b"periode,chrono,equipe,joueur,type,issue\n1,7:00,A,5,tir,but\n2,6:00,B,4,tir,but\n", "text/csv"))])
    assert r.status_code == 200, r.text[:300]
    _import(client, mid, [("Q1.csv", Q[1])], "remplacer")  # feuille par joueuse remplacée, codage gardé
    page = client.get(f"/matches/{mid}/statistiques").text
    assert "Feuille de match importée" in page and "une partie du match seulement" in page
