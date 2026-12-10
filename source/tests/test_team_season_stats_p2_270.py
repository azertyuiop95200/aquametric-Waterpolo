"""P2-270 : la fiche équipe ne donnait que le bilan V/N/D ; aucun cumul des statistiques codées / importées sur ses
matchs. Section « Cumul » : total sur les seuls matchs où l'indicateur est mesuré (k / n), moyenne par match,
pourcentages recalculés sur les sommes, codage partiel hors cumul."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

# match 1 : 2 buts / 3 tirs pour l'équipe A ; aucune exclusion codée
M1 = ("periode,chrono,equipe,joueur,type,issue\n1,7:00,A,3,tir,but\n1,6:00,A,4,tir,arret\n2,5:00,A,5,tir,but\n"
      "3,4:00,B,7,tir,but\n4,3:00,B,7,tir,hors_cadre\n")
# match 2 : 1 but / 3 tirs ; 1 exclusion obtenue (exclusion commise par B)
M2 = ("periode,chrono,equipe,joueur,type,issue\n1,7:00,A,3,tir,but\n1,6:30,B,2,exclusion,\n2,6:00,A,4,tir,hors_cadre\n"
      "3,5:00,A,5,tir,arret\n4,4:00,B,7,tir,but\n")
# match 3 : codage arrêté après P1 -> hors cumul
M3 = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,3,tir,but\n1,6:00,B,7,tir,but\n1,5:00,A,3,tir,but\n"


def _text(h):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h))


def test_team_page_cumulates_coded_stats():
    from fastapi.testclient import TestClient
    from main import app
    from db import SessionLocal
    from models import Match
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2270-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Metz {uuid.uuid4().hex[:6]}"
    ids = []
    for opp, content in (("Nice", M1), ("Sète", M2), ("Pau", M3)):
        r = client.post("/stats/import/new", files=[("files", ("m.csv", content.encode(), "text/csv"))],
                        data={"team_name": team, "category": "Women", "opponent": opp}, follow_redirects=False)
        assert r.status_code == 303, r.text
        ids.append(int(r.headers["location"].split("/")[2]))
    with SessionLocal() as db:
        team_id = db.get(Match, ids[0]).team_id
    html = client.get(f"/teams/{team_id}").text
    assert 'id="teamSeason"' in html
    sec = html[html.index('id="teamSeason"'):]
    sec = sec[:sec.index("</section>")]
    t = _text(sec)
    assert "Cumul sur 2 matchs" in t
    assert "1 match au codage partiel" in t

    def row(key):
        m = re.search(r'<tr data-season-key="%s">(.*?)</tr>' % key, sec)
        return _text(m.group(1)).strip() if m else None
    assert row("buts") == "Buts 3 1,5 2 / 2"
    assert row("tirs") == "Tirs 6 3,0 2 / 2"
    assert row("pct_tir") == "Réussite au tir % 50 % – 2 / 2"  # 3 / 6, pas la moyenne de 67 % et 33 %
    # exclusions codées dans le match 2 seulement : 1 sur 1 match mesuré (le match 1 n'est pas compté comme 0)
    assert row("exclusions_obtenues") == "Exclusions obtenues 1 1,0 1 / 2"
    assert row("possessions") is None  # jamais mesuré : non affiché


def test_season_helper_none_without_coded_match():
    from types import SimpleNamespace
    from db import SessionLocal
    from services.team_season_stats import team_season_stats
    with SessionLocal() as db:
        assert team_season_stats(db, SimpleNamespace(id=-1, name="X"), -1) is None


def test_only_partial_matches_explained():
    """Vu dans Chromium : un seul match, codé sur P1–P2 seulement -> la section disparaissait sans explication."""
    from fastapi.testclient import TestClient
    from main import app
    from db import SessionLocal
    from models import Match
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2270c-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", M3.encode(), "text/csv"))],
                    data={"team_name": f"Agde {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "Nice"},
                    follow_redirects=False)
    with SessionLocal() as db:
        team_id = db.get(Match, int(r.headers["location"].split("/")[2])).team_id
    html = client.get(f"/teams/{team_id}").text
    sec = html[html.index('id="teamSeason"'):]
    sec = sec[:sec.index("</section>")]
    t = _text(sec)
    assert "Aucun match codé jusqu’au bout : pas de cumul." in t
    assert "1 match au codage partiel" in t
    assert "data-season-key" not in sec
