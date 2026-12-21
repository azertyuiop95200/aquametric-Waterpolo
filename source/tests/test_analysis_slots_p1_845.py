"""P1-845 : analyses vidéo lourdes limitées en nombre, dans l'ordre d'arrivée, attente dite à l'utilisateur."""
import threading
import time
import uuid

import pytest
from fastapi.testclient import TestClient

import main
import video_action_routes as routes
from db import SessionLocal
from models import AnalysisJob, Club, Match, Team, User
from services import analysis_slots as slots


@pytest.fixture(autouse=True)
def one_at_a_time(monkeypatch):
    monkeypatch.setenv("AQUAMETRIC_MAX_ANALYSES", "1")
    yield
    assert slots._running == 0 and not slots._WAITING


def _until(check, seconds=10):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.01)
    return False


def test_first_come_first_served_and_never_two_at_once():
    order, waits, together, gate = [], {}, [], threading.Event()

    def work(k):
        with slots.analysis_slot(lambda n: waits.setdefault(k, []).append(n)):
            together.append(slots._running)
            order.append(k)
            if k == 0:
                gate.wait(10)
    threads = []
    for k in range(4):
        threads.append(threading.Thread(target=work, args=(k,)))
        threads[-1].start()
        assert _until(lambda: order == [0] and len(slots._WAITING) == k)
    assert _until(lambda: waits.get(3) == [3])
    gate.set()
    for t in threads:
        t.join(10)
    assert order == [0, 1, 2, 3] and together == [1] * 4
    assert waits[1][0] == 1 and waits[2][0] == 2 and 0 not in waits  # aucune attente = aucun message


def test_reentrant_and_released_after_an_error():
    with pytest.raises(ValueError):
        with slots.analysis_slot():
            with slots.analysis_slot():  # assemblage -> analyse, même fil
                raise ValueError
    with slots.analysis_slot(lambda n: pytest.fail("aucune attente : la place a été rendue")):
        assert slots._running == 1
    assert slots._running == 0


def test_display_error_does_not_stop_the_queue():
    gate, done = threading.Event(), []

    def first():
        with slots.analysis_slot():
            gate.wait(10)

    def second():
        def broken(_):
            gate.set()
            raise RuntimeError("base indisponible")
        with slots.analysis_slot(broken):
            done.append(1)
    a = threading.Thread(target=first)
    a.start()
    assert _until(lambda: slots._running == 1)
    b = threading.Thread(target=second)
    b.start()
    a.join(10), b.join(10)
    assert done == [1]


def test_default_limits(monkeypatch):
    from services import media
    monkeypatch.delenv("AQUAMETRIC_MAX_ANALYSES")
    monkeypatch.setattr(media, "small_server", lambda: True)
    assert slots.max_analyses() == 1
    monkeypatch.setattr(media, "small_server", lambda: False)
    monkeypatch.setattr(slots.os, "cpu_count", lambda: 2)
    assert slots.max_analyses() == 2
    monkeypatch.setattr(slots.os, "cpu_count", lambda: 16)
    assert slots.max_analyses() == 8
    assert slots.waiting_message(1).startswith("En attente : 1 autre analyse passe avant")
    assert "3 autres analyses passent" in slots.waiting_message(3)


def test_second_match_waits_and_its_page_says_so(monkeypatch):
    """Deux matchs importés presque en même temps : un seul analysé à la fois, page du second explicite."""
    client = TestClient(main.app, follow_redirects=False)
    email = f"slots-{uuid.uuid4().hex}@example.com"
    client.post("/register", data={"email": email, "password": "motdepasse1", "name": "S"})
    with SessionLocal() as db:
        user = db.query(User).filter_by(email=email).one()
        club = Club(name="Nous", owner_id=user.id, category="Women")
        db.add(club)
        db.flush()
        team = Team(name="Nous", club_id=club.id, owner_id=user.id, category="Women")
        db.add(team)
        db.flush()
        ids = []
        for k in range(2):
            match = Match(owner_id=user.id, team_id=team.id, opponent=f"Adv{k}", video_source="upload",
                          video_path=f"absent{k}.mp4", status="analysis_queued")
            db.add(match)
            db.flush()
            job = AnalysisJob(match_id=match.id, stage="video_workflow", status="queued", progress=0, message="Analyse en attente.")
            db.add(job)
            db.flush()
            ids.append((match.id, job.id))
        db.commit()
    gate, running, peak = threading.Event(), [], []

    def analysis(match_id, job_id, include_audio):
        running.append(match_id)
        peak.append(len(running))
        gate.wait(20)
        running.remove(match_id)
    monkeypatch.setattr(routes, "_upload_analysis", analysis)
    threads = [threading.Thread(target=routes.upload_analysis_background, args=(m, j, True)) for m, j in ids]
    threads[0].start()
    assert _until(lambda: running == [ids[0][0]])
    threads[1].start()
    url = f"/matches/{ids[1][0]}/analysis/progress"
    try:
        assert _until(lambda: "1 autre analyse passe" in client.get(url).json().get("workflow_message", ""))
        state = client.get(url).json()
        assert state["active"] and state["workflow_active"]
        assert "1 autre analyse passe avant celle-ci" in client.get(f"/matches/{ids[1][0]}/analysis/result").text
        assert "1 autre analyse passe" not in client.get(f"/matches/{ids[0][0]}/analysis/result").text
    finally:
        gate.set()
        for t in threads:
            t.join(20)
    assert peak == [1, 1]


def test_page_script_never_gives_up_on_a_live_analysis():
    from pathlib import Path
    text = (Path(main.__file__).parent / "static" / "report-progress.js").read_text(encoding="utf-8")
    assert "if (state.workflow_active) deadline = Date.now()" in text and "state.workflow_message ||" in text
