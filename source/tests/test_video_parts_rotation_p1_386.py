"""P1-386 : parties vidéo de même encodage mais de rotation d'affichage différente (téléphone retourné).

La copie de flux ne garde qu'une matrice d'affichage pour tout le fichier : la partie retournée ressortait
à l'envers dans la vidéo assemblée (analyse, extraits, suivi faux). Elle doit être réencodée, image à l'endroit.
"""
import shutil
import subprocess

import pytest

from services.video_parts import _rotation, concat_parts

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="ffmpeg requis")


def _clip(path, seconds):
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    f"testsrc=size=320x180:rate=15:duration={seconds}", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", str(path)], check=True)
    return path


def _rotated(src, dst, degrees):
    """Même flux, matrice d'affichage ``degrees`` (copie sans réencodage, comme un téléphone retourné)."""
    for cmd in (["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-display_rotation", str(degrees), "-i", str(src),
                 "-c", "copy", str(dst)],
                ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src), "-c", "copy",
                 "-metadata:s:v:0", f"rotate={degrees}", str(dst)]):
        if subprocess.run(cmd, capture_output=True).returncode == 0 and _rotation(dst):
            return dst
    pytest.skip("ffmpeg ne sait pas écrire de rotation d'affichage")


def _frame(path, index):
    cv2 = pytest.importorskip("cv2")
    cap = cv2.VideoCapture(str(path))
    cap.set(cv2.CAP_PROP_POS_FRAMES, index)
    ok, image = cap.read()
    cap.release()
    assert ok
    return cv2.resize(image, (320, 180)).astype(float)


def test_rotation_is_read(tmp_path):
    a = _clip(tmp_path / "a.mp4", 1)
    assert _rotation(a) == 0
    assert _rotation(_rotated(a, tmp_path / "b.mp4", 180)) == 180
    assert _rotation(tmp_path / "absent.mp4") == 0


def test_part_with_other_rotation_is_reencoded_upright(tmp_path):
    a = _clip(tmp_path / "q1.mp4", 2)
    b = _rotated(_clip(tmp_path / "raw.mp4", 2), tmp_path / "q2.mp4", 180)
    out = tmp_path / "match.mp4"
    manifest = concat_parts([a, b], out, names=["Q1.mp4", "Q2.mp4"])
    assert manifest["method"] == "reencode"
    written = out.with_name(manifest["file"])
    # Image au milieu de la partie 2 (assemblage à 25 i/s : 2 s + 1 s) contre la même image de la partie lue à l'endroit.
    got, ref = _frame(written, 75), _frame(b, 15)
    upright, flipped = abs(got - ref).mean(), abs(got - ref[::-1, ::-1]).mean()
    assert upright < 15 < flipped


def test_parts_with_same_rotation_are_still_copied(tmp_path):
    a = _rotated(_clip(tmp_path / "r1.mp4", 2), tmp_path / "q1.mp4", 180)
    b = _rotated(_clip(tmp_path / "r2.mp4", 2), tmp_path / "q2.mp4", 180)
    out = tmp_path / "match.mp4"
    manifest = concat_parts([a, b], out)
    assert manifest["method"] == "copy"
    assert _rotation(out.with_name(manifest["file"])) == 180
