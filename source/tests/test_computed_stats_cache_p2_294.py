"""P2-294 : statistiques calculées d'un match mises en cache par contenu (fiche équipe, fiches joueuses, tableurs)."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

from main import app

CSV = ("periode,chrono,equipe,joueur,type,issue,situation\n"
       "1,7:40,A,4,tir,but,jeu_place\n"
       "1,7:00,B,9,tir,arret,jeu_place\n")


def test_computed_stats_cached_and_invalidated_by_coding_change(monkeypatch):
    import match_stats_routes as msr
    from analytics import events as ev
    from db import SessionLocal
    from models import Match

    client = TestClient(app)
    client.post("/register", data={"name": "C", "email": f"c-{uuid.uuid4().hex[:8]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": f"Cache {uuid.uuid4().hex[:6]}", "opponent": "Rouen"}, follow_redirects=False)
    assert r.status_code == 303
    match_id = int(r.headers["location"].split("/")[2])
    calls = []
    real = ev.compute
    monkeypatch.setattr(ev, "compute", lambda *a, **kw: calls.append(1) or real(*a, **kw))
    monkeypatch.setattr(msr, "_COMPUTED_CACHE", type(msr._COMPUTED_CACHE)())
    with SessionLocal() as db:
        match = db.get(Match, match_id)
        first = msr.computed_stats(db, match)
        first["equipes"]["A"]["buts"] = 99          # un appelant qui modifie le résultat ne pollue pas le cache
        again = msr.computed_stats(db, match)
        assert len(calls) == 1 and again["equipes"]["A"]["buts"] == 1
    assert client.get(f"/matches/{match_id}/statistiques_equipes.csv").status_code == 200
    assert len(calls) == 1
    # Codage modifié (ajout d'un but adverse) : nouvelle empreinte, recalcul, jamais de chiffres périmés.
    r = client.post(f"/matches/{match_id}/codage/import",
                    files=[("files", ("m2.csv", (CSV.splitlines()[0] + "\n1,6:00,B,9,tir,but,jeu_place\n").encode(),
                                      "text/csv"))], data={"mode": "append"}, follow_redirects=False)
    assert r.status_code == 303
    with SessionLocal() as db:
        fresh = msr.computed_stats(db, db.get(Match, match_id))
    assert len(calls) == 2 and fresh["equipes"]["B"]["buts"] == 1
