"""P2-473 : fiche joueuse / effectif — « DUPONT Marie » (feuille officielle, nom de famille d'abord) = « Marie Dupont »
de l'effectif. Avant : jamais retrouvée par son nom (ligne proposée seulement si l'écriture était identique)."""
from types import SimpleNamespace

from services.player_coded_stats import _find_row, _norm


def test_norm_ignores_word_order():
    assert _norm("DUPONT Marie") == _norm("Marie Dupont") == _norm("Dupont, Marie")
    assert _norm("Dupont M.") != _norm("Dupont Marie")


def test_player_without_cap_found_by_reordered_name():
    p = SimpleNamespace(cap_number=None, name="Marie Dupont")
    rows = [{"equipe": "A", "joueuse": "7", "nom": "DUPONT Marie"}, {"equipe": "A", "joueuse": "8", "nom": "Lea Dupont"}]
    row, how = _find_row(rows, "A", p)
    assert how == "nom" and row["joueuse"] == "7"


def test_other_cap_proposed_with_reordered_name():
    p = SimpleNamespace(cap_number=3, name="Marie Dupont")
    rows = [{"equipe": "A", "joueuse": "7", "nom": "DUPONT Marie"}]
    row, how = _find_row(rows, "A", p)
    assert how == "nom_autre_bonnet" and row["joueuse"] == "7"


def test_sisters_not_confused():
    p = SimpleNamespace(cap_number=None, name="Marie Dupont")
    rows = [{"equipe": "A", "joueuse": "8", "nom": "Lea Dupont"}]
    assert _find_row(rows, "A", p) == (None, "")


def test_roster_reordered_name_same_cap_is_duplicate():
    import os
    import uuid
    os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")
    from fastapi.testclient import TestClient
    from sqlalchemy import select
    from db import SessionLocal
    from main import app
    from models import Club, Player, Team
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2473-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    cname, tname = f"Club {uuid.uuid4().hex[:8]}", f"Équipe {uuid.uuid4().hex[:6]}"
    client.post("/clubs", data={"name": cname, "country": "France", "division": "", "category": "Women"})
    with SessionLocal() as db:
        club_id = db.scalar(select(Club).where(Club.name == cname)).id
    client.post("/teams", data={"name": tname, "club_id": str(club_id), "category": "Women"})
    with SessionLocal() as db:
        team_id = db.scalar(select(Team).where(Team.name == tname)).id
    for name in ("Marie Dupont", "DUPONT Marie", "Lea Dupont"):
        client.post(f"/teams/{team_id}/players", data={"name": name, "cap_number": "4"})
    with SessionLocal() as db:
        names = sorted(p.name for p in db.scalars(select(Player).where(Player.team_id == team_id)))
    assert names == ["Lea Dupont", "Marie Dupont"]
