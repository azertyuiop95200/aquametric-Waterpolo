"""P2-341 : corriger le nom / le bonnet d'une joueuse ou la retirer de l'effectif.

Avant : aucune route. Le bonnet de l'effectif sert au rapprochement des statistiques codées / importées
(`services/player_coded_stats`) : une faute de bonnet attribuait les actions d'une autre joueuse, sans correction
possible ; une joueuse ajoutée par erreur restait à vie dans l'effectif.
"""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient
from sqlalchemy import select

from db import SessionLocal
from main import app
from models import Club, Event, Match, Player, Team, User


def _client():
    client = TestClient(app)
    email = f"p2341-{uuid.uuid4().hex[:10]}@example.com"
    client.post("/register", data={"name": "Coach", "email": email, "password": "password123"})
    with SessionLocal() as db:
        uid = db.scalar(select(User).where(User.email == email)).id
    return client, uid


def _team(uid, players=(("Alice", 7), ("Berthe", 9))):
    with SessionLocal() as db:
        club = Club(name=f"Club {uuid.uuid4().hex[:6]}", owner_id=uid)
        db.add(club); db.flush()
        team = Team(name="Équipe", club_id=club.id, owner_id=uid)
        db.add(team); db.flush()
        ids = []
        for name, cap in players:
            p = Player(team_id=team.id, name=name, cap_number=cap)
            db.add(p); db.flush(); ids.append(p.id)
        db.commit()
        return team.id, ids


def _player(pid):
    with SessionLocal() as db:
        return db.get(Player, pid)


def test_owner_fixes_name_and_cap():
    client, uid = _client()
    tid, (alice, _b) = _team(uid)
    page = client.get(f"/teams/{tid}").text
    assert f'href="/players/{alice}/modifier"' in page
    form = client.get(f"/players/{alice}/modifier")
    assert form.status_code == 200 and 'value="Alice"' in form.text and 'value="7"' in form.text
    r = client.post(f"/players/{alice}/modifier", data={"name": "  Alice Martin ", "cap_number": "0"},
                    follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/teams/{tid}?joueuse_modifiee=1"
    p = _player(alice)
    assert (p.name, p.cap_number) == ("Alice Martin", 0)
    page = client.get(f"/teams/{tid}?joueuse_modifiee=1").text
    assert "data-player-edited" in page and "#0 Alice Martin" in page  # bonnet 0 affiché (plus « — »)
    client.post(f"/players/{alice}/modifier", data={"name": "Alice Martin", "cap_number": ""})
    assert _player(alice).cap_number is None


def test_invalid_or_taken_cap_is_refused():
    client, uid = _client()
    _tid, (alice, _b) = _team(uid)
    for cap, code in (("abc", 400), ("100", 400), ("9", 409)):
        r = client.post(f"/players/{alice}/modifier", data={"name": "Alice", "cap_number": cap})
        assert r.status_code == code, cap
    assert client.post(f"/players/{alice}/modifier", data={"name": " ", "cap_number": "7"}).status_code == 400
    p = _player(alice)
    assert (p.name, p.cap_number) == ("Alice", 7)


def test_other_owner_gets_404():
    _c, uid = _client()
    _tid, (alice, _b) = _team(uid)
    other, _ = _client()
    assert other.get(f"/players/{alice}/modifier").status_code == 404
    assert other.post(f"/players/{alice}/modifier", data={"name": "X", "cap_number": "1"}).status_code == 404
    assert other.post(f"/players/{alice}/supprimer", data={"confirmation": "supprimer"}).status_code == 404
    assert _player(alice).name == "Alice"


def test_remove_player_without_statistics():
    client, uid = _client()
    tid, (alice, berthe) = _team(uid)
    assert client.post(f"/players/{alice}/supprimer").status_code == 400  # sans confirmation
    assert _player(alice) is not None
    assert "data-delete-player" in client.get(f"/players/{alice}/modifier").text
    r = client.post(f"/players/{alice}/supprimer", data={"confirmation": "supprimer"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/teams/{tid}?joueuse_retiree=1"
    assert _player(alice) is None and _player(berthe) is not None
    assert "data-player-removed" in client.get(f"/teams/{tid}?joueuse_retiree=1").text


def test_player_with_recorded_actions_is_kept():
    client, uid = _client()
    tid, (alice, _b) = _team(uid)
    with SessionLocal() as db:
        m = Match(owner_id=uid, team_id=tid, opponent="Nice", status="created_no_video")
        db.add(m); db.flush()
        db.add(Event(match_id=m.id, player_id=alice, event_type="goal"))
        db.commit()
    assert "data-player-locked" in client.get(f"/players/{alice}/modifier").text
    r = client.post(f"/players/{alice}/supprimer", data={"confirmation": "supprimer"})
    assert r.status_code == 409
    assert _player(alice) is not None
