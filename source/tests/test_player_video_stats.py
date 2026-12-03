"""Fiches joueuses : extraction par analyse, agrégation par match sans double comptage, parcours web."""
import json
from types import SimpleNamespace

import pytest

from tracking3d.ledger import aggregate, load_outputs, player_record


def _rec(match, start, end, fp="v1", created=0, **kw):
    base = dict(match_key=match, match_label=match, match_date="2026-11-29", video_fp=fp, seg_start=start, seg_end=end,
                created=created, presence_s=60.0, distance_m=50.0, possession_s=5.0, sprints=2, passes=3,
                passes_recues=2, pertes=1, tirs=2, tirs_cadres=1, buts=1, vitesse_max_ms=2.2, vitesse_moy_ms=0.8,
                pct_moitie_offensive=55.0, gemini={"foul": 1}, heatmap=[[1.0, 0.0], [0.0, 2.0]],
                shots=[{"x": 20.0, "y": 10.0, "but_y": 0.5, "but_z": 0.4, "issue": "but"}], path=[[0, 1, 1], [1, 2, 2]])
    base.update(kw)
    return base


def test_quarters_of_one_match_add_up_and_overlaps_count_once():
    recs = [_rec("m1", 0, 90, created=1), _rec("m1", 90, 180, created=2),
            _rec("m1", 0, 90, created=3, distance_m=70.0),          # ré-analyse du même passage : remplace
            _rec("m2", 0, 90, fp="v2", created=4, buts=0, tirs=1)]
    agg = aggregate(recs)
    assert agg["n_matches"] == 2
    m1 = next(m for m in agg["matches"] if m["match_key"] == "m1")
    assert m1["analyses"] == 2 and m1["presence_s"] == 120 and m1["distance_m"] == 120   # 70 (récent) + 50
    assert m1["buts"] == 2 and m1["gemini"]["foul"] == 2
    assert agg["average"]["buts"] == 1.0 and agg["totals"]["buts"] == 2
    assert agg["average"]["reussite_tir_pct"] == pytest.approx(100 * 2 / 5, abs=0.1)
    assert agg["average"]["distance_par_min"] == pytest.approx((120 + 50) / 180 * 60, abs=0.1)
    assert len(agg["shots"]) == 3 and agg["heatmap"][1][1] == 6.0


def test_player_record_from_pipeline_outputs(tmp_path):
    from tracking3d.calib_helpers_for_tests import run_small_pipeline
    out_dir, res = run_small_pipeline(tmp_path)
    out = load_outputs(out_dir)
    pid, row = next(iter(out["players"].items()))
    rec = player_record(pid, out, label=row["joueuse"], team_code="A", cap=7, attack_right=False, pool=(25, 20),
                        fusion_events=[])
    assert rec["presence_s"] > 0 and rec["distance_m"] >= 0
    assert len(rec["heatmap"]) == 20 and len(rec["heatmap"][0]) == 25
    assert sum(map(sum, rec["heatmap"])) == pytest.approx(rec["presence_s"], rel=0.35)
    assert rec["path"] and all(0 <= p[1] <= 25 and 0 <= p[2] <= 20 for p in rec["path"])


def test_actions_attributed_once_by_label_or_gemini_cap():
    out = {"players": {1: {"joueuse": "P?3", "temps_presence_s": "30"}}, "traj": {1: []}, "events": []}
    ev = [{"famille": "shot", "acteur": "P?3", "team": "A", "but": True, "cadre": True, "compte": True, "source": "both",
           "bonnet_gemini": 7, "gemini_type": "goal", "t_fichier": 3.0},
          {"famille": "autre", "acteur": "", "team": "A", "bonnet_gemini": 7, "compte": True, "source": "gemini",
           "gemini_type": "exclusion_committed"},
          {"famille": "shot", "acteur": "P?2", "team": "A", "bonnet_gemini": 7, "compte": True, "source": "both",
           "gemini_type": "shot_on_target"},                     # attribuée à la piste P?2, pas au bonnet 7
          {"famille": "pass", "acteur": "P?3", "team": "A", "compte": False, "source": "gemini"}]
    rec = player_record(1, out, label="P?3", team_code="A", cap=7, attack_right=True, fusion_events=ev)
    assert rec["tirs"] == 1 and rec["buts"] == 1 and rec["passes"] == 0
    assert rec["gemini"] == {"goal": 1, "exclusion_committed": 1}


# ---------------------------------------------------------------- parcours web complet
@pytest.fixture
def web(tmp_path, monkeypatch):
    from fastapi import FastAPI, Request
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session, sessionmaker
    from sqlalchemy.pool import StaticPool
    from starlette.middleware.sessions import SessionMiddleware
    from db import Base, get_db
    from models import OfficialDataSource, OfficialFixture, User
    from ffn_models import OfficialPlayerMatchStat
    import tracking3d_routes as tr
    import player_video_stats as pvs

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, future=True)
    monkeypatch.setattr(tr, "UPLOAD_ROOT", tmp_path / "uploads")
    # calibration automatique simulée (caméra de la vidéo synthétique) : aucune mesure manuelle
    import numpy as np
    import tracking3d.autocalib as ac
    from scipy.spatial.transform import Rotation as Rot
    from tracking3d.synthetic import look_at
    cam = look_at([12.5, -13.0, 9.0], [12.5, 9.5, 0.0], 615, (960, 540))

    def fake_auto(video, start_s=0.0, end_s=None, length=25.0, width=20.0, progress=None, **kw):
        rv = Rot.from_matrix(cam.R).as_rotvec()
        return ac.CameraTrack(np.array([start_s, end_s or 60.0]), np.array([rv, rv]), np.array([615.0, 615.0]),
                              np.asarray(cam.center, float), (960, 540), {"methode": "automatique (test)"})
    monkeypatch.setattr(ac, "auto_calibrate_long", fake_auto)
    monkeypatch.setattr(tr, "SESSION_FACTORY", factory)
    monkeypatch.setattr(tr, "RUN_SYNC", True)
    app = FastAPI()
    app.add_middleware(SessionMiddleware, secret_key="test-only")
    app.include_router(tr.router)
    app.include_router(pvs.router)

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
        src = OfficialDataSource(name="FFN Elite F 2026-2027", url="https://example.invalid")
        db.add(src); db.flush()
        db.add(OfficialFixture(source_id=src.id, external_key="leverade:999", competition="Elite F", season="2026-2027",
                               start_text="2026-11-29 18:00", home_team="Blancs", away_team="Bleus",
                               home_score=11, away_score=9, status="finished"))
        for n in range(1, 9):
            db.add(OfficialPlayerMatchStat(external_key="leverade:999", competition="Elite F", season="2026-2027",
                                           team_name="Blancs", player_name=f"Alice MARTIN{n}", cap_number=n, goals=n % 3))
            db.add(OfficialPlayerMatchStat(external_key="leverade:999", competition="Elite F", season="2026-2027",
                                           team_name="Bleus", player_name=f"Berthe DURAND{n}", cap_number=n, goals=0,
                                           exclusions=1))
        db.commit()
    yield TestClient(app), factory, tr, pvs
    engine.dispose()


def _analyse(client, tr, tmp_path, save=False, date=None):
    from tracking3d.synthetic import generate
    synth = tmp_path / "synth"
    if not (synth / "video.mp4").exists():
        generate(SimpleNamespace(out=str(synth), seconds=6, fps=25, width=960, height=540, focal=615,
                                 cam=[12.5, -13.0, 9.0], target=[12.5, 9.5, 0.0], seed=3))
    data = {"mode": "tracking", "title": "Q1", "team_a_name": "Blancs", "team_b_name": "Bleus"}
    if save:
        data["save_player_stats"] = "on"
    if date:
        data["match_date"] = date
    r = client.post("/tracking-3d/new", data=data,
                    files={"video": ("q1.mp4", (synth / "video.mp4").read_bytes(), "video/mp4")}, follow_redirects=False)
    job_id = int(r.headers["location"].split("/")[3])
    payload = {"start_s": 0, "end_s": 6, "ocr": False, "overlay": False, "team_a_name": "Blancs", "team_b_name": "Bleus"}
    assert client.post(f"/tracking-3d/jobs/{job_id}/start", json=payload).status_code == 200
    assert client.get(f"/tracking-3d/jobs/{job_id}/status").json()["status"] == "done"
    return job_id


def test_fully_automatic_identities_no_manual_step(web, tmp_path):
    client, factory, tr, pvs = web
    client.post("/test-login/1")
    job_id = _analyse(client, tr, tmp_path, save=True, date="2026-11-29")
    st = client.get(f"/tracking-3d/jobs/{job_id}/status").json()
    assert "automatiquement" in st["message"]
    # plus aucune page de validation manuelle
    assert client.get(f"/tracking-3d/jobs/{job_id}/joueuses").status_code in (404, 405)
    db = factory()
    rows = db.query(pvs.PlayerVideoMatchStat).filter_by(job_id=job_id).all()
    # sans numéro lisible (plan large), seules les gardiennes (une par équipe, bonnet rouge) sont prouvées
    assert rows and all("gardienne" in r.identity_source for r in rows)
    from models import PlayerIntelligenceProfile, User
    names = {db.get(PlayerIntelligenceProfile, r.profile_id).canonical_name for r in rows}
    assert names <= {"Alice Martin1", "Berthe Durand1"}
    assert all(r.match_key == "ffn:leverade:999" and r.cap_number == 1 for r in rows)
    teams = db.query(pvs.TeamVideoMatchStat).filter_by(job_id=job_id).all()
    assert {t.team_name for t in teams} == {"Blancs", "Bleus"}          # pistes anonymes comptées pour l'équipe
    profile_id = rows[0].profile_id
    db.close()
    rep = client.get(f"/tracking-3d/jobs/{job_id}")
    assert "AUTOMATIQUE" in rep.text and f"/profiles/players/{profile_id}" in rep.text and "Relier les bonnets" not in rep.text
    assert client.get("/stats/joueuses").status_code == 200

    # même vidéo, même passage, analysée une 2e fois : un seul match, une seule analyse comptée
    job2 = _analyse(client, tr, tmp_path, save=True, date="2026-11-29")
    db = factory()
    summary = pvs.profile_summary(db, profile_id, db.get(User, 1))
    assert summary["n_matches"] == 1 and summary["matches"][0]["analyses"] == 1
    from jinja2 import Environment, FileSystemLoader
    html = Environment(loader=FileSystemLoader("templates")).get_template("_player_video_stats.html").render(
        video_stats=summary, request=SimpleNamespace(query_params={}))
    assert "Moyennes sur 1 match" in html
    assert pvs.profile_summary(db, profile_id, db.get(User, 2)) is None      # privé
    db.close()


def test_without_option_nothing_is_saved(web, tmp_path):
    client, factory, tr, pvs = web
    client.post("/test-login/1")
    job_id = _analyse(client, tr, tmp_path, save=False, date="2026-11-29")
    db = factory()
    assert db.query(pvs.PlayerVideoMatchStat).filter_by(job_id=job_id).count() == 0
    db.close()


def test_identity_rules(web, tmp_path, monkeypatch):
    """Numéro lu sur le bonnet ou par Gemini + nom sur la feuille -> identifiée ; doublon de numéro ->
    la plus présente ; numéro absent de la feuille -> anonyme."""
    client, factory, tr, pvs = web
    import tracking3d.ledger as ledger
    players = {1: {"joueuse": "P3", "equipe": "Blancs", "numero": "3", "temps_presence_s": "50"},
               2: {"joueuse": "P?1", "equipe": "Blancs", "numero": "3", "temps_presence_s": "20"},
               3: {"joueuse": "P?2", "equipe": "Blancs", "numero": "", "temps_presence_s": "40"},
               4: {"joueuse": "D12", "equipe": "Bleus", "numero": "12", "temps_presence_s": "40"},
               5: {"joueuse": "GD", "equipe": "Bleus", "numero": "", "temps_presence_s": "60"}}
    monkeypatch.setattr(ledger, "load_outputs", lambda d: {"players": players, "traj": {}, "events": []})
    db = factory()
    from models import OfficialFixture, User
    job = SimpleNamespace(id=1, params_json="{}", team_a_name="Blancs", team_b_name="Bleus", token="x", mode="tracking")
    fixture = db.query(OfficialFixture).first()
    rows = pvs.resolve_identities(db, db.get(User, 1), job, fixture, {"identity_suggestions": {"P?2": 6}})
    by = {r["label"]: r for r in rows}
    assert by["P3"]["identified"] and by["P3"]["name"] == "Alice Martin3"
    assert not by["P?1"]["identified"]                    # même numéro, moins présente
    assert by["P?2"]["identified"] and by["P?2"]["name"] == "Alice Martin6" and "Gemini" in by["P?2"]["source"]
    assert not by["D12"]["identified"]                    # numéro absent de la feuille de match
    assert by["GD"]["identified"] and by["GD"]["name"] == "Berthe Durand1"
    db.close()


def test_match_found_without_any_input(web):
    client, factory, tr, pvs = web
    from datetime import date
    db = factory()
    job = SimpleNamespace(params_json="{}", mode="youtube", created_at=None, token="x", youtube_url="")
    names = {"A": "Bleus", "B": "Blancs"}                 # ordre inversé : toujours trouvé
    f, d = pvs.auto_match(db, job, names, today=date(2026, 12, 3))
    assert f is not None and f.external_key == "leverade:999" and d == "2026-11-29"
    f, _ = pvs.auto_match(db, job, names, today=date(2026, 12, 25))
    assert f is None                                      # trop loin : pas de rattachement hasardeux
    db.close()


def test_youtube_path_saves_gemini_caps_automatically(web, monkeypatch):
    client, factory, tr, pvs = web
    monkeypatch.setenv("AQUAMETRIC_VIDEO_ACTIONS", "1")
    monkeypatch.setenv("GEMINI_API_KEY", "fixture-not-a-real-key")
    import services.youtube_direct_actions as ytd
    from services.video_action_runner import normalize_observations

    def act(second, kind, side, cap):
        return {"second": second, "event_type": kind, "side": side, "cap_number": cap, "confidence": 0.9,
                "evidence": "geste et issue visibles", "team_evidence": "couleur du bonnet visible",
                "identity_evidence": "numéro lisible"}

    def fake(url, segment, *, team, opponent, timeout=85):
        acts = [act(5.0, "goal", "for", 7), act(20.0, "shot_off_target", "for", 7), act(30.0, "foul", "against", 4),
                act(40.0, "goal", "for", 11)]                          # n°11 absent de la feuille : ignoré
        return normalize_observations({"scene": "water_polo", "actions": acts, "summary": "séquence de test",
                                       "observability": [{"family": "shooting", "status": "visible", "reason": "plan large"}]}, segment)
    monkeypatch.setattr(ytd, "analyze_public_youtube_segment", fake)
    client.post("/test-login/1")
    r = client.post("/tracking-3d/new", data={"mode": "youtube", "team_a_name": "Blancs", "team_b_name": "Bleus",
                                               "youtube_url": "https://youtu.be/jEEIEG_NX58", "yt_start": "0",
                                               "yt_end": "0:50", "save_player_stats": "on", "match_date": "2026-11-29"},
                    follow_redirects=False)
    job_id = int(r.headers["location"].rstrip("/").split("/")[-1])
    db = factory()
    rows = db.query(pvs.PlayerVideoMatchStat).filter_by(job_id=job_id).all()
    st = client.get(f"/tracking-3d/jobs/{job_id}/status").json()
    fusion = client.get(f"/tracking-3d/jobs/{job_id}/fusion.json").json()
    assert rows, (st.get("gemini"), [(e["source"], e["team"], e["bonnet_gemini"], e["compte"]) for e in fusion["events"]])
    from models import PlayerIntelligenceProfile
    got = {db.get(PlayerIntelligenceProfile, r.profile_id).canonical_name: json.loads(r.data_json) for r in rows}
    assert set(got) == {"Alice Martin7", "Berthe Durand4"}
    assert got["Alice Martin7"]["buts"] == 1 and got["Alice Martin7"]["tirs"] == 2
    assert got["Berthe Durand4"]["gemini"] == {"foul": 1} and got["Alice Martin7"]["mesures_physiques"] is False
    db.close()
