"""Codage statistique, moteur de statistiques et rapport (R8)."""
from types import SimpleNamespace as N

import numpy as np
import pytest

from analytics import events as ev
from analytics import spatial
from analytics.app_bridge import app_events_to_rows, validate_payload
from analytics.cli import generate_report
from analytics.pool import Pool, apply_h, fit_homography

CSV = """periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2
1,8:00,A,1,entree,,,,,
1,8:00,A,4,entree,,,,,
1,8:00,B,7,entree,,,,,
1,7:50,A,,possession,but,jeu_place,,,
1,7:30,A,4,tir,but,jeu_place,4,10,1
1,7:28,B,,possession,exclusion_obtenue,jeu_place,,,
1,7:10,A,5,exclusion,,,,,7
1,7:08,B,,possession,tir_rate,superiorite,,,
1,6:55,B,7,tir,arret,superiorite,6,8,
1,6:50,A,,possession,but,contre_attaque,,,
1,6:40,A,1,tir,but,contre_attaque,1.5,10,
1,6:00,A,4,sortie,,,,,
2,5:00,B,7,tir,hors_cadre,jeu_place,9,3,
2,4:00,B,7,tir,but,penalty,5,10,
2,3:00,A,3,perte,,,,,
2,2:00,B,9,interception,,,,,
"""


def stats():
    rows, err = ev.load_events(CSV)
    assert err == []
    return ev.compute(rows, Pool())


def test_team_statistics():
    S = stats()
    A, B = S["equipes"]["A"], S["equipes"]["B"]
    assert (A["buts"], A["tirs"], B["buts"], B["tirs"]) == (2, 2, 1, 3)
    assert B["sup_occasions"] == 1 and B["sup_buts"] == 0
    assert A["inf_pct_defendu"] == 100.0
    assert A["arrets"] == 1 and A["pct_arrets"] == 50.0
    assert A["contre_attaques_buts"] == 1
    assert A["duree_possession_moy"] == 22


def test_player_minutes_and_plus_minus():
    S = stats()
    p4 = S["joueuses"][("A", "4")]
    assert p4["minutes"] == pytest.approx(2.0)
    assert p4["plus_moins"] == 2
    assert S["joueuses"][("A", "1")]["plus_moins"] == 1
    assert S["joueuses"][("B", "7")]["excl_provoquees"] == 1


def test_invalid_lines_are_reported_not_counted():
    rows, err = ev.load_events(CSV + "1,9:99,C,1,tir,but,,,,\n1,1:00,A,1,but,,,,,\n")
    assert len(err) == 2 and len(rows) == 16


def test_shot_zones_and_homography():
    p = Pool()
    assert p.shot_zone(1, 10, "gauche") == "0-2 m"
    assert p.shot_zone(7, 2, "gauche") == "5-8 m aile"
    img = [(100, 600), (1180, 600), (900, 150), (300, 150), (640, 300)]
    import cv2
    H_true = cv2.getPerspectiveTransform(np.float32(img[:4]), np.float32([(0, 0), (25, 0), (25, 20), (0, 20)]))
    H, err = fit_homography(img, apply_h(H_true, img))
    assert err < 1e-6


def test_spatial_and_physics():
    fr = [dict(t=0, players=[dict(team="A", x=2, y=8), dict(team="A", x=4, y=12), dict(team="A", x=10, y=10),
                             dict(team="B", x=3, y=10), dict(team="B", x=0.5, y=10, gk=True)])]
    s = spatial.summarize_frames(fr, Pool(), {"A": "gauche", "B": "droite"})
    assert s["A"]["largeur"]["moy"] == pytest.approx(4) and s["A"]["sup_num_6m"] == 1.0
    pts = [(t * .2, 5 + 2.0 * t * .2, 10) for t in range(30)]
    r = spatial.track_physics({1: dict(team="A", points=pts)})[1]
    assert r["vitesse_max"] == pytest.approx(2.0, abs=.05) and r["sprints"] == 1


def test_report_renders_and_escapes():
    html, err = generate_report(CSV, team_names=("Granville", "<script>x</script>"))
    assert "Granville" in html and "2 – 1" in html and "<script>x</script>" not in html


def test_app_events_bridge():
    ctx = lambda p, ph="auto": N(perspective=p, phase_tag=ph)
    events = [N(event_type="goal", second=30, player=N(cap_number=5, name="A"), context_meta=ctx("for", "power_play"), note=""),
              N(event_type="shot_on_target", second=500, player=None, context_meta=ctx("against"), note=""),
              N(event_type="exclusion_earned", second=40, player=N(cap_number=9, name="B"), context_meta=ctx("for"), note=""),
              N(event_type="whistle", second=1, player=None, context_meta=ctx("for"), note="")]
    rows = app_events_to_rows(events)
    assert len(rows) == 3
    assert rows[0]["equipe"] == "A" and rows[0]["situation"] == "superiorite" and rows[0]["chrono"] == "7:30"
    assert rows[1]["equipe"] == "B" and rows[1]["periode"] == 2
    assert rows[2]["type"] == "exclusion" and rows[2]["equipe"] == "B" and rows[2]["joueur2"] == "9"


def test_payload_validation():
    text, parsed, errors, names = validate_payload({"events": [{"periode": 1, "chrono": "7:00", "equipe": "A", "type": "tir", "issue": "but"}],
                                                     "equipes": ["Granville", "Lille"]})
    assert len(parsed) == 1 and errors == [] and names == ["Granville", "Lille"]
    with pytest.raises(ValueError):
        validate_payload({"events": "x"})


# --- Routes ---------------------------------------------------------------

@pytest.fixture
def client():
    pytest.importorskip("fastapi")
    pytest.importorskip("sqlalchemy")
    from fastapi import FastAPI, Request
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool
    from starlette.middleware.sessions import SessionMiddleware
    from db import Base, get_db
    from models import Club, Match, Team, User
    from match_stats_routes import router

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    app = FastAPI()
    app.add_middleware(SessionMiddleware, secret_key="test-only")
    app.include_router(router)

    def database():
        with Session(engine) as db:
            yield db
    app.dependency_overrides[get_db] = database

    @app.post("/test-login/{uid}")
    def login(uid: int, request: Request):
        request.session["user_id"] = uid
        return {}
    with Session(engine) as db:
        db.add_all([User(id=i, email=f"{i}@example.com", password_hash="unused") for i in (1, 2)])
        db.add(Club(id=1, owner_id=1, name="Club"))
        db.add(Team(id=1, owner_id=1, club_id=1, name="Granville"))
        db.add(Match(id=1, owner_id=1, team_id=1, opponent="Lille"))
        db.add(Match(id=2, owner_id=2, team_id=1, opponent="Privé"))
        db.commit()
    c = TestClient(app)
    c.post("/test-login/1")
    yield c
    engine.dispose()


def test_coding_roundtrip_and_report(client):
    page = client.get("/matches/1/codage")
    assert page.status_code == 200 and "Granville" in page.text and "const MID=1;" in page.text and "/api/matches/" in page.text
    rows, _ = ev.load_events(CSV)
    body = {"events": [dict(r, chrono=f"{int(r['chrono']//60)}:{int(r['chrono']%60):02d}") for r in rows],
            "equipes": ["Granville", "Lille"], "revision": 0}
    r = client.post("/api/matches/1/codage", json=body)
    assert r.status_code == 200 and r.json()["evenements"] == 16 and r.json()["revision"] == 1
    assert client.post("/api/matches/1/codage", json=body).status_code == 409          # révision périmée
    got = client.get("/api/matches/1/codage").json()
    assert len(got["events"]) == 16 and got["equipes"] == ["Granville", "Lille"]
    rep = client.get("/matches/1/statistiques")
    assert rep.status_code == 200 and "2 – 1" in rep.text and "Retour au match" in rep.text
    csv = client.get("/matches/1/statistiques.csv")
    assert csv.status_code == 200 and "periode,chrono" in csv.text


def test_report_without_coding_uses_verified_events(client):
    r = client.get("/matches/1/statistiques")
    assert r.status_code == 200 and "Aucun codage statistique" in r.text


def test_ownership_and_validation(client):
    assert client.get("/matches/2/codage").status_code == 404
    assert client.get("/matches/2/statistiques").status_code == 404
    assert client.post("/api/matches/2/codage", json={"events": []}).status_code == 404
    assert client.post("/api/matches/1/codage", json={"events": "nope"}).status_code == 400
