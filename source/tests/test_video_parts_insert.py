"""Partie oubliée insérée au milieu d'une vidéo déjà importée (agent P2-64)."""
import shutil
import subprocess

import pytest

from services.browser_capture_media import ffprobe_video
from services.video_parts import concat_parts, insert_parts, insert_rows, read_manifest, shift_video_seconds


def test_rows_inserted_before_a_part_get_recomputed_offsets():
    previous = {"parts": [{"index": 1, "name": "Q1.mp4", "duration": 500.0, "offset": 0.0},
                          {"index": 2, "name": "Q3.mp4", "duration": 480.0, "offset": 500.0}]}
    rows, at, inserted = insert_rows(previous, "m.mp4", 980.0, [{"name": "Q2.mp4", "duration": 510.0}], 1)
    assert [(r["index"], r["name"], r["offset"]) for r in rows] == [
        (1, "Q1.mp4", 0.0), (2, "Q2.mp4", 500.0), (3, "Q3.mp4", 1010.0)]
    assert (at, inserted) == (500.0, 510.0)
    assert previous["parts"][1]["offset"] == 500.0  # ancien manifeste intact
    rows, at, _ = insert_rows(None, "Q2-Q4.mp4", 900.0, [{"name": "Q1.mp4", "duration": 450.0}], 0)
    assert [(r["name"], r["offset"]) for r in rows] == [("Q1.mp4", 0.0), ("Q2-Q4.mp4", 450.0)] and at == 0.0


def test_coded_video_seconds_after_the_cut_are_shifted():
    text = "periode,chrono,equipe,joueur,type,issue,video_s\n1,07:00,A,4,tir,but,95\n3,06:00,B,7,tir,but,520.5\n2,05:00,A,2,faute,,\n"
    out, moved = shift_video_seconds(text, 500.0, 510.0)
    assert moved == 1
    assert out.splitlines()[1].endswith(",95") and out.splitlines()[2].endswith(",1030.5")
    assert out.splitlines()[3] == "2,05:00,A,2,faute,,"
    assert shift_video_seconds("periode,chrono\n1,07:00\n", 0, 10) == ("periode,chrono\n1,07:00\n", 0)


ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="ffmpeg requis")


def _clip(path, seconds, color):
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    f"color=c={color}:size=320x180:rate=15:duration={seconds}", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", str(path)], check=True)
    return path


def _mean_rgb(video, second):
    raw = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", str(second), "-i", str(video),
                          "-frames:v", "1", "-vf", "scale=8:8", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True, check=True).stdout
    return tuple(sum(raw[i::3]) / (len(raw) / 3) for i in range(3))


@ffmpeg
def test_missing_part_is_inserted_at_the_exact_boundary(tmp_path):
    q1, q3 = _clip(tmp_path / "Q1.mp4", 2, "red"), _clip(tmp_path / "Q3.mp4", 2, "blue")
    existing = tmp_path / "match.mp4"
    concat_parts([q1, q3], existing, names=["Q1.mp4", "Q3.mp4"])
    q2 = _clip(tmp_path / "Q2.mp4", 3, "green")
    out = tmp_path / "match2.mp4"
    manifest = insert_parts(existing, [q2], out, names=["Q2.mp4"], position=1)
    assert [p["name"] for p in manifest["parts"]] == ["Q1.mp4", "Q2.mp4", "Q3.mp4"]
    assert manifest["inserted_at"] == pytest.approx(2.0, abs=0.2) and manifest["inserted_duration"] == pytest.approx(3.0, abs=0.2)
    assert abs(ffprobe_video(out)["duration"] - 7) < 0.6
    assert read_manifest(out)["parts"][2]["offset"] == pytest.approx(5.0, abs=0.3)
    r, g, b = _mean_rgb(out, 1.0); assert r > 150 and g < 80        # Q1 rouge
    r, g, b = _mean_rgb(out, 3.5); assert g > 80 and r < 80         # Q2 verte insérée
    r, g, b = _mean_rgb(out, 6.0); assert b > 150 and r < 80        # Q3 bleue décalée
    assert existing.is_file()  # l'ancienne vidéo n'est pas touchée


@ffmpeg
def test_part_inserted_at_the_start_of_a_single_video(tmp_path):
    existing = _clip(tmp_path / "Q2-Q4.mp4", 2, "blue")
    q1 = _clip(tmp_path / "Q1.mp4", 1, "red")
    manifest = insert_parts(existing, [q1], tmp_path / "m.mp4", names=["Q1.mp4"], position=0)
    assert [(p["name"], round(p["offset"])) for p in manifest["parts"]] == [("Q1.mp4", 0), ("Q2-Q4.mp4", 1)]
    assert manifest["inserted_at"] == 0.0


def test_shifted_video_seconds_keep_millisecond_precision():
    """P3-57 : ``:g`` arrondissait à 6 chiffres significatifs (12345,678 + 487,2 → « 12832.9 », 22 ms perdues)."""
    out, moved = shift_video_seconds("video_s,a\n2712.483,x\n12345.678,y\n100,z\n", 0, 487.2)
    assert moved == 3
    assert out.splitlines()[1:] == ["3199.683,x", "12832.878,y", "587.2,z"]
