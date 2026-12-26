"""P1-1091 : tableaux de totaux PAR ÉQUIPE d'un seul quart (« Q1.csv » … « Q4.csv ») importés un par un (« Ajouter ») : avant, chacun refusé
« scores différents ». Gardés et additionnés dès que les quatre quarts sont là, comme l'import des quatre ensemble ; tant qu'un quart manque,
rien n'est additionné et le tableau enregistré le dit."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

P = {1: "Statistique;Rouen;Nice\nButs;2;1\nTirs;6;5\nExclusions;1;2\n",
     2: "Statistique;Rouen;Nice\nButs;3;2\nTirs;7;4\nExclusions;2;1\n",
     3: "Statistique;Rouen;Nice\nButs;1;2\nTirs;5;6\n",
     4: "Statistique;Rouen;Nice\nButs;3;2\nTirs;8;5\nExclusions;0;1\n"}


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p11091-{uuid.uuid4().hex[:10]}@example.com", "password": "password123"})
    return client


def _new(client, files):
    r = client.post("/stats/import/new", files=[("files", (n, t.encode(), "text/csv")) for n, t in files],
                    data={"team_name": "Rouen", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text[:400]
    return int(r.headers["location"].split("/matches/")[1].split("/")[0])


def _add(client, mid, files):
    return client.post(f"/matches/{mid}/codage/import", data={"mode": "ajouter"},
                       files=[("files", (n, t.encode(), "text/csv")) for n, t in files], headers={"accept": "application/json"})


def _sheet(mid):
    from db import SessionLocal
    from match_stats_models import MatchTeamSheet
    from sqlalchemy import select
    from analytics import team_sheet
    db = SessionLocal()
    try:
        return team_sheet.from_json(db.scalar(select(MatchTeamSheet).where(MatchTeamSheet.match_id == mid)).sheet_json)
    finally:
        db.close()


def _core(sheet):
    return {T: sheet[T] for T in ("A", "B")}, sheet.get("periodes")


def test_quarters_added_one_by_one_equal_quarters_together():
    client = _client()
    expected = _core(_sheet(_new(client, [(f"Q{q}.csv", P[q]) for q in P])))
    assert expected[0]["A"]["buts"] == 9
    for order in ((1, 2, 3, 4), (4, 2, 1, 3)):
        mid = _new(client, [(f"Q{order[0]}.csv", P[order[0]])])
        for i, q in enumerate(order[1:]):
            r = _add(client, mid, [(f"Q{q}.csv", P[q])])
            assert r.status_code == 200, r.text[:300]
            if i < 2:
                sheet = _sheet(mid)
                assert sheet["A"]["buts"] == {1: 2, 2: 3, 3: 1, 4: 3}[order[0]]  # rien n'est additionné tant qu'un quart manque
                assert any("partie du match seulement" in v and "manque" in v for v in sheet["verifier"]), sheet["verifier"]
        assert _core(_sheet(mid)) == expected
        assert not any("partie du match seulement" in v for v in _sheet(mid).get("verifier") or [])


def test_two_quarters_added_together_then_last():
    client = _client()
    mid = _new(client, [("Q1.csv", P[1])])
    assert _add(client, mid, [("Q2.csv", P[2]), ("Q3.csv", P[3])]).status_code == 200
    assert any("manque(nt) : P4" in v for v in _sheet(mid)["verifier"])
    assert _add(client, mid, [("Q4.csv", P[4])]).status_code == 200
    assert _sheet(mid)["A"]["buts"] == 9 and _sheet(mid)["B"]["buts"] == 7


def test_same_quarter_again_or_other_table_between_keeps_old_refusal():
    client = _client()
    mid = _new(client, [("Q1.csv", P[1])])
    assert _add(client, mid, [("Q1.csv", P[1])]).status_code == 200  # même tableau : réuni, inchangé
    assert _sheet(mid)["A"]["buts"] == 2
    full = "Statistique;Rouen;Nice\nButs;9;7\nTirs;26;20\n"
    other = _new(client, [("match.csv", full)])
    r = _add(client, other, [("Q2.csv", P[2])])
    assert r.status_code == 400 and "scores différents" in r.text


H = {1: "Statistique;Rouen;Nice\nButs;5;3\nTirs;13;9\n", 2: "Statistique;Rouen;Nice\nButs;4;4\nTirs;13;11\n"}


def test_halves_alone_said_and_added_one_by_one():
    client = _client()
    expected = _core(_sheet(_new(client, [("MT1.csv", H[1]), ("MT2.csv", H[2])])))
    assert expected[0]["A"]["buts"] == 9
    for first, second in ((1, 2), (2, 1)):
        mid = _new(client, [(f"MT{first}.csv", H[first])])
        assert any("seule mi-temps" in v for v in _sheet(mid)["verifier"])  # avant : lu comme le match sans un mot
        r = _add(client, mid, [(f"MT{second}.csv", H[second])])
        assert r.status_code == 200, r.text[:300]
        assert _core(_sheet(mid)) == expected
