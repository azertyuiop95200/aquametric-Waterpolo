"""P1-847 : fin de capture YouTube (vérification, extraits) dans la même file d'attente que les analyses de fichiers."""
import json
import threading
import time
from types import SimpleNamespace

import pytest

import capture_turbo_routes_v14 as v14
import capture_turbo_routes_v16 as v16
import video_action_routes
from services import analysis_slots as slots
from services.capture_report_progress import in_analysis_slot, report_progress
from tests.test_match_delete_during_capture_finish_p2_345 import FORM, _captured_match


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


def _state(root, **values):
    (root / "progress.json").write_text(json.dumps(values), encoding="utf-8")


def _read(root):
    return json.loads((root / "progress.json").read_text(encoding="utf-8"))


def test_capture_waits_its_turn_and_the_page_says_so(tmp_path):
    old = time.time() - 3600
    _state(tmp_path, enrichment_status="queued", media_status="queued", v16_report_published_at=old)
    match, done = SimpleNamespace(id=1, owner_id=1), []
    assert report_progress(match, root=tmp_path)["stale"]
    worker = threading.Thread(target=in_analysis_slot(str(tmp_path), lambda x: done.append(x)), args=("vérifié",))
    with slots.analysis_slot():
        worker.start()
        assert _until(lambda: _read(tmp_path).get("wait_message"))
        progress = report_progress(match, root=tmp_path)
        assert progress["active"] and not progress["stale"]  # attente longue : jamais « Traitement interrompu »
        assert progress["workflow_message"].startswith("En attente : 1 autre analyse passe avant")
        assert not done
    worker.join(10)
    assert done == ["vérifié"]
    assert "wait_message" not in _read(tmp_path)
    assert not report_progress(match, root=tmp_path).get("workflow_message")


def test_no_wait_changes_nothing_and_a_missing_state_never_blocks_the_work(tmp_path):
    _state(tmp_path, enrichment_status="queued")
    assert in_analysis_slot(tmp_path, lambda: "ok")() == "ok"
    assert _read(tmp_path) == {"enrichment_status": "queued"}
    assert in_analysis_slot(tmp_path / "absent", lambda: "ok")() == "ok"
    with pytest.raises(RuntimeError):
        in_analysis_slot(tmp_path, lambda: (_ for _ in ()).throw(RuntimeError("échec")))()


def test_finish_runs_verification_and_clips_inside_the_queue(monkeypatch):
    client, match_id, session_id = _captured_match()
    seen = []
    monkeypatch.setattr(v16, "_verify_after_publish", lambda *a: seen.append(("vérification", slots._running)))
    monkeypatch.setattr(v14, "_enrich_after_report", lambda *a: seen.append(("extraits", slots._running)))
    monkeypatch.setattr(video_action_routes, "run_capture_actions", lambda *a: None)
    response = client.post(f"/matches/{match_id}/analysis/browser-capture/finish",
                           data=dict(FORM, session_id=session_id, client_read_percent="100"))
    assert response.status_code == 200
    assert seen == [("vérification", 1), ("extraits", 1)]
