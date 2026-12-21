"""P1-409 : vidéo à cadence d'images variable (VFR) et Tracking 3D.

Le suivi date chaque image par « numéro / images par seconde ». Sur une vidéo VFR (enregistrement d'écran, parties
assemblées de cadences différentes) cet instant s'écarte de l'instant réel : segment décalé, actions datées à côté.
La copie analysée est ramenée à cadence fixe, sinon l'analyse est refusée avec la raison."""
import subprocess

import numpy as np
import pytest

from services import video_duration as vd
from services.media import ffmpeg_executable
from tests.test_tracking3d_v1 import _synth, web  # noqa: F401  (fixture)

FFMPEG = ffmpeg_executable()
needs_ffmpeg = pytest.mark.skipif(not FFMPEG, reason="ffmpeg absent")


def _segment(path, colour, rate, seconds):
    subprocess.run([FFMPEG, "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    f"color=c={colour}:size=160x120:rate={rate}:duration={seconds}", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-video_track_timescale", "15360", str(path)], check=True)


def _vfr_video(tmp_path, name="vfr.mp4"):
    """10 s rouge à 30 i/s, 10 s vert à 5 i/s, 10 s bleu à 30 i/s, assemblées sans réencodage (cadence variable).

    Les trois segments partagent la même base de temps MP4 (``-video_track_timescale``) : avec des bases différentes,
    la concaténation par copie de ffmpeg ≥ 8 (CI ubuntu-latest) produit des horodatages incohérents (segment vert
    daté au tic près) — fichier cassé, pas une vraie vidéo à cadence variable (constaté passage 302)."""
    parts = []
    for i, (c, r) in enumerate((("red", 30), ("green", 5), ("blue", 30))):
        p = tmp_path / f"seg{i}.mp4"
        _segment(p, c, r, 10)
        parts.append(p)
    lst = tmp_path / "liste.txt"
    lst.write_text("".join(f"file '{p}'\n" for p in parts))
    out = tmp_path / name
    subprocess.run([FFMPEG, "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
                    str(out)], check=True)
    return out


def _colour_at_index_time(path, second):
    """Couleur de l'image que le suivi date de « second » : il lit les images à la suite et date l'image n de
    n / cadence annoncée (``tracking3d/pipeline.py``)."""
    import cv2
    cap = cv2.VideoCapture(str(path))
    fps = cap.get(cv2.CAP_PROP_FPS)
    target = int(second * fps)
    for _ in range(target + 1):
        ok, frame = cap.read()
        assert ok
    cap.release()
    b, g, r = frame.reshape(-1, 3).mean(axis=0)
    return "bgr"[int(np.argmax([b, g, r]))]


def test_drift_measure():
    assert vd.frame_index_drift([0.0, 0.04, 0.08, 0.12], 25.0) == pytest.approx(0.0, abs=1e-9)
    assert vd.frame_index_drift([10.0, 10.04, 10.08], 25.0) == pytest.approx(0.0, abs=1e-9)  # origine non nulle
    assert vd.frame_index_drift([0.0, 1.0, 2.0], 2.0) == pytest.approx(1.0)
    assert vd.frame_index_drift([], 25.0) == 0.0 and vd.frame_index_drift([0.0, 1.0], 0) == 0.0


@needs_ffmpeg
def test_vfr_copy_is_converted_and_index_time_becomes_real_time(tmp_path):
    video = _vfr_video(tmp_path)
    # Avant : à 12 s (image verte en réalité), le numéro d'image désigne encore le segment rouge.
    assert _colour_at_index_time(video, 12) == "r"
    info = vd.ensure_constant_frame_rate(video)
    assert info["convertie"] and info["derive_s"] > 1.0 and info["chemin"] == video
    assert vd.frame_index_drift(vd.packet_times(video), 21.667) < vd.VFR_MAX_DRIFT_S
    assert [_colour_at_index_time(video, t) for t in (5, 12, 25)] == ["r", "g", "b"]
    assert not list(tmp_path.glob("*_cfr.mp4"))
    # une 2e vérification ne réencode plus
    assert vd.ensure_constant_frame_rate(video)["convertie"] is False


@needs_ffmpeg
def test_constant_rate_video_untouched_and_webm_becomes_mp4(tmp_path):
    cfr = tmp_path / "cfr.mp4"
    _segment(cfr, "red", 25, 4)
    before = cfr.read_bytes()
    info = vd.ensure_constant_frame_rate(cfr)
    assert info["convertie"] is False and info["derive_s"] < 0.01 and cfr.read_bytes() == before

    src = _vfr_video(tmp_path)
    webm = tmp_path / "video.webm"
    subprocess.run([FFMPEG, "-loglevel", "error", "-y", "-i", str(src), "-c:v", "libvpx", "-b:v", "100k",
                    "-fps_mode", "passthrough", str(webm)], check=True)
    info = vd.ensure_constant_frame_rate(webm)
    assert info["convertie"] and info["chemin"] == tmp_path / "video.mp4"
    assert not webm.exists() and info["chemin"].exists()


def test_unreadable_file_is_left_alone(tmp_path):
    junk = tmp_path / "video.mp4"
    junk.write_bytes(b"pas une video")
    assert vd.ensure_constant_frame_rate(junk) == {"derive_s": None, "convertie": False, "chemin": junk}
    assert junk.read_bytes() == b"pas une video"


def _start(client, tmp_path):
    out = _synth(tmp_path, seconds=3)
    client.post("/test-login/1")
    r = client.post("/tracking-3d/upload", data={"title": "VFR"},
                    files={"video": ("q1.mp4", (out / "video.mp4").read_bytes(), "video/mp4")}, follow_redirects=False)
    return int(r.headers["location"].split("/")[3])


def test_job_refuses_when_conversion_impossible(web, tmp_path, monkeypatch):  # noqa: F811
    client, _ = web
    job_id = _start(client, tmp_path)

    def refuse(path, timeout=3600):
        raise ValueError("vidéo à cadence d'images variable (écart jusqu'à 5,0 s) et conversion à cadence fixe "
                         "impossible : les instants seraient faux.")
    monkeypatch.setattr(vd, "ensure_constant_frame_rate", refuse)
    assert client.post(f"/tracking-3d/jobs/{job_id}/start", json={"start_s": 0, "end_s": 3, "ocr": False,
                                                                  "overlay": False}).status_code == 200
    st = client.get(f"/tracking-3d/jobs/{job_id}/status").json()
    assert st["status"] == "error" and "cadence d'images variable" in st["message"]


def test_job_uses_converted_copy_and_says_so(web, tmp_path, monkeypatch):  # noqa: F811
    import json

    import tracking3d.pipeline as pl
    client, _ = web
    job_id = _start(client, tmp_path)
    seen = {}

    def converted(path, timeout=3600):
        new = path.with_name("video.mp4")
        return {"derive_s": 4.6, "convertie": True, "chemin": new}

    def fake_run(video, cam, out_dir, cfg, **kw):
        seen["video"] = video
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "resume.json").write_text(json.dumps({"duree_s": 3}), encoding="utf-8")
    monkeypatch.setattr(vd, "ensure_constant_frame_rate", converted)
    monkeypatch.setattr(pl, "run", fake_run)
    import tracking3d.autocalib as ac

    def boom(*a, **k):
        raise ac.AutoCalibError("arrêt du test.")
    monkeypatch.setattr(ac, "auto_calibrate_long", boom)
    client.post(f"/tracking-3d/jobs/{job_id}/start", json={"start_s": 0, "end_s": 3, "ocr": False, "overlay": False})
    st = client.get(f"/tracking-3d/jobs/{job_id}/status").json()
    assert st["status"] == "error" and "calibration automatique impossible" in st["message"]  # étape suivante atteinte

    calls = []
    out = tmp_path / "synth"
    from tests.test_tracking3d_v1 import _fake_autocalib
    _fake_autocalib(monkeypatch, out, calls)
    client.post(f"/tracking-3d/jobs/{job_id}/start", json={"start_s": 0, "end_s": 3, "ocr": False, "overlay": False})
    st = client.get(f"/tracking-3d/jobs/{job_id}/status").json()
    assert st["status"] == "done", st
    assert seen["video"].name == "video.mp4"
    assert "cadence fixe" in st["message"] and "4,6 s" in st["message"]
