"""P1-2562 : vidéo importée SEULE (enregistrée sous « u1_t1_<hex>.mp4 »), puis complétée par une partie ajoutée avant ou
après : la table « Correspondance avec les fichiers importés » nommait la partie d'origine « u1_t1_<hex>.mp4 », et une
timeline « Match.xml » réimportée ne pouvait plus être rapprochée par son nom de la partie « Match.mp4 » (sonde 696,
`sonde_un_fichier_pause.py --reimport-after-parts --position 1`)."""
import shutil
import subprocess
from pathlib import Path

import pytest

from services.video_parts import (append_parts, display_name, insert_parts, original_name_path,
                                  remember_original_name)

STORED = "u1_t1_0123456789abcdef0123456789abcdef.mp4"
ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="ffmpeg requis")


def _clip(path, seconds, color):
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    f"color=c={color}:size=320x180:rate=15:duration={seconds}", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", str(path)], check=True)
    return path


def test_display_name(tmp_path):
    video = tmp_path / STORED
    assert display_name(video) == "vidéo importée au départ"  # vidéo importée avant P1-2562 : jamais le nom technique
    assert display_name(tmp_path / "Q2-Q4.mp4") == "Q2-Q4.mp4"
    remember_original_name(video, "C:\\fakepath/Match Granville.mp4")
    assert original_name_path(video).read_text(encoding="utf-8") == "Match Granville.mp4"
    assert display_name(video) == "Match Granville.mp4"
    remember_original_name(tmp_path / "x.mp4", "")
    assert not original_name_path(tmp_path / "x.mp4").exists()


@ffmpeg
def test_appended_and_inserted_parts_keep_original_name(tmp_path):
    existing = _clip(tmp_path / STORED, 2, "blue")
    remember_original_name(existing, "Match.mp4")
    q3 = _clip(tmp_path / "Q3.mp4", 1, "red")
    after = append_parts(existing, [q3], tmp_path / "a.mp4", names=["Q3.mp4"])
    assert [p["name"] for p in after["parts"]] == ["Match.mp4", "Q3.mp4"]
    before = insert_parts(existing, [q3], tmp_path / "b.mp4", names=["Q0.mp4"], position=0)
    assert [p["name"] for p in before["parts"]] == ["Q0.mp4", "Match.mp4"]


def test_single_upload_name_remembered(tmp_path, monkeypatch):
    import premium_ingest_routes as pir
    monkeypatch.setattr(pir, "UPLOAD_DIR", Path(tmp_path))
    (tmp_path / STORED).write_bytes(b"x")

    class _Up:
        filename = "Match.mp4"
    pir._remember_single_name(STORED, [_Up()])
    assert display_name(tmp_path / STORED) == "Match.mp4"
    pir._remember_single_name("", [_Up()])  # plusieurs parties : le manifeste d'assemblage les nomme déjà
    pir._remember_single_name(STORED, [_Up(), _Up()])
