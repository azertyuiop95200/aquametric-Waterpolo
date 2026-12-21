"""P1-849 : analyse coupée par un redémarrage du serveur, reprise au démarrage suivant."""
import json
import os
import time
import uuid

import pytest
from fastapi.testclient import TestClient

import analysis_product_routes
import main
import video_action_routes as routes
from db import SessionLocal
from models import AnalysisJob, Club, Match, Team, User
from services import analysis_resume as resume


@pytest.fixture()
def uploads(monkeypatch, tmp_path):
    monkeypatch.setattr(analysis_product_routes, "UPLOAD_DIR", tmp_path)
    return tmp_path


@pytest.fixture()
def runs(monkeypatch):
    calls = []
    for kind in ("upload_analysis_background", "upload_parts_background", "append_parts_background"):
        monkeypatch.setattr(routes, kind, lambda *a, _k=kind: calls.append((_k.split("_")[1], a)))
    return calls


def _job(status="running", video=""):
    with SessionLocal() as db:
        user = User(name="R", email=f"reprise-{uuid.uuid4().hex}@example.com", password_hash="x")
        club = Club(name=f"C{uuid.uuid4().hex[:6]}")
        db.add_all([user, club]); db.flush()
        team = Team(name="Granville", club_id=club.id, owner_id=user.id)
        db.add(team); db.flush()
        match = Match(owner_id=user.id, team_id=team.id, opponent="Sète", video_source="upload", video_path=video,
                      status="analysis_running")
        db.add(match); db.flush()
        job = AnalysisJob(match_id=match.id, stage="video_workflow", status=status, progress=40, message="En cours")
        db.add(job); db.commit()
        return match.id, job.id


def _dead_server(uploads, job, match, kind, age=3600, **details):
    path = uploads / ".travaux" / f"job_{job}.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps({"process": "ancien", "job_id": job, "match_id": match, "kind": kind, "resumes": 0,
                                **details}), encoding="utf-8")
    os.utime(path, (time.time() - age,) * 2)
    return path


def _get(model, ident):
    with SessionLocal() as db:
        return db.get(model, ident)


def _resume(uploads):
    count = resume.resume_all(uploads, sleep=lambda s: time.sleep(min(s, 0.05)))
    time.sleep(0.05)
    return count


def test_single_video_analysis_starts_again(uploads, runs):
    (uploads / "v.mp4").write_bytes(b"v")
    match, job = _job(video="v.mp4")
    path = _dead_server(uploads, job, match, "analysis", audio=False)
    assert _resume(uploads) == 1
    assert runs == [("analysis", (match, job, False))]
    row = _get(AnalysisJob, job)
    assert row.status == "queued" and "Reprise automatique" in row.message
    assert json.loads(path.read_text())["resumes"] == 1
    assert _resume(uploads) == 0  # reprise par CE processus : pas une seconde fois


def test_parts_not_yet_assembled_are_not_lost(uploads, runs):
    for name in ("a.mp4", "b.mp4"):
        (uploads / name).write_bytes(b"v")
    match, job = _job(status="queued")
    path = _dead_server(uploads, job, match, "parts", parts=["a.mp4", "b.mkv"], names=["Q1.mp4", "Q2.mkv"], audio=True)
    _resume(uploads)  # b.mkv déjà converti en b.mp4 quand le serveur s'est arrêté
    assert runs == [("parts", (match, job, ["a.mp4", "b.mp4"], ["Q1.mp4", "Q2.mkv"], True))]
    assert json.loads(path.read_text())["resumes"] == 0  # en attente : ce n'est pas elle qui a arrêté le serveur


def test_append_keeps_its_position_and_finished_assembly_goes_on_with_the_analysis(uploads, runs):
    (uploads / "v.mp4").write_bytes(b"v"); (uploads / "c.mp4").write_bytes(b"v")
    match, job = _job(video="v.mp4")
    _dead_server(uploads, job, match, "append", parts=["c.mp4"], names=["Q3.mp4"], audio=True, position=1)
    _resume(uploads)
    assert runs == [("parts", (match, job, ["c.mp4"], ["Q3.mp4"], True, 1))]
    runs.clear()
    (uploads / "c.mp4").unlink()  # assemblage fini, partie effacée : seule l'analyse restait à faire
    _dead_server(uploads, job, match, "append", parts=["c.mp4"], names=["Q3.mp4"], audio=True, position=1)
    _resume(uploads)
    assert runs == [("analysis", (match, job, True))]


def test_missing_files_are_said_and_nothing_is_started(uploads, runs):
    (uploads / "a.mp4").write_bytes(b"v")
    match, job = _job()
    path = _dead_server(uploads, job, match, "parts", parts=["a.mp4", "b.mp4"], names=["Q1.mp4", "Q2.mp4"])
    gone, gone_job = _job(video="absente.mp4")
    _dead_server(uploads, gone_job, gone, "analysis")
    assert _resume(uploads) == 0 and not runs
    row = _get(AnalysisJob, job)
    assert row.status == "failed" and "importe de nouveau" in row.message
    assert "importe-le de nouveau" in _get(AnalysisJob, gone_job).message
    assert _get(Match, match).status == "analysis_failed"
    assert not path.exists() and not (uploads / "a.mp4").exists()


def test_analysis_that_kills_the_server_is_not_repeated_forever(uploads, runs):
    (uploads / "v.mp4").write_bytes(b"v")
    match, job = _job(video="v.mp4")
    path = _dead_server(uploads, job, match, "analysis", resumes=resume.MAX_RESUMES)
    assert _resume(uploads) == 0 and not runs and not path.exists()
    row = _get(AnalysisJob, job)
    assert row.status == "failed" and "plusieurs fois" in row.message
    assert (uploads / "v.mp4").exists()


def test_deleted_match_or_finished_job_leaves_nothing(uploads, runs):
    (uploads / "a.mp4").write_bytes(b"v")
    path = _dead_server(uploads, 10 ** 9, 10 ** 9, "parts", parts=["a.mp4"], names=["Q1.mp4"])
    match, job = _job(status="complete", video="v.mp4")
    done = _dead_server(uploads, job, match, "analysis")
    (uploads / ".travaux" / "job_5.json").write_text("{abîmé", encoding="utf-8")
    os.utime(uploads / ".travaux" / "job_5.json", (1, 1))
    assert _resume(uploads) == 0 and not runs
    assert not path.exists() and not done.exists() and not (uploads / "a.mp4").exists()


def test_a_server_still_working_keeps_its_analysis(uploads, runs):
    (uploads / "v.mp4").write_bytes(b"v")
    match, job = _job(video="v.mp4")
    path = _dead_server(uploads, job, match, "analysis", age=0)
    waits = []

    def other_server_finishes(seconds):
        waits.append(seconds)
        path.unlink(missing_ok=True)
    assert resume.resume_all(uploads, sleep=other_server_finishes) == 0
    assert waits and not runs and _get(AnalysisJob, job).message == "En cours"


def test_sheet_exists_during_the_analysis_and_is_removed_after(uploads, monkeypatch):
    seen = []
    (uploads / "v.mp4").write_bytes(b"v")
    match, job = _job(status="queued", video="v.mp4")

    def analyse(*_a):
        seen.append(json.loads((uploads / ".travaux" / f"job_{job}.json").read_text()))
        raise RuntimeError("échec")
    monkeypatch.setattr(routes, "_upload_analysis", analyse)
    with pytest.raises(RuntimeError):
        routes.upload_analysis_background(match, job, True)
    assert seen[0]["kind"] == "analysis" and seen[0]["match_id"] == match and seen[0]["process"] == resume.PROCESS
    assert not list((uploads / ".travaux").iterdir())


def test_server_start_resumes(uploads, runs):
    (uploads / "v.mp4").write_bytes(b"v")
    match, job = _job(video="v.mp4")
    _dead_server(uploads, job, match, "analysis")
    with TestClient(main.app):
        end = time.monotonic() + 10
        while not runs and time.monotonic() < end:
            time.sleep(0.02)
    assert runs == [("analysis", (match, job, True))]


def _tracking(status="running"):
    from match_stats_models import MatchTracking
    match, _ = _job(status="complete", video="v.mp4")
    with SessionLocal() as db:
        db.add(MatchTracking(match_id=match, owner_id=db.get(Match, match).owner_id, status=status, message="Suivi en cours"))
        db.commit()
    return match


def test_interrupted_video_tracking_is_resumed_then_given_up(uploads, monkeypatch):
    """P2-850 : avant, suivi « en cours » pendant 3 h après un redémarrage, relance refusée."""
    import tracking_routes
    calls = []
    monkeypatch.setattr(tracking_routes, "run_tracking", lambda m: calls.append(m))
    match = _tracking()
    path = _dead_server(uploads, match, match, "tracking").rename(uploads / ".travaux" / f"suivi_{match}.json")
    os.utime(path, (1, 1))
    assert _resume(uploads) == 1 and calls == [match]
    with SessionLocal() as db:
        assert "Reprise automatique" in tracking_routes._row(db, match).message
    path.write_text(json.dumps({**json.loads(path.read_text()), "process": "ancien", "resumes": 2}))
    os.utime(path, (1, 1))
    with SessionLocal() as db:
        tracking_routes._row(db, match).status = "running"; db.commit()
    assert _resume(uploads) == 0 and calls == [match] and not path.exists()
    with SessionLocal() as db:
        row = tracking_routes._row(db, match)
        assert row.status == "failed" and "plusieurs fois" in row.message
        assert not tracking_routes.tracking_active(db, match)


def test_tracking_sheet_lives_only_during_the_run(uploads, monkeypatch):
    import tracking_routes
    seen = []
    monkeypatch.setattr(tracking_routes, "_run_tracking", lambda m: seen.append([p.name for p in (uploads / ".travaux").iterdir()]))
    tracking_routes.run_tracking(77)
    assert seen == [["suivi_77.json"]] and not list((uploads / ".travaux").iterdir())


def _capture(uploads, monkeypatch, enrichment="running"):
    import capture_turbo_routes_v14 as v14
    import capture_turbo_routes_v16 as v16
    calls = []
    monkeypatch.setattr(v16, "_verify_after_publish", lambda *a: calls.append(("vérification", a)))
    monkeypatch.setattr(v14, "_enrich_after_report", lambda *a: calls.append(("extraits", a)))
    monkeypatch.setattr(routes, "run_capture_actions", lambda *a: calls.append(("actions", a)))
    match, _ = _job(status="complete")
    root = uploads / f"u1_m{match}_{uuid.uuid4().hex}"
    root.mkdir()
    state = {"status": "partial", "enrichment_status": enrichment, "media_status": "queued", "v16_report_published_at": 1.0}
    (root / "progress.json").write_text(json.dumps(state), encoding="utf-8")
    v16._write_report_marker(root, state)
    path = _dead_server(uploads, match, match, "capture", root=str(root), start=5, total_duration=600, rate=2, segments=4)
    path = path.rename(path.with_name(f"capture_{match}_{root.name}.json"))
    os.utime(path, (1, 1))
    return match, root, path, calls


def _wait(check):
    end = time.monotonic() + 10
    while not check() and time.monotonic() < end:
        time.sleep(0.02)
    assert check()


def test_interrupted_capture_check_is_resumed(uploads, monkeypatch):
    """P1-851 : capture YouTube terminée, serveur arrêté pendant la vérification des images."""
    match, root, path, calls = _capture(uploads, monkeypatch)
    assert _resume(uploads) == 1
    _wait(lambda: len(calls) == 3 and not path.exists())
    assert calls[0] == ("vérification", (match, str(root), 5.0, 600.0, 2.0, 4))
    assert [name for name, _ in calls] == ["vérification", "actions", "extraits"]


def test_capture_already_checked_only_makes_its_clips(uploads, monkeypatch):
    _match, _root, path, calls = _capture(uploads, monkeypatch, enrichment="complete")
    _resume(uploads)
    _wait(lambda: len(calls) == 2 and not path.exists())
    assert [name for name, _ in calls] == ["actions", "extraits"]


def test_capture_that_kills_the_server_ends_with_a_retry_button(uploads, monkeypatch):
    from types import SimpleNamespace
    from services.capture_report_progress import report_progress
    match, root, path, calls = _capture(uploads, monkeypatch)
    (root / "capture.webm").write_bytes(b"v")
    path.write_text(json.dumps({**json.loads(path.read_text()), "resumes": 2}))
    os.utime(path, (1, 1))
    assert _resume(uploads) == 0 and not calls and not path.exists()
    progress = report_progress(SimpleNamespace(id=match, owner_id=1), root=root)
    assert not progress["active"] and not progress["stale"] and progress["retry_available"]
