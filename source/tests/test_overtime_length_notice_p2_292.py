"""P2-292 : prolongation codée sans durée réglée = comptée comme une période de 8 min ; le rapport le dit."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

from db import SessionLocal
from main import app
from match_stats_models import MatchStatSettings
from models import Match

HEAD = b"periode,chrono,equipe,joueur,type,issue\n1,7:00,A,4,tir,but\n2,6:00,B,5,tir,but\n"
NOTICE = "Prolongations comptées comme des périodes de 8 min"


def _match(body):
    client = TestClient(app)
    client.post("/register", data={"name": "O", "email": f"ot-{uuid.uuid4().hex[:8]}@e.com", "password": "password123"})
    r = client.post("/stats/import/new", data={"team_name": "A", "opponent": "B"},
                    files={"files": ("j.csv", HEAD + body, "text/csv")}, follow_redirects=False)
    return client, int(re.search(r"/matches/(\d+)", r.headers["location"]).group(1))


def test_overtime_without_length_is_announced():
    client, mid = _match(b"5,2:30,A,4,tir,but\n")
    assert NOTICE in client.get(f"/matches/{mid}/statistiques").text


def test_no_overtime_no_notice_and_shootout_is_not_overtime():
    client, mid = _match(b"TAB,,A,4,tir,but\nTAB,,B,5,tir,arret\n")
    assert NOTICE not in client.get(f"/matches/{mid}/statistiques").text


def test_overtime_length_set_no_notice():
    client, mid = _match(b"5,2:30,A,4,tir,but\n")
    with SessionLocal() as db:
        match = db.get(Match, mid)
        db.add(MatchStatSettings(match_id=mid, owner_id=match.owner_id, period_s=480, overtime_s=180))
        db.commit()
    html = client.get(f"/matches/{mid}/statistiques").text
    assert NOTICE not in html and "prolongations de 3 min" in html


def test_playing_time_and_probable_length_are_told_p2_820():
    """P2-820 : 2 x 3 min codées et comptées 8 min = temps de jeu gonflé de 10 min, sans que la page le dise."""
    body = (b"1,8:00,A,4,entree,\n5,3:00,A,4,sprint,gagne\n5,2:30,A,4,tir,but\n5,1:00,B,5,tir,arret\n"
            b"6,3:00,B,5,sprint,gagne\n6,1:10,A,4,tir,arret\n")
    client, mid = _match(body)
    html = client.get(f"/matches/{mid}/statistiques").text
    assert "temps en t\u00eate, temps de jeu des joueuses et p\u00e9riodes sans marquer" in html
    assert "3:00 restant : prolongations de 3 min ?" in html


def test_few_overtime_actions_propose_no_length_p2_820():
    client, mid = _match(b"5,2:30,A,4,tir,but\n")
    html = client.get(f"/matches/{mid}/statistiques").text
    assert NOTICE in html and "prolongations de 3 min ?" not in html and "temps de jeu des joueuses et" not in html
