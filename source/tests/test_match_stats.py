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
    assert r.status_code == 200 and "Ni analyse vidéo automatique" in r.text


def test_ownership_and_validation(client):
    assert client.get("/matches/2/codage").status_code == 404
    assert client.get("/matches/2/statistiques").status_code == 404
    assert client.post("/api/matches/2/codage", json={"events": []}).status_code == 404
    assert client.post("/api/matches/1/codage", json={"events": "nope"}).status_code == 400


# --- R9 : familles complémentaires -----------------------------------------

EXTRA = CSV + """1,7:45,A,4,passe,reussie,,,,1
1,7:42,A,1,passe,reussie,,,,4
1,7:40,A,4,passe,ratee,,,,
1,7:20,B,7,duel,gagne,,,,
1,7:19,A,3,duel,perdu,,,,
1,7:00,B,1,relance,reussie,,,,
1,6:59,A,6,faute,,,,,
"""


def test_passes_duels_relances_and_coverage():
    from analytics.advanced import coverage
    rows, err = ev.load_events(EXTRA)
    assert err == []
    S = ev.compute(rows, Pool())
    A, B = S["equipes"]["A"], S["equipes"]["B"]
    assert (A["passes"]["passes"], A["passes"]["reussies"]) == (3, 2)
    assert dict(A["passes"]["reseau"]) == {("4", "1"): 1, ("1", "4"): 1}
    assert B["discipline"]["duels_gagnes"] == 1 and A["discipline"]["pct_duels"] == 0
    assert B["discipline"]["relances_reussies"] == 1 and A["discipline"]["fautes"] == 1
    assert S["joueuses"][("A", "1")]["passes_recues"] == 1
    assert A["par_periode"][1]["buts"] == 2 and B["par_periode"][2]["buts"] == 1
    cov = {r["famille"]: r["statut"] for r in coverage(rows)}
    assert cov["Passes, réussite, réseau"] == "Partiel" and cov["Distances, vitesses, charge"] == "Non mesuré"
    rows2, err2 = ev.load_events(CSV + "1,1:00,A,4,passe,peut-etre,,,,\n")
    assert len(err2) == 1


def test_transitions_after_turnover():
    from analytics.advanced import transitions
    csv = ("periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2\n"
           "1,8:00,A,,possession,perte,jeu_place,,,\n1,7:40,B,,possession,but,contre_attaque,,,\n"
           "1,7:30,B,5,tir,but,contre_attaque,2,10,\n")
    rows, _ = ev.load_events(csv)
    t = transitions(rows, "A")
    assert t["possessions_adverses_apres_perte"] == 1 and t["buts_encaisses_apres_perte"] == 1
    assert t["buts_encaisses_contre_attaque"] == 1


def test_shot_alternatives_and_3d():
    from analytics.shot_context import iso_svg, snapshots
    pool = Pool()
    shot = dict(type="tir", equipe="A", joueur="4", issue="arret", situation="jeu_place", x=7.0, y=10.0,
                periode=1, chrono=400.0, video_s=10.0)
    frame = dict(t=10.1, players=[dict(team="A", x=18.0, y=10.0), dict(team="A", x=22.5, y=7.0),
                                  dict(team="B", x=19.0, y=11.0), dict(team="B", x=24.4, y=10.0, gk=True)])
    snaps = snapshots([shot], [frame], pool, {"A": "droite", "B": "gauche"})
    assert len(snaps) == 1 and len(snaps[0]["options"]) == 1
    assert "<svg" in iso_svg(snaps[0], pool)
    shot_far = dict(shot, x=15.0)            # codage incohérent avec le suivi -> écarté
    assert snapshots([shot_far], [frame], pool, {"A": "droite"}) == []


# --- R10 : analyse vidéo automatique sans codage ---------------------------

def test_automatic_video_observations_feed_the_report():
    from analytics.auto_bridge import observations_to_rows
    obs = [
        dict(second=10, event_type="possession_start", side="for", phase="power_play", counted=True, game_clock_seconds=470),
        dict(second=12, event_type="pass_complete", side="for", cap_number=4, receiver_cap_number=7, counted=True, game_clock_seconds=468),
        dict(second=15, event_type="goal", side="for", cap_number=7, zone="post_left", phase="power_play", counted=True, game_clock_seconds=465),
        dict(second=15.5, event_type="possession_end", side="for", possession_outcome="goal", counted=True),
        dict(second=30, event_type="shot_on_target", side="against", cap_number=9, zone="point", counted=True),
        dict(second=40, event_type="exclusion_earned", side="for", cap_number=4, counted=True),
        dict(second=41, event_type="turnover", side="unknown", counted=True),
        dict(second=42, event_type="goal", side="for", counted=False),
    ]
    rows, st = observations_to_rows(obs)
    assert st["equipe_inconnue"] == 1 and st["non_retenues"] == 1 and st["chrono_estime"] == 2
    html, err = generate_report(__import__("analytics.app_bridge", fromlist=["x"]).rows_to_csv(rows), team_names=("Granville", "CNM"))
    assert err == []
    parsed, _ = ev.load_events(__import__("analytics.app_bridge", fromlist=["x"]).rows_to_csv(rows))
    S = ev.compute(parsed, Pool())
    A, B = S["equipes"]["A"], S["equipes"]["B"]
    assert A["buts"] == 1 and A["sup_buts"] == 1 and A["possessions"] == 1
    assert A["passes"]["reussies"] == 1 and A["arrets"] == 1
    assert B["exclusions_commises"] == 1 and S["joueuses"][("A", "4")]["excl_provoquees"] == 1
    assert "1 – 0" in html


# --- R18 : qualité de l'analyse automatique (cas tirés du match GWP - Marseille) -------

def _obs(t, kind, side="unknown", cap=None, **kw):
    return dict(second=t, event_type=kind, side=side, cap_number=cap, counted=True, confidence=.9, **kw)


def test_side_inferred_from_game_rules_and_duplicates_removed():
    from analytics.auto_bridge import observations_to_rows
    obs = [
        _obs(577.0, "shot_on_target"), _obs(577.5, "save", "for"),                    # arrêt Granville -> tir Marseille
        _obs(1024.5, "shot_on_target", "against"), _obs(1025.0, "save"),              # tir Marseille -> arrêt Granville
        _obs(1050.5, "goal"), _obs(1060.0, "possession_start", "for"),                # relance Granville -> but Marseille
        _obs(2922.4, "shot_on_target", "for"), _obs(2922.8, "goal", "for"),           # tir + but même seconde -> un but
        _obs(3000.0, "goal", "for"), _obs(3000.5, "goal", "for"),                     # doublon exact
    ]
    rows, st = observations_to_rows(obs)
    assert st["equipe_deduite"] == 3 and st["doublons_retires"] == 2 and st.get("equipe_inconnue", 0) == 0
    shots = [r for r in rows if r["type"] == "tir"]
    assert sum(r["issue"] == "but" and r["equipe"] == "A" for r in shots) == 2
    assert sum(r["issue"] == "but" and r["equipe"] == "B" for r in shots) == 1
    assert not st["periodes_fiables"]


def test_video_timeline_mode_when_periods_unknown():
    from analytics.app_bridge import rows_to_csv
    from analytics.auto_bridge import observations_to_rows
    rows, _ = observations_to_rows([_obs(393.5, "goal", "against"), _obs(1716.8, "goal", "for"), _obs(3755.1, "goal", "against")])
    html, err = generate_report(rows_to_csv(rows), team_names=("Granville", "Marseille"), timeline="video")
    assert err == [] and "Dynamique par tranche de 10 min de vidéo" in html and "60-70 min" in html and "1 – 2" in html


def test_save_next_to_a_goal_keeps_unknown_side():
    from analytics.auto_bridge import infer_sides
    rows = [{'event_type': 'goal', 'second': 40, 'side': 'against'},
            {'event_type': 'save', 'second': 41, 'side': 'unknown'}]
    rows, n = infer_sides(rows)
    assert n == 0 and rows[1]['side'] == 'unknown'


def test_sanction_seen_from_both_sides_is_one_row():
    from analytics.auto_bridge import observations_to_rows
    ev = [{'event_type': 'exclusion_committed', 'side': 'for', 'second': 100, 'counted': True},
          {'event_type': 'exclusion_earned', 'side': 'against', 'second': 100, 'counted': True},
          {'event_type': 'penalty_earned', 'side': 'for', 'second': 200, 'counted': True}]
    rows, _ = observations_to_rows(ev)
    assert [(r['type'], r['equipe']) for r in rows] == [('exclusion', 'A'), ('penalty_concede', 'B')]
