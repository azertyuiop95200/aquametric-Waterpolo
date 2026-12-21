"""P1-459 / P2-459 : arrondis des pourcentages hors rapport statistique.

(1) Bandeau « Statistiques codées » de la page du match : l'efficacité était d'abord arrondie à 1 décimale puis à
l'entier (double arrondi) : 5 buts / 11 tirs = 45,45 % -> 45,5 -> « 46 % », alors que le rapport complet dit 45 %.
(2) Cumul de la fiche équipe : round() de Python (arrondi au pair) -> 1 / 8 = « 12 % » (rapport : 13 %), moyenne
1,25 but / match -> « 1,2 »."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def _shots(team, goals, misses, period=1):
    rows = [f"{period},{7 - i // 60}:{59 - i % 60:02d},{team},{3 + i % 9},tir,but,\n" for i in range(goals)]
    rows += [f"{period + 1},{7 - i // 60}:{59 - i % 60:02d},{team},{3 + i % 9},tir,arret,\n" for i in range(misses)]
    return rows


def _client(tag):
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"{tag}-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _import(client, team, opp, csv_text):
    r = client.post("/stats/import/new", files=[("files", ("m.csv", csv_text.encode(), "text/csv"))],
                    data={"team_name": team, "category": "Women", "opponent": opp}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].split("/")[2])


def test_notice_percent_not_double_rounded():
    client = _client("p1459")
    # A : 5 buts / 11 tirs ; B : 5 / 11 en supériorité (ligne de situation du bandeau aussi).
    csv_text = "periode,chrono,equipe,joueur,type,issue,situation\n" + "".join(
        _shots("A", 5, 6) + [f"3,{6 - i}:00,B,9,tir,but,superiorite\n" for i in range(5)]
        + [f"4,{6 - i}:00,B,9,tir,arret,superiorite\n" for i in range(6)])
    match_id = _import(client, f"Lionnes {uuid.uuid4().hex[:6]}", "Rivales", csv_text)
    html = client.get(f"/matches/{match_id}").text
    part = html[html.index("coded-stats-notice"):]
    part = part[:part.index("</section>")]
    assert part.count("5 / 11 (45 %)") >= 3, part  # 45,45 % : jamais « 46 % » (équipes + supériorité)
    assert "(46 %)" not in part
    report = client.get(f"/matches/{match_id}/statistiques").text
    assert "45 %" in report


def test_team_season_rounds_half_up():
    from db import SessionLocal
    from models import Match
    client = _client("p2459")
    team = f"Metz {uuid.uuid4().hex[:6]}"
    head = "periode,chrono,equipe,joueur,type,issue,situation\n"
    # 4 matchs : 1 but / 2 tirs, puis 0 / 2 trois fois -> 1 but / 8 tirs = 12,5 % ; 1 but / 4 matchs = 0,25.
    ids = [_import(client, team, "Nice", head + "".join(_shots("A", 1, 1) + _shots("B", 1, 1, 3)))]
    for opp in ("Sète", "Pau", "Lille"):
        ids.append(_import(client, team, opp, head + "1,7:00,A,3,tir,arret,\n2,7:00,A,4,tir,hors_cadre,\n" + "".join(_shots("B", 1, 1, 3))))
    with SessionLocal() as db:
        team_id = db.get(Match, ids[0]).team_id
    sec = client.get(f"/teams/{team_id}").text
    sec = sec[sec.index('id="teamSeason"'):]
    sec = sec[:sec.index("</section>")]
    row = lambda key: re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.search(
        r'<tr data-season-key="%s">(.*?)</tr>' % key, sec).group(1))).strip()
    assert row("pct_tir") == "Réussite au tir % 13 % – 4 / 4", row("pct_tir")  # 1 / 8 : pas « 12 % »
    assert row("buts") == "Buts 1 0,3 4 / 4", row("buts")  # 0,25 : pas « 0,2 »


def test_half_up_decimal_helper():
    from services.team_season_stats import _half_up_dec
    assert _half_up_dec(1.25, 1) == 1.3 and _half_up_dec(0.125, 2) == 0.13 and _half_up_dec(2.0, 1) == 2.0
