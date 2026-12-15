"""P1-461 : côté de l'équipe dans un codage dont les noms d'équipes ne la nomment pas exactement.

Avant : le cumul de la fiche équipe et les fiches joueuses prenaient alors le côté A — avec « Nice » en A et « FCM »
(abréviation de l'équipe) en B, les buts de NICE étaient comptés pour l'équipe — alors que le bilan V / N / D du même
écran ne comptait pas ce match. Maintenant : adversaire reconnu -> l'autre côté ; rien de reconnu -> hors cumul, dit.
"""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

# A marque 3 buts (bonnet 9), B 1 but (bonnet 4) ; 4 périodes codées
CSV = ("periode,chrono,equipe,joueur,type,issue\n1,7:00,A,9,tir,but\n2,6:00,A,9,tir,but\n3,5:00,A,9,tir,but\n"
       "4,4:00,B,4,tir,but\n")


def _text(h):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h))


def test_team_side_helper():
    from services.club_names import team_side
    assert team_side("CN Marseille", "Lille", "CN Marseille", "Lille") == "A"
    assert team_side("Lille UC", "CNM", "CN Marseille", "Lille UC") == "B"  # adversaire reconnu en A
    assert team_side("CNM", "LUC", "CN Marseille", "Lille UC") is None  # rien de reconnu : jamais « A » supposé
    assert team_side("CN Marseille 2", "CN Marseille", "CN Marseille", "CN Marseille 2") == "B"  # nom exact
    assert team_side("CN Marseille", "CN Marseille", "CN Marseille") is None


def _setup(client, equipe_a, equipe_b):
    from db import SessionLocal
    from models import Match, Player
    client.post("/register", data={"name": "Coach", "email": f"p1461-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Metz {uuid.uuid4().hex[:6]}"
    r = client.post("/stats/import/new", files=[("files", ("m.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": team, "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/")[2])
    r = client.post(f"/matches/{mid}/codage/import", files=[("files", ("m.csv", CSV.encode(), "text/csv"))],
                    data={"mode": "remplacer", "equipe_a": equipe_a, "equipe_b": equipe_b}, follow_redirects=False)
    assert r.status_code in (200, 303), r.text
    with SessionLocal() as db:
        m = db.get(Match, mid)
        team_id = m.team_id
        p = Player(team_id=team_id, name="Durand", cap_number=4)
        db.add(p)
        db.commit()
        return team_id, p.id


def test_opponent_named_in_a_puts_team_in_b():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    team_id, player_id = _setup(client, "Nice", "FCM")
    html = client.get(f"/teams/{team_id}").text
    sec = html[html.index('id="teamSeason"'):]
    sec = sec[:sec.index("</section>")]
    m = re.search(r'<tr data-season-key="buts">(.*?)</tr>', sec)
    assert _text(m.group(1)).strip() == "Buts 1 1,0 1 / 1"  # but de B (l'équipe), pas les 3 de Nice
    assert "1 défaite" in _text(html)  # bilan : même côté que le cumul
    player = client.get(f"/players/{player_id}").text
    assert 'id="codedHistory"' in player
    hist = player[player.index('id="codedHistory"'):]
    assert re.search(r"vs Nice</a></td><td>1</td>", hist)  # bonnet 4 de B (l'équipe), jamais le n° 4 adverse


def test_unrecognised_sides_are_left_out_and_said():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    team_id, player_id = _setup(client, "NIC", "FCM")
    html = client.get(f"/teams/{team_id}").text
    assert "data-season-unidentified" in html
    sec = html[html.index('id="teamSeason"'):]
    sec = sec[:sec.index("</section>")]
    assert "data-season-key" not in sec  # aucun chiffre attribué au hasard
    player = client.get(f"/players/{player_id}").text
    assert "data-unidentified-team" in player
    assert 'id="codedHistory"' not in player
