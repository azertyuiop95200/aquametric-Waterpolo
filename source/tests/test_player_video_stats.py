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
    r = client.post("/tracking-3d/new", data={"mode": "tracking", "title": "Q1", "team_a_name": "Blancs", "team_b_name": "Bleus"},
                    files={"video": ("q1.mp4", (synth / "video.mp4").read_bytes(), "video/mp4")}, follow_redirects=False)
    job_id = int(r.headers["location"].split("/")[3])
    pts = json.loads((synth / "calib_points.json").read_text())
    body = {"points": [{"u": u, "v": v, "x": x, "y": y} for (u, v), (x, y) in zip(pts["image_points"], pts["pool_points"])],
            "length": 25, "width": 20}
    assert client.post(f"/tracking-3d/jobs/{job_id}/calibration", json=body).json()["ok"]
    payload = {"start_s": 0, "end_s": 6, "ocr": False, "overlay": False, "team_a_name": "Blancs", "team_b_name": "Bleus",
               "save_player_stats": save}
    if date:
        payload["match_date"] = date
    assert client.post(f"/tracking-3d/jobs/{job_id}/start", json=payload).status_code == 200
    assert client.get(f"/tracking-3d/jobs/{job_id}/status").json()["status"] == "done"
    return job_id


def _players(factory, tr, job_id):
    from tracking3d.ledger import load_outputs
    db = factory()
    try:
        job = db.get(tr.Tracking3DJob, job_id)
        return load_outputs(tr._dir(job) / "resultats")["players"]
    finally:
        db.close()


def test_link_save_profile_stats_without_duplicates(web, tmp_path):
    client, factory, tr, pvs = web
    client.post("/test-login/1")
    job_id = _analyse(client, tr, tmp_path)
    page = client.get(f"/tracking-3d/jobs/{job_id}/joueuses?date=2026-11-29")
    assert page.status_code == 200 and "leverade:999" in page.text and "Alice Martin3" in page.text
    players = _players(factory, tr, job_id)
    blancs = [pid for pid, r in players.items() if r["equipe"] == "Blancs"][:2]
    bleus = [pid for pid, r in players.items() if r["equipe"] == "Bleus"][:1]
    form = {"fixture": "leverade:999", "date": "2026-11-29"}
    for pid, cap, name, code in [(blancs[0], 3, "Alice Martin3", "A"), (blancs[1], 5, "Alice Martin5", "A"),
                                 (bleus[0], 4, "Berthe Durand4", "B")]:
        form.update({f"inc_{pid}": "on", f"cap_{pid}": str(cap), f"name_{pid}": name, f"team_{pid}": code})
    for _ in range(2):          # deux enregistrements de la même analyse : aucune ligne en double
        r = client.post(f"/tracking-3d/jobs/{job_id}/joueuses", data=form, follow_redirects=False)
        assert r.status_code == 303 and "enregistrees=3" in r.headers["location"]
    db = factory()
    rows = db.query(pvs.PlayerVideoMatchStat).filter_by(job_id=job_id).all()
    assert len(rows) == 3 and {r.match_key for r in rows} == {"ffn:leverade:999"}
    a3 = next(r for r in rows if r.cap_number == 3)
    assert a3.official_goals == 0 and a3.competition == "Elite F" and a3.season == "2026-2027"
    b4 = next(r for r in rows if r.cap_number == 4)
    assert b4.official_exclusions == 1
    data = json.loads(a3.data_json)
    assert data["presence_s"] > 0 and len(data["heatmap"]) == 20
    profile_id = a3.profile_id
    teams = db.query(pvs.TeamVideoMatchStat).filter_by(job_id=job_id).all()
    assert {t.team_name for t in teams} == {"Blancs", "Bleus"}
    db.close()
    rep = client.get(f"/tracking-3d/jobs/{job_id}")
    assert "Alice Martin3" in rep.text and f"/profiles/players/{profile_id}" in rep.text
    stats = client.get("/stats/joueuses?competition=Elite+F")
    assert stats.status_code == 200 and "Alice Martin5" in stats.text and "Bleus" in stats.text

    # même vidéo, même passage, analysée une deuxième fois : un seul match, une seule analyse comptée
    job2 = _analyse(client, tr, tmp_path)
    players2 = _players(factory, tr, job2)
    pid2 = [pid for pid, r in players2.items() if r["equipe"] == "Blancs"][0]
    client.post(f"/tracking-3d/jobs/{job2}/joueuses", data={"fixture": "leverade:999", f"inc_{pid2}": "on",
                                                            f"cap_{pid2}": "3", f"name_{pid2}": "Alice Martin3",
                                                            f"team_{pid2}": "A"})
    db = factory()
    from models import User
    summary = pvs.profile_summary(db, profile_id, db.get(User, 1))
    assert summary["n_matches"] == 1 and summary["matches"][0]["analyses"] == 1
    assert "<svg" in summary["svg"]
    from jinja2 import Environment, FileSystemLoader
    env = Environment(loader=FileSystemLoader("templates"))
    html = env.get_template("_player_video_stats.html").render(video_stats=summary,
                                                                request=SimpleNamespace(query_params={}))
    assert "Moyennes sur 1 match" in html and "Détail par match" in html
    # une autre utilisatrice ne voit rien
    assert pvs.profile_summary(db, profile_id, db.get(User, 2)) is None
    db.close()
    client.post("/test-login/2")
    assert client.get(f"/tracking-3d/jobs/{job_id}/joueuses").status_code == 404
    assert "Alice Martin3" not in client.get("/stats/joueuses").text


def test_auto_save_option_records_only_confident_identities(web, tmp_path, monkeypatch):
    client, factory, tr, pvs = web
    original = pvs.proposals

    def confident(db, owner, job, fixture, fusion):
        rows = original(db, owner, job, fixture, fusion)
        for k, r in enumerate([r for r in rows if r["team_code"] == "A"][:2]):   # deux numéros « lus »
            r.update(cap=k + 2, cap_source="lu sur le bonnet", name=f"Alice Martin{k + 2}",
                     name_source="feuille de match FFN", confident=True)
        return rows
    monkeypatch.setattr(pvs, "proposals", confident)
    client.post("/test-login/1")
    job_id = _analyse(client, tr, tmp_path, save=True, date="2026-11-29")
    st = client.get(f"/tracking-3d/jobs/{job_id}/status").json()
    assert "enregistrée" in st["message"]
    db = factory()
    rows = db.query(pvs.PlayerVideoMatchStat).filter_by(job_id=job_id).all()
    assert len(rows) == 2 and all(r.match_key == "ffn:leverade:999" for r in rows)
    assert all(r.identity_source.startswith("auto") for r in rows)
    db.close()
