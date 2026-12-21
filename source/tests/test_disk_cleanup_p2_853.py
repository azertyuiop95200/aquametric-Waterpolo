"""P2-853 / P2-854 : ménage du disque : seulement ce que plus rien ne peut relire."""
import os
import time
import uuid

from services import disk_cleanup as cleanup


def test_abandoned_uploads_are_removed_without_waiting_for_another_one(monkeypatch, tmp_path):
    """P2-853 : ménage au démarrage du serveur ; un envoi récent (reprise possible) est gardé."""
    from fastapi.testclient import TestClient
    import main
    from services import resumable_upload as store
    monkeypatch.setattr("analysis_product_routes.UPLOAD_DIR", tmp_path)
    old = store.open_upload(tmp_path, 1, "vieux.mp4", 10, 0, 10 ** 9)["id"]
    recent = store.open_upload(tmp_path, 1, "recent.mp4", 10, 0, 10 ** 9)["id"]
    path = store.folder(tmp_path, 1) / f"{old}.part"
    os.utime(path, (time.time() - store.KEEP_S - 60,) * 2)
    with TestClient(main.app):
        end = time.monotonic() + 10
        while path.exists() and time.monotonic() < end:
            time.sleep(0.02)
    assert sorted(p.stem for p in store.folder(tmp_path, 1).iterdir()) == [recent] * 2


def _capture(folder, owner_match, age_h, media=True):
    root = folder / ".browser_capture_sessions" / f"{owner_match}_{uuid.uuid4().hex}"
    (root / "live_frames").mkdir(parents=True)
    (root / "live_frames" / "000.jpg").write_bytes(b"i")
    for name in ("progress.json", ".v16-report-ready.json", *(["capture.webm"] if media else [])):
        (root / name).write_text("{}")
    stamp = time.time() - age_h * 3600
    for path in (*root.iterdir(), root):
        os.utime(path, (stamp, stamp))
    return root


def test_only_the_replaced_capture_loses_its_images(tmp_path):
    from types import SimpleNamespace
    from services.capture_report_progress import latest_capture_root
    first, second = _capture(tmp_path, "u1_m7", 90), _capture(tmp_path, "u1_m7", 50)
    other = _capture(tmp_path, "u1_m77", 900)  # seule capture de son match : relance des extraits encore possible
    assert cleanup.purge_replaced_captures(tmp_path) == 1
    assert sorted(p.name for p in first.iterdir()) == [".v16-report-ready.json", "progress.json"]
    assert (second / "capture.webm").exists() and (other / "capture.webm").exists()
    base = tmp_path / ".browser_capture_sessions"
    assert latest_capture_root(SimpleNamespace(owner_id=1, id=7), base) == second  # l'ordre n'a pas changé
    assert cleanup.purge_replaced_captures(tmp_path) == 0


def test_recent_or_resumable_capture_is_kept(tmp_path):
    recent, resumable = _capture(tmp_path, "u1_m7", 3), _capture(tmp_path, "u1_m8", 90)
    _capture(tmp_path, "u1_m7", 1), _capture(tmp_path, "u1_m8", 1)
    (tmp_path / ".travaux").mkdir()
    (tmp_path / ".travaux" / f"capture_8_{resumable.name}.json").write_text("{}")
    os.utime(recent / "progress.json", (1, 1))  # état ancien mais images encore reçues
    assert cleanup.purge_replaced_captures(tmp_path) == 0
    assert (recent / "capture.webm").exists() and (resumable / "capture.webm").exists()


def test_capture_still_read_by_an_action_analysis_is_kept(tmp_path):
    """Les extraits des actions détectées sont découpés à la demande dans LEUR capture, même remplacée."""
    from db import SessionLocal
    from models import Match, VideoActionAnalysis
    from tests.test_analysis_resume_p1_849 import _job
    match, _ = _job(status="complete")
    with SessionLocal() as db:
        owner = db.get(Match, match).owner_id
        used, unused = (_capture(tmp_path, f"u{owner}_m{match}", age) for age in (90, 80))
        _capture(tmp_path, f"u{owner}_m{match}", 1)
        db.add(VideoActionAnalysis(match_id=match, fingerprint=uuid.uuid4().hex, model="m", source_kind="browser_capture",
                                   source_path=str(used / "capture.webm")))
        db.commit()
    assert cleanup.purge_replaced_captures(tmp_path) == 1
    assert (used / "capture.webm").exists() and not (unused / "capture.webm").exists()


def test_unreadable_database_removes_nothing(tmp_path, monkeypatch):
    first = _capture(tmp_path, "u1_m7", 90)
    _capture(tmp_path, "u1_m7", 50)

    def broken():
        raise RuntimeError("base")
    monkeypatch.setattr(cleanup, "_captures_with_actions", broken)
    cleanup.clean(tmp_path)
    assert (first / "capture.webm").exists()


def test_foreign_folder_is_never_touched(tmp_path):
    odd = tmp_path / ".browser_capture_sessions" / "u1_m7_sauvegarde"
    odd.mkdir(parents=True)
    (odd / "progress.json").write_text("{}"); (odd / "capture.webm").write_bytes(b"v")
    for path in (*odd.iterdir(), odd):
        os.utime(path, (1, 1))
    _capture(tmp_path, "u1_m7", 1)
    assert cleanup.purge_replaced_captures(tmp_path) == 0 and (odd / "capture.webm").exists()


def test_cleanup_without_any_folder(tmp_path):
    cleanup.clean(tmp_path / "absent")
