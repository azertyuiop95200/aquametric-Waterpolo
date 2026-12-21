"""P1-844 : disque plein pendant l'assemblage, la conversion ou la découpe des extraits : cause dite, rien de partiel."""
import sys
from collections import namedtuple
from pathlib import Path
from types import SimpleNamespace

import pytest

from services import media, upload_guard, video_convert, video_parts

Usage = namedtuple("Usage", "total used free")
FULL = "[out#0/mp4 @ 0x5] Error writing trailer: No space left on device"


def _failing(text, target):
    """Faux ffmpeg : écrit un fichier partiel, une erreur, et sort en échec (dernier argument = fichier de sortie)."""
    code = (f"import sys,pathlib; pathlib.Path(sys.argv[-1]).write_bytes(b'x'*10); "
            f"print('out_time_us=1000000'); sys.stderr.write({text!r}); sys.exit(228)")
    return [sys.executable, "-c", code, str(target)]


def test_assembly_says_the_disk_is_full(tmp_path):
    out = tmp_path / "o.mp4"
    with pytest.raises(video_parts.VideoPartsError, match="Espace disque insuffisant"):
        video_parts._run(_failing(FULL, out), 30)
    assert not out.exists()
    assert video_parts._run(_failing("Invalid data found when processing input", out), 30) is False


@pytest.mark.parametrize("progress", [None, lambda f: None])
def test_conversion_no_longer_blames_the_file(tmp_path, progress):
    out = tmp_path / "o.mp4"
    with pytest.raises(video_convert.VideoConvertError, match="Espace disque insuffisant"):
        video_convert._run(_failing(FULL, out), 30, 10.0, progress)
    assert not out.exists()
    assert video_convert._run(_failing("Invalid data", out), 30, 10.0, progress) is False


def test_failed_media_leaves_no_partial_file(tmp_path, monkeypatch):
    script = tmp_path / "ffmpeg"
    script.write_text("#!/bin/sh\nfor a; do last=$a; done\nprintf x > \"$last\"\necho 'No space left on device' >&2\nexit 228\n")
    script.chmod(0o755)
    monkeypatch.setattr(media, "ffmpeg_executable", lambda: str(script))
    evidence = tmp_path / "ev"
    for make in (media.create_screenshot, media.create_clip):
        with pytest.raises(media.MediaGenerationError):
            make(Path("v.mp4"), evidence, 3.0)
    assert list(evidence.iterdir()) == []


def test_report_note_only_when_media_missing_and_disk_full(monkeypatch):
    import analysis_result_clean_v2 as page
    match = SimpleNamespace(video_source="upload", video_path="v.mp4")
    missing, present = [{"clip_id": None, "screenshot_ids": []}], [{"clip_id": 4, "screenshot_ids": []}]
    monkeypatch.setattr(upload_guard.shutil, "disk_usage", lambda p: Usage(0, 0, 3 * 1024 ** 2))
    note = page._disk_note(match, missing)
    assert "Disque du serveur plein (il reste 3 Mo)" in note and "relance l’analyse" in note
    assert page._disk_note(match, present) == "" and page._disk_note(match, []) == ""
    assert page._disk_note(SimpleNamespace(video_source="youtube", video_path=""), missing) == ""
    monkeypatch.setattr(upload_guard.shutil, "disk_usage", lambda p: Usage(0, 0, 10 ** 10))
    assert page._disk_note(match, missing) == ""
