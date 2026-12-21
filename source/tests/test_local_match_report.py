"""Logiciel local : match complet en un clic (couleurs devinées, file automatique, rapport du match)."""
import json

import pytest

from match_report import consolidate

CAP = {"blanc": [[0, 0, 185, 179, 60, 255]], "bleu": [[100, 120, 60, 128, 255, 255]],
       "bleu_fonce": [[100, 80, 25, 130, 255, 140]], "noir": [[0, 0, 0, 179, 255, 55]],
       "vert": [[40, 80, 60, 76, 255, 255]], "jaune": [[18, 80, 110, 35, 255, 255]]}
BALL = {"jaune": [[18, 110, 120, 34, 255, 255]], "rose": [[145, 50, 90, 172, 255, 255]]}


def _resume(dur, poss_a, poss_b, players):
    return {"duree_s": dur, "ballon_detecte_pct": 80.0, "calibration": {"methode": "automatique", "erreur_m_approx": 0.4},
            "possession_equipes": {"Jaunes": {"temps_s": poss_a}, "Bleus": {"temps_s": poss_b}}, "joueuses": players}


def _p(team, num, pres, dist, vmax=1.8, sprints=1, poss=2.0):
    return {"equipe": team, "numero": num, "temps_presence_s": pres, "distance_m": dist, "vitesse_max_ms": vmax,
            "nb_sprints_>2ms": sprints, "temps_possession_s": poss}


def test_consolidate_sums_quarters_and_never_merges_unnumbered_tracks():
    q1 = {"label": "Q1", "status": "done", "duration_s": 480, "resume": _resume(480, 100, 60, [
        _p("Jaunes", 7, 400, 500), _p("Jaunes", None, 300, 350), _p("Bleus", 4, 420, 520, vmax=2.4)]),
        "events": [{"type": "passe", "equipe": "A"}, {"type": "tir", "equipe": "A"}, {"type": "passe", "equipe": "B"},
                   {"type": "perte/interception", "equipe": "B"}]}
    q2 = {"label": "Q2", "status": "done", "resume": _resume(470, 50, 90, [
        _p("Jaunes", 7, 380, 450, vmax=2.1, sprints=2), _p("Jaunes", None, 200, 220)]),
        "events": [{"type": "tir", "equipe": "B", "t_debut_s": "12.5", "de": "D4"}], "duration_s": 470}
    q3 = {"label": "Q3", "status": "error", "message": "calibration automatique impossible", "resume": None, "events": []}
    q4 = {"label": "Q4", "status": "running", "progress": 40, "resume": None, "events": []}
    d = consolidate([q1, q2, q3, q4], {"A": "Jaunes", "B": "Bleus"})
    a, b = d["teams"]
    assert (a["passes"], a["tirs"], a["pertes"]) == (1, 1, 0) and (b["passes"], b["tirs"], b["pertes"]) == (1, 1, 1)
    assert a["possession_s"] == 150 and b["possession_s"] == 150 and a["possession_pct"] == 50.0
    assert a["distance_m"] == 500 + 350 + 450 + 220 and a["pistes"] == 4 and a["identifiees"] == 2
    n7 = next(p for p in d["players"] if p["numero"] == 7)
    assert n7["quarts"] == ["Q1", "Q2"] and n7["distance_m"] == 950 and n7["vitesse_max_ms"] == 2.1 and n7["sprints"] == 3
    assert n7["presence_min"] == round(780 / 60, 1) and n7["distance_par_min"] == round(950 / 13, 1)
    assert len(d["players"]) == 2                      # pistes sans numéro jamais cumulées
    assert d["done"] == 2 and d["total"] == 4 and d["pending"] == ["Q4"] and not d["complete"]
    assert any("Q3" in w and "pas de résultat" in w and "calibration impossible" in w for w in d["warnings"])
    assert d["synthese"] and d["synthese"][0].startswith("2 quart-temps sur 4")
    assert d["quarters"][2]["ok"] is False and d["quarters"][0]["tirs"] == 1
    # une seule chronologie pour tout le match : le tir du 2e fichier tombe après les 480 s du 1er
    tir_b = [e for e in d["timeline"] if e["equipe"] == "Bleus" and e["type"] == "tir"]
    assert tir_b and tir_b[0]["t_match_s"] == 492.5 and tir_b[0]["partie"] == "Q2"
    assert [e["t_match_s"] for e in d["timeline"]] == sorted(e["t_match_s"] for e in d["timeline"])


def test_report_rejects_impossible_actions_and_explains_unmeasured_values():
    ev = [{"type": "passe", "equipe": "A", "de": "P?136", "vers": "P?136", "vitesse_kmh": "45"},   # à soi-même
          {"type": "passe", "equipe": "A", "de": "D7", "vers": "D8", "vitesse_kmh": "225.7"},       # impossible
          {"type": "passe", "equipe": "B", "de": "P?3", "vers": "D9", "vitesse_kmh": "40", "t_debut_s": "5"},
          {"type": "tir", "equipe": "A", "de": "D7", "vitesse_kmh": "72", "t_debut_s": "9"}]
    r = _resume(780, 3.7, 2.2, [_p("Jaunes", 7, 20, 17, vmax=3.1), _p("Bleus", 9, 300, 200, vmax=3.1)])
    r["ballon_detecte_pct"] = 22.6
    r["calibration"]["erreur_m_approx"] = 1.13
    q2 = {"label": "Q2", "status": "error", "message": "Échec de l'analyse : OpenCV(4.14.0) alloc.cpp:73: error: "
          "(-4:Insufficient memory) Failed to allocate 1967826190674969 bytes", "resume": None, "events": []}
    d = consolidate([{"label": "Q1", "status": "done", "duration_s": 780, "resume": r, "events": ev}, q2],
                    {"A": "Jaunes", "B": "Bleus"})
    a, b = d["teams"]
    assert d["rejetees"] == 2 and a["passes"] == 0 and b["passes"] == 1 and a["tirs"] == 1
    assert a["possession_pct"] is None                     # 6 s de possession : non mesurée, pas « 63 % »
    # R75 : une joueuse qui a une action attribuée figure aussi dans le tableau par joueuse
    assert [p["numero"] for p in d["players"]] == [7, 9] and d["players"][1]["suivi_incertain"]
    assert d["timeline"][0]["de"] == "?" and d["timeline"][0]["vers"] == "n°9"
    assert d["quarters"][1]["message"] == "erreur technique (mémoire), corrigée : à relancer"
    assert not any("OpenCV" in w or "alloc" in w for w in d["warnings"])
    txt = " ".join(d["synthese"])
    assert "Possession du ballon non mesurée" in txt and "candidats à vérifier" in txt and "± 1.1 m" in txt


def test_autocolors_finds_synthetic_caps_and_ball(tmp_path):
    from tests.test_tracking3d_v1 import _synth
    from tracking3d.autocolors import choose, infer_colors
    from tracking3d.colors import BALL_COLORS, CAP_COLORS
    out = _synth(tmp_path, seconds=4)
    r = infer_colors(out / "video.mp4", CAP_COLORS, BALL_COLORS)      # plages réellement utilisées
    assert {r["team_a_color"], r["team_b_color"]} == {"blanc", "bleu"}
    assert r["ball_color"] == "jaune" and r["confidence"] in ("bonne", "moyenne")
    # deux bleus voisins ne sont jamais choisis ensemble ; bonnets jaunes -> ballon d'une autre couleur
    c = choose({"bleu": 50, "bleu_fonce": 45, "jaune": 30, "blanc": 0, "noir": 0, "vert": 0}, {"jaune": 40, "rose": 5})
    assert {c["team_a_color"], c["team_b_color"]} == {"bleu", "jaune"} and c["ball_color"] == "rose"
    # « bleu foncé » (large : ombres, lignes du fond) cède la place au bleu s'il est assez présent…
    c = choose({"bleu": 130, "bleu_fonce": 350, "blanc": 290, "jaune": 0, "noir": 0, "vert": 0}, {"jaune": 20, "rose": 0})
    assert {c["team_a_color"], c["team_b_color"]} == {"blanc", "bleu"}
    # … mais reste choisi pour de vrais bonnets marine, que la plage « bleu » ne voit presque pas
    c = choose({"bleu": 40, "bleu_fonce": 350, "jaune": 300, "blanc": 0, "noir": 0, "vert": 0}, {"jaune": 0, "rose": 30})
    assert {c["team_a_color"], c["team_b_color"]} == {"bleu_fonce", "jaune"} and c["ball_color"] == "rose"


@pytest.fixture
def local_web(tmp_path, monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session, sessionmaker
    from sqlalchemy.pool import StaticPool
    from starlette.middleware.sessions import SessionMiddleware
    from db import Base, get_db
    import local_start_routes as ls
    import tracking3d_routes as tr

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, future=True)
    monkeypatch.setattr(tr, "UPLOAD_ROOT", tmp_path / "uploads")
    monkeypatch.setattr(tr, "SESSION_FACTORY", factory)
    monkeypatch.setattr(tr, "RUN_SYNC", False)
    started = []
    monkeypatch.setattr(tr.EXECUTOR, "submit", lambda fn, job_id: started.append(job_id))
    app = FastAPI()
    app.add_middleware(SessionMiddleware, secret_key="test-only")
    app.include_router(ls.router)
    app.include_router(tr.router)

    def database():
        with Session(engine) as db:
            yield db
    app.dependency_overrides[get_db] = database
    return TestClient(app), factory, started


def test_one_click_match_queues_quarters_with_detected_colors_and_builds_report(local_web, tmp_path):
    from tests.test_tracking3d_v1 import _synth
    import tracking3d_routes as tr
    client, factory, started = local_web
    out = _synth(tmp_path, seconds=3)
    vids = []
    other = _synth(tmp_path / "q2", seconds=4)  # P1-295 : deux quart-temps au contenu distinct (copie = doublon refusé)
    for q, src in (("Q1", out), ("Q2", other)):
        p = tmp_path / "match" / f"GWP CNM {q}.mp4"
        p.parent.mkdir(exist_ok=True)
        p.write_bytes((src / "video.mp4").read_bytes())
        vids.append(str(p))
    r = client.post("/analyser/local", data={"video_path": vids}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/analyser/match/")
    mid = int(r.headers["location"].rsplit("/", 1)[1])
    assert len(started) == 2                           # mis en file sans écran de réglages
    with factory() as db:
        jobs = [db.get(tr.Tracking3DJob, i) for i in started]
        params = [json.loads(j.params_json) for j in jobs]
    assert all({p["team_a_color"], p["team_b_color"]} == {"blanc", "bleu"} for p in params)
    assert all(p["ball_color"] == "jaune" and p["pool_length"] == 25 for p in params)
    assert {jobs[0].team_a_name, jobs[0].team_b_name} == {"Bonnets blancs", "Bonnets bleus"}

    # Q1 terminé (résultats d'une vraie analyse synthétique), Q2 en échec
    res = tr._dir(jobs[0]) / "resultats"
    res.mkdir(parents=True, exist_ok=True)
    resume = {"duree_s": 3.0, "ballon_detecte_pct": 90.0, "calibration": {"methode": "automatique"},
              "possession_equipes": {jobs[0].team_a_name: {"temps_s": 1.0}}, "joueuses": [
                  {"equipe": jobs[0].team_a_name, "numero": 5, "temps_presence_s": 90.0, "distance_m": 4.0,
                   "vitesse_max_ms": 1.5, "nb_sprints_>2ms": 0, "temps_possession_s": 1.0}]}
    (res / "resume.json").write_text(json.dumps(resume), encoding="utf-8")
    (res / "evenements.csv").write_text("type;equipe\npasse;A\n", encoding="utf-8")
    with factory() as db:
        a = db.get(tr.Tracking3DJob, jobs[0].id); a.status = "done"
        b = db.get(tr.Tracking3DJob, jobs[1].id); b.status, b.message = "error", "calibration automatique impossible"
        db.commit()
    page = client.get(f"/analyser/match/{mid}")
    assert page.status_code == 200 and "Q1" in page.text and "Q2" in page.text and "Échec" in page.text
    data = client.get(f"/analyser/match/{mid}/donnees.json").json()
    assert data["done"] == 1 and data["teams"][0]["passes"] == 1 and data["players"][0]["numero"] == 5
    assert client.get("/analyser").status_code == 200 and "Rapport du match" in client.get("/analyser").text


def test_existing_analyses_can_be_grouped_into_one_match(local_web, tmp_path):
    from tests.test_tracking3d_v1 import _synth
    client, factory, started = local_web
    out = _synth(tmp_path, seconds=3)
    p = tmp_path / "m" / "Q3.mp4"
    p.parent.mkdir()
    p.write_bytes((out / "video.mp4").read_bytes())
    client.post("/analyser/local", data={"video_path": [str(p)]}, follow_redirects=False)
    r = client.post("/analyser/match/regrouper", data={"job_id": started}, follow_redirects=False)
    assert r.status_code == 303
    data = client.get(r.headers["location"] + "/donnees.json").json()
    assert data["total"] == 1 and data["quarters"][0]["label"] == "Q3" and data["colors"]["team_a_color"] in CAP


def test_tracking3d_page_takes_several_files_and_gives_one_match(local_web, tmp_path, monkeypatch):
    from tests.test_tracking3d_v1 import _synth
    client, factory, started = local_web
    monkeypatch.setenv("AQUAMETRIC_LOCAL", "1")
    assert client.get("/analyser").status_code == 200          # session locale ouverte automatiquement
    assert 'multiple' in client.get("/tracking-3d").text
    data = {2: (_synth(tmp_path, seconds=3) / "video.mp4").read_bytes(),  # P1-295 : contenus distincts
            1: (_synth(tmp_path / "q1", seconds=4) / "video.mp4").read_bytes()}
    files = [("video", (f"GWP CNM Q{i}.mp4", data[i], "video/mp4")) for i in (2, 1)]
    r = client.post("/tracking-3d/new", data={"mode": "tracking", "title": "Granville – Lille",
                                              "team_a_name": "Blancs", "team_b_name": "Bleus"},
                    files=files, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/analyser/match/")
    assert len(started) == 2
    m = client.get(r.headers["location"] + "/donnees.json").json()
    assert m["title"].startswith("Granville – Lille") and [q["label"] for q in m["quarters"]] == ["Q1", "Q2"]


def test_interrupted_analyses_resume_after_restart(local_web, tmp_path):
    from tests.test_tracking3d_v1 import _synth
    import tracking3d_routes as tr
    client, factory, started = local_web
    p = tmp_path / "m" / "Q1.mp4"
    p.parent.mkdir()
    p.write_bytes((_synth(tmp_path, seconds=3) / "video.mp4").read_bytes())
    r = client.post("/analyser/local", data={"video_path": [str(p)]}, follow_redirects=False)
    match_url = r.headers["location"]
    job_id = started[-1]
    tr._ACTIVE.clear()                                   # le logiciel a redémarré : file vide
    started.clear()
    assert client.get("/analyser").status_code == 200
    assert started == []                                 # l'accueil ne relance rien (on peut d'abord arrêter)
    assert client.get(match_url).status_code == 200
    # R45 : plus de reprise automatique (relances successives = PC saturé) ; l'interruption est dite, relance à la main
    assert started == []
    with factory() as db:
        job = db.get(tr.Tracking3DJob, job_id)
        assert job.status == "error" and "interrompue" in job.message and "Relancer" in job.message
    started.clear()
    client.get(match_url)
    assert started == []                                 # pas relancée deux fois
    # « Arrêter » : une analyse arrêtée n'est ni lancée ni reprise
    with factory() as db:
        db.get(tr.Tracking3DJob, job_id).status = "queued"
        db.commit()
    tr._ACTIVE.clear()
    assert client.post(f"/tracking-3d/jobs/{job_id}/stop").json()["status"] == "stopped"
    client.get(match_url)
    assert started == []


def test_diagnostic_image_on_real_video_job(local_web, tmp_path, monkeypatch):
    from tests.test_tracking3d_v1 import _synth, _fake_autocalib
    import tracking3d_routes as tr
    import tracking3d.autocalib as ac
    client, factory, started = local_web
    out = _synth(tmp_path, seconds=3)
    p = tmp_path / "m" / "Q1.mp4"
    p.parent.mkdir()
    p.write_bytes((out / "video.mp4").read_bytes())
    client.post("/analyser/local", data={"video_path": [str(p)]}, follow_redirects=False)
    job_id = started[-1]
    r = client.get(f"/tracking-3d/jobs/{job_id}/diagnostic?t=1")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"     # sans calibration : message
    _fake_autocalib(monkeypatch, out)
    with factory() as db:
        job = db.get(tr.Tracking3DJob, job_id)
        track = ac.auto_calibrate_long(p, 0.0, 3.0)
        (tr._dir(job) / "camera_track.json").write_text(json.dumps(track.to_dict()), encoding="utf-8")
    for q in ("", "&masque=A"):
        r = client.get(f"/tracking-3d/jobs/{job_id}/diagnostic?t=1{q}")
        assert r.status_code == 200 and r.content[:2] == b"\xff\xd8"


def test_match_report_is_downloadable_with_csv(local_web, tmp_path):
    from tests.test_tracking3d_v1 import _synth
    import tracking3d_routes as tr
    client, factory, started = local_web
    p = tmp_path / "m" / "Q1.mp4"
    p.parent.mkdir()
    p.write_bytes((_synth(tmp_path, seconds=3) / "video.mp4").read_bytes())
    r = client.post("/analyser/local", data={"video_path": [str(p)]}, follow_redirects=False)
    mid = r.headers["location"].rsplit("/", 1)[1]
    with factory() as db:
        job = db.get(tr.Tracking3DJob, started[-1])
        res = tr._dir(job) / "resultats"
        res.mkdir(parents=True, exist_ok=True)
        (res / "resume.json").write_text(json.dumps({"duree_s": 3.0, "joueuses": [
            {"equipe": job.team_a_name, "numero": 7, "temps_presence_s": 90, "distance_m": 4}]}), encoding="utf-8")
        (res / "evenements.csv").write_text("type;equipe;t_debut_s\ntir;A;1.0\n", encoding="utf-8")
        (res / "tactique.json").write_text(json.dumps({"observations": ["Zone pressing majoritaire"],
                                                       "couverture_pct": 80}), encoding="utf-8")
        (res / "rapport_tactique.html").write_text("<html>tactique</html>", encoding="utf-8")
        job.status = "done"
        db.commit()
    page = client.get(f"/analyser/match/{mid}")
    assert "Télécharger le rapport du match" in page.text and "Par quart-temps" in page.text
    assert "match entier" in page.text
    dl = client.get(f"/analyser/match/{mid}/rapport.html")
    assert dl.status_code == 200 and "attachment" in dl.headers["content-disposition"]
    assert "Par quart-temps" in dl.text and "Télécharger le rapport" not in dl.text
    j = client.get(f"/analyser/match/{mid}/joueuses.csv")
    assert j.status_code == 200 and "numero" in j.text and ";7;" in j.text
    c = client.get(f"/analyser/match/{mid}/chronologie.csv")
    assert "tir" in c.text
    t = client.get(f"/tracking-3d/jobs/{started[-1]}/files/rapport_tactique.html")
    assert t.status_code == 200 and "attachment" in t.headers["content-disposition"]


def test_consolidate_keeps_unmeasured_max_speed_empty():
    """P1-99 : une joueuse sans vitesse mesurée dans aucun quart n'a pas « 0,0 m/s » de vitesse max."""
    q1 = {"label": "Q1", "status": "done", "duration_s": 480,
          "resume": _resume(480, 10, 10, [_p("Jaunes", 7, 400, 0, vmax=None), _p("Bleus", 4, 400, 300, vmax=1.9)])}
    q2 = {"label": "Q2", "status": "done", "duration_s": 480,
          "resume": _resume(480, 10, 10, [_p("Bleus", 4, 400, 300, vmax=None)])}
    d = consolidate([q1, q2], {"A": "Jaunes", "B": "Bleus"})
    speeds = {p["numero"]: p["vitesse_max_ms"] for p in d["players"]}
    assert speeds == {7: None, 4: 1.9}


def test_report_folder_next_to_videos_with_quarter_reports_and_review(local_web, tmp_path):
    from tests.test_tracking3d_v1 import _synth
    import tracking3d_routes as tr
    from report_export import default_dest
    client, factory, started = local_web
    season = tmp_path / "Granville 2025 - 2026"
    vdir = season / "Kit_Granville_Windows" / "GWP CNM"
    vdir.mkdir(parents=True)
    # P1-295 : deux quart-temps au contenu distinct (la même vidéo choisie deux fois est refusée)
    for q, sec in (("Q1", 3), ("Q2", 4)):
        (vdir / f"{q}.mp4").write_bytes((_synth(tmp_path / q, seconds=sec) / "video.mp4").read_bytes())
    assert default_dest(vdir) == season / "Rapport_GWP_CNM"
    r = client.post("/analyser/local", data={"video_path": [str(vdir / "Q1.mp4"), str(vdir / "Q2.mp4")]},
                    follow_redirects=False)
    mid = r.headers["location"].rsplit("/", 1)[1]
    with factory() as db:
        job = db.get(tr.Tracking3DJob, started[0])
        res = tr._dir(job) / "resultats"
        res.mkdir(parents=True, exist_ok=True)
        (res / "resume.json").write_text(json.dumps({"duree_s": 3.0, "joueuses": [
            {"equipe": job.team_a_name, "numero": 7, "temps_presence_s": 90, "distance_m": 4}]}), encoding="utf-8")
        (res / "evenements.csv").write_text("type;equipe;t_debut_s\ntir;A;1.0\n", encoding="utf-8")
        (res / "scene3d.json").write_text(json.dumps({"pool": {"length": 25, "width": 20}, "fps": 5, "frames": []}),
                                          encoding="utf-8")
        (res / "rapport_tactique.html").write_text("<html>tactique</html>", encoding="utf-8")
        job.status = "done"
        db.commit()
    assert client.get(f"/analyser/match/{mid}").status_code == 200
    dest = season / "Rapport_GWP_CNM"
    for f in ("00_LISEZ-MOI.html", "00_LISEZ-MOI.md", "Q1/rapport.html", "Q1/visualiseur_3d.html",
              "Q1/rapport_tactique.html", "Q1/scene3d.json", "Q1/donnees/resume.json", "Q1/donnees/evenements.csv"):
        assert (dest / f).exists(), f
    q1 = (dest / "Q1" / "rapport.html").read_text(encoding="utf-8")
    assert "Rapport du quart-temps Q1" in q1 and 'href="visualiseur_3d.html"' in q1 and "/analyser" not in q1
    assert "base64," not in q1                          # cartes en fichiers à côté : rapport léger
    assert not (dest / "Q2").exists() and not list(dest.rglob("*.mp4"))     # vidéos jamais copiées
    lst = client.get(f"/analyser/match/{mid}/export/Q1").json()
    assert any(x["nom"] == "rapport.html" for x in lst["contenu"])
    assert client.get(f"/analyser/match/{mid}/export/Q1/rapport.html").status_code == 200
    assert client.get(f"/analyser/match/{mid}/export/../../x").status_code in (400, 404, 422)
    w = client.post(f"/analyser/match/{mid}/controle/Q1", json={"texte": "# Contrôle Q1\n\nVerdict : PARTIEL\n"})
    assert w.status_code == 200
    assert (dest / "Q1" / "controle_qualite.md").exists()
    assert "PARTIEL" in (dest / "00_LISEZ-MOI.md").read_text(encoding="utf-8")


def test_restart_during_annotated_video_keeps_finished_results(local_web, tmp_path):
    from tests.test_tracking3d_v1 import _synth
    import tracking3d_routes as tr
    client, factory, started = local_web
    p = tmp_path / "m2" / "Q1.mp4"
    p.parent.mkdir()
    p.write_bytes((_synth(tmp_path, seconds=3) / "video.mp4").read_bytes())
    client.post("/analyser/local", data={"video_path": [str(p)]}, follow_redirects=False)
    jid = started[-1]
    tr._ACTIVE.discard(jid)
    with factory() as db:
        job = db.get(tr.Tracking3DJob, jid)
        res = tr._dir(job) / "resultats"
        res.mkdir(parents=True, exist_ok=True)
        (res / "resume.json").write_text("{}", encoding="utf-8")
        (res / "scene3d.json").write_text("{}", encoding="utf-8")
        job.status, job.progress = "running", 96
        db.commit()
        n0 = len(started)
        tr.resume_interrupted(db, job.owner_id)
        assert db.get(tr.Tracking3DJob, jid).status == "done" and len(started) == n0
