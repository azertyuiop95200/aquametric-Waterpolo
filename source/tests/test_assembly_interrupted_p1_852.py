"""P1-852 : serveur arrêté pendant l'assemblage des parties : ni vidéo perdue, ni partie ajoutée deux fois, ni fichier partiel gardé."""
import shutil
import subprocess
from pathlib import Path

import pytest

import video_action_routes as routes
from db import SessionLocal
from models import AnalysisJob, Match
from services import analysis_resume as resume
from services import video_parts
from tests.test_analysis_resume_p1_849 import _dead_server, _get, _job, _resume, runs, uploads  # noqa: F401

ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg absent")


def _video(path, seconds=2):
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"testsrc=s=160x120:r=10:d={seconds}",
                    "-pix_fmt", "yuv420p", str(path)], check=True)


class Killed(BaseException):
    """Arrêt du serveur : aucun ``except Exception`` ne le voit."""


def _kill_at_first_deletion(monkeypatch, folder):
    """Le processus meurt au moment d'effacer le premier fichier vidéo (fiche laissée en place, comme un vrai arrêt)."""
    real = Path.unlink

    def unlink(self, missing_ok=False):
        if self.parent == folder and self.suffix == ".mp4":
            raise Killed
        if self.parent.name == ".travaux" and self.suffix == ".json":
            return None
        return real(self, missing_ok=missing_ok)
    monkeypatch.setattr(Path, "unlink", unlink)


@ffmpeg
@pytest.mark.parametrize("position", [None, 0])
def test_append_killed_before_cleanup_keeps_the_whole_match(uploads, monkeypatch, position):
    _video(uploads / "v.mp4"); _video(uploads / "c.mp4", 3)
    match, job = _job(status="queued", video="v.mp4")
    calls = []
    with monkeypatch.context() as dying:
        _kill_at_first_deletion(dying, uploads)
        with pytest.raises(Killed):
            routes.append_parts_background(match, job, ["c.mp4"], ["Q2.mp4"], True, position)
    monkeypatch.setattr(routes, "upload_analysis_background", lambda *a: calls.append(a))
    video = _get(Match, match).video_path
    assert video != "v.mp4" and (uploads / video).is_file()  # avant : ancienne vidéo effacée, base encore sur elle
    monkeypatch.setattr(resume, "PROCESS", "nouveau serveur")
    monkeypatch.setattr(resume, "QUIET_S", 0)
    assert _resume(uploads) == 1
    assert calls == [(match, job, True)]  # l'analyse seule : la partie n'est pas ajoutée une seconde fois
    assert _get(Match, match).video_path == video
    assert [p.name for p in uploads.glob("*.mp4")] == [video]
    assert len(video_parts.read_manifest(uploads / video)["parts"]) == 2


@ffmpeg
def test_first_assembly_killed_before_cleanup_is_not_lost(uploads, monkeypatch):
    _video(uploads / "a.mp4"); _video(uploads / "b.mp4")
    match, job = _job(status="queued")
    with monkeypatch.context() as dying:
        _kill_at_first_deletion(dying, uploads)
        with pytest.raises(Killed):
            routes.upload_parts_background(match, job, ["a.mp4", "b.mp4"], ["Q1.mp4", "Q2.mp4"], True)
    video = _get(Match, match).video_path
    assert video and (uploads / video).is_file()


def test_partial_assembly_is_removed_before_starting_again(uploads, runs):
    match, job = _job(video="v.mp4")
    target = f"u1_t1_m{match}_parts_0123abcd"
    for name in ("v.mp4", "c.mp4", f"{target}.mp4", f"{target}.mp4.parts.json", "u1_t1_m9_parts_ffffffff.mp4"):
        (uploads / name).write_bytes(b"v")
    (uploads / f"{target}_tmpabc").mkdir(); (uploads / f"{target}_tmpabc" / "s000.mkv").write_bytes(b"v")
    _dead_server(uploads, job, match, "append", parts=["c.mp4"], names=["Q3.mp4"], audio=True, target=target, previous="v.mp4")
    assert _resume(uploads) == 1
    assert runs == [("parts", (match, job, ["c.mp4"], ["Q3.mp4"], True, None))]
    assert not list(uploads.glob(f"{target}*"))
    assert (uploads / "v.mp4").exists() and (uploads / "u1_t1_m9_parts_ffffffff.mp4").exists()


@pytest.mark.parametrize("target", ["", "v", "u1", "../u1_parts_x", "*_parts_*/.."])
def test_only_a_noted_assembly_can_be_removed(uploads, target):
    (uploads / "v.mp4").write_bytes(b"v")
    resume.drop_assembly(uploads, target)
    assert (uploads / "v.mp4").exists()


def test_converted_part_leaves_nothing_when_the_match_is_gone(uploads, runs):
    (uploads / "b.mp4").write_bytes(b"v")  # b.mkv déjà converti
    _dead_server(uploads, 10 ** 9, 10 ** 9, "parts", parts=["b.mkv"], names=["Q1.mkv"])
    assert _resume(uploads) == 0 and not (uploads / "b.mp4").exists()


@pytest.mark.parametrize("append", [False, True])
def test_unexpected_failure_never_leaves_an_analysis_running(uploads, monkeypatch, append):
    """Avant : seule une erreur de ffmpeg était prévue ; disque plein à l'écriture du manifeste = « en cours » à vie."""
    import errno
    for name in ("v.mp4", "a.mp4", "b.mp4"):
        (uploads / name).write_bytes(b"v")
    match, job = _job(status="queued", video="v.mp4" if append else "")

    def full(*_a, **_k):
        raise OSError(errno.ENOSPC, "No space left on device")
    monkeypatch.setattr(video_parts, "concat_parts", full)
    monkeypatch.setattr(routes, "_convert_parts", lambda parts, *_a: parts)
    run = routes.append_parts_background if append else routes.upload_parts_background
    run(match, job, ["a.mp4", "b.mp4"], ["Q1.mp4", "Q2.mp4"], True)
    row = _get(AnalysisJob, job)
    assert row.status == "failed" and "Espace disque insuffisant" in row.message
    assert _get(Match, match).status == "analysis_failed"
    assert [p.name for p in uploads.glob("*.mp4")] == ["v.mp4"]


def test_unexpected_conversion_failure_is_said(uploads, monkeypatch):
    from services import video_convert
    (uploads / "v.mkv").write_bytes(b"v")
    match, job = _job(status="queued", video="v.mkv")

    def broken(*_a, **_k):
        raise PermissionError("ffmpeg")
    monkeypatch.setattr(video_convert, "convert_to_mp4", broken)
    routes.upload_analysis_background(match, job, True)
    assert _get(AnalysisJob, job).status == "failed" and _get(Match, match).status == "analysis_failed"


def test_abandoned_uploads_are_removed_without_waiting_for_another_one(monkeypatch, tmp_path):
    """P2-853 : ménage au démarrage du serveur ; un envoi récent (reprise possible) est gardé."""
    import os
    import time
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
