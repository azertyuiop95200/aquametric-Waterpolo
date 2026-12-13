"""P2-196 : assemblage de fichiers avec et sans son.

Avant : un seul fichier muet (enregistrement d'écran, caméra sans micro) supprimait le son de TOUT le match
(réencodage « vidéo seule »), ou — même encodage, première partie muette — la copie de flux le perdait aussi ;
la détection des sifflets ne trouvait alors rien. Le son est désormais gardé, un silence aligné remplit les
parties muettes et le manifeste les signale (rapport : « sans son », non mesuré)."""
import shutil
import subprocess

import jinja2
import pytest

from services.video_parts import _has_audio, concat_parts, insert_parts, merge_appended_rows

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="ffmpeg requis")


def _clip(path, seconds, audio=True, freq=3500):
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
           f"testsrc=size=320x180:rate=15:duration={seconds}"]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency={freq}:duration={seconds}", "-c:a", "aac"]
    cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-shortest", str(path)]
    subprocess.run(cmd, check=True)
    return path


def _loud_seconds(path):
    """Secondes (entières) dont le son n'est pas un silence, via le filtre astats par blocs d'une seconde."""
    out = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(path), "-vn", "-af",
                          "asetnsamples=48000,astats=metadata=1:reset=1,ametadata=print:key=lavfi.astats.Overall.RMS_level",
                          "-f", "null", "-"], capture_output=True, text=True).stderr
    levels = [line.split("=")[-1] for line in out.splitlines() if "RMS_level" in line]
    return [i for i, v in enumerate(levels) if v not in ("-inf", "") and float(v) > -60]


@needs_ffmpeg
def test_same_encoding_first_part_mute_keeps_second_part_sound(tmp_path):
    """Même conteneur / définition / cadence : la copie de flux prenait les pistes du 1er fichier (muet)."""
    q1 = _clip(tmp_path / "q1.mp4", 2, audio=False)
    q2 = _clip(tmp_path / "q2.mp4", 2)
    manifest = concat_parts([q1, q2], tmp_path / "match.mp4", names=["Q1.mp4", "Q2.mp4"])
    out = tmp_path / manifest["file"]
    assert _has_audio(out)
    assert [p["audio"] for p in manifest["parts"]] == [False, True]
    loud = _loud_seconds(out)
    assert loud and min(loud) >= 2, loud  # le son de Q2 reste à sa place (après les 2 s muettes de Q1)


@needs_ffmpeg
def test_inserting_mute_part_keeps_sound_aligned(tmp_path):
    q1, q3 = _clip(tmp_path / "q1.mp4", 2), _clip(tmp_path / "q3.mp4", 2)
    first = concat_parts([q1, q3], tmp_path / "match.mp4", names=["Q1.mp4", "Q3.mp4"])
    q2 = _clip(tmp_path / "q2.mp4", 2, audio=False)
    manifest = insert_parts(tmp_path / first["file"], [q2], tmp_path / "match2.mp4", names=["Q2.mp4"], position=1)
    out = tmp_path / manifest["file"]
    assert _has_audio(out)
    assert [p["audio"] for p in manifest["parts"]] == [True, False, True]
    loud = _loud_seconds(out)
    assert 0 in loud and 4 in loud and 2 not in loud and 3 not in loud, loud


def test_appending_to_mute_video_marks_old_parts_mute():
    previous = {"parts": [{"index": 1, "name": "Q1", "duration": 10, "offset": 0},
                          {"index": 2, "name": "Q2", "duration": 10, "offset": 10}]}
    appended = {"parts": [{"index": 1, "name": "x", "duration": 20, "offset": 0, "audio": False},
                          {"index": 2, "name": "Q3", "duration": 10, "offset": 20, "audio": True}]}
    rows = merge_appended_rows(previous, "x.mp4", appended)
    assert [r.get("audio") for r in rows] == [False, False, True]
    appended["parts"][0]["audio"] = True
    rows = merge_appended_rows(previous, "x.mp4", appended)
    assert [r.get("audio") for r in rows] == [None, None, True]  # inconnu pour un ancien manifeste : jamais inventé


def _render_parts(parts):
    src = open("templates/analysis_result_clean_v2.html", encoding="utf-8").read()
    start, end = src.index("{% set mute_parts"), src.index("</section>", src.index("{% set mute_parts"))
    from services.rating_labels import install_rating_labels
    env = jinja2.Environment()
    install_rating_labels(env)  # P3-377 : même environnement que la page réelle (vclock)
    return env.from_string("{% set video_parts = vp %}" + src[start:end]).render(vp=parts)


def test_report_flags_mute_parts_as_not_measured():
    row = {"index": 1, "name": "Q1.mp4", "offset": 0, "duration": 60}
    html = _render_parts([{**row, "audio": True}, {**row, "index": 2, "name": "ecran.mp4", "audio": False}])
    assert "sans son" in html and "non mesuré" in html and "<th>Son</th>" in html
    html = _render_parts([{**row, "audio": False}, {**row, "index": 2, "audio": False}])
    assert "Aucun des fichiers" in html
    html = _render_parts([row, {**row, "index": 2}])  # anciens manifestes : pas de colonne inventée
    assert "<th>Son</th>" not in html and "sans son" not in html


@needs_ffmpeg
def test_sound_detected_without_ffprobe(tmp_path, monkeypatch):
    """Installation locale avec le ffmpeg d'imageio seul : le son n'était jamais détecté (toujours supprimé)."""
    import services.video_parts as vp
    loud, mute = _clip(tmp_path / "a.mp4", 1), _clip(tmp_path / "b.mp4", 1, audio=False)
    real = shutil.which
    monkeypatch.setattr(vp.shutil, "which", lambda name: None if name == "ffprobe" else real(name))
    assert vp._has_audio(loud) is True
    assert vp._has_audio(mute) is False
    assert vp._has_audio(tmp_path / "absent.mp4") is False
