"""P1-410 : parties vidéo à pixels non carrés (HDV 1440×1080 en 4:3, DV, exports anamorphiques).

Avant : l'assemblage mettait à l'échelle la taille STOCKÉE ; une partie HDV ressortait écrasée de 25 % en largeur
(1440 px au lieu de 1920 dans le cadre 16:9), bassin et distances faux sur cette partie."""
import shutil
import subprocess

import pytest

from services.video_parts import _norm, _sample_aspect, concat_parts

needs_ffmpeg = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="ffmpeg requis")


def test_norm_converts_to_square_pixels_first():
    chain = _norm((1280, 720))
    assert chain.startswith("scale=trunc(iw*sar/2)*2:ih,setsar=1,")
    assert "force_original_aspect_ratio=decrease" in chain and chain.endswith("fps=25,format=yuv420p")


def _make(path, size, sar, colour="white"):
    # Cercle de test remplacé par un rectangle plein : la largeur affichée se mesure à la zone non noire.
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    f"color=c={colour}:size={size}:rate=25:duration=2,setsar={sar}", "-pix_fmt", "yuv420p",
                    str(path)], check=True)


def _content_width(video, at):
    frame = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", str(at), "-i", str(video), "-frames:v", "1",
                            "-vf", "format=gray", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                            "-of", "csv=p=0", str(video)], capture_output=True, text=True, check=True).stdout
    w, h = (int(x) for x in probe.strip().split(","))
    row = frame[(h // 2) * w:(h // 2 + 1) * w]
    return sum(1 for b in row if b > 128), w


@needs_ffmpeg
def test_anamorphic_part_keeps_its_displayed_width(tmp_path):
    square, hdv = tmp_path / "Q1.mp4", tmp_path / "Q2.mp4"
    _make(square, "1920x1080", "1")
    _make(hdv, "1440x1080", "4/3")  # affichée en 1920×1080 (16:9)
    assert _sample_aspect(hdv) == "4:3" and _sample_aspect(square) == ""
    manifest = concat_parts([square, hdv], tmp_path / "match.mp4")
    assert manifest["method"] == "reencode"
    out = tmp_path / manifest["file"]
    width_q1, frame_w = _content_width(out, 1.0)
    width_q2, _ = _content_width(out, 3.0)
    assert frame_w == 1920 and width_q1 >= 1900
    assert width_q2 >= 1900  # avant : ~1440 (partie écrasée, bandes noires)


@needs_ffmpeg
def test_same_size_different_pixel_aspect_is_not_stream_copied(tmp_path):
    a, b = tmp_path / "Q1.mp4", tmp_path / "Q2.mp4"
    _make(a, "720x576", "1")
    _make(b, "720x576", "16/15")
    manifest = concat_parts([a, b], tmp_path / "match.mp4")
    assert manifest["method"] == "reencode"  # la copie aurait gardé un seul rapport pour les deux parties


# --- Tracking 3D : copie analysée ramenée en pixels carrés (modèle de caméra à une focale) ---

from services import video_duration as vd  # noqa: E402
from tests.test_tracking3d_v1 import _synth, web  # noqa: E402,F401  (fixture)


@needs_ffmpeg
def test_sample_aspect_read_with_ffmpeg_only(tmp_path):
    hdv, square = tmp_path / "hdv.mkv", tmp_path / "sq.mp4"
    _make(hdv, "1440x1080", "4/3")
    _make(square, "640x360", "1")
    assert vd.sample_aspect(hdv) == "4:3" and vd.sample_aspect(square) == ""
    junk = tmp_path / "junk.mp4"
    junk.write_bytes(b"pas une video")
    assert vd.sample_aspect(junk) == "" and vd.ensure_square_pixels(junk)["convertie"] is False


@needs_ffmpeg
def test_square_pixel_conversion_keeps_duration_and_widens_image(tmp_path):
    import cv2
    hdv = tmp_path / "video.mkv"
    _make(hdv, "720x540", "4/3")
    info = vd.ensure_square_pixels(hdv)
    assert info["convertie"] and info["rapport"] == "4:3" and info["chemin"] == tmp_path / "video.mp4"
    assert not hdv.exists() and not list(tmp_path.glob("*_carre.mp4"))
    cap = cv2.VideoCapture(str(info["chemin"]))
    w, h, n = cap.get(cv2.CAP_PROP_FRAME_WIDTH), cap.get(cv2.CAP_PROP_FRAME_HEIGHT), cap.get(cv2.CAP_PROP_FRAME_COUNT)
    cap.release()
    assert (w, h) == (960, 540) and n == 50  # 2 s à 25 i/s : instants conservés
    square = tmp_path / "sq.mp4"
    _make(square, "640x360", "1")
    before = square.read_bytes()
    assert vd.ensure_square_pixels(square)["convertie"] is False and square.read_bytes() == before


def test_tracking_job_refuses_when_square_conversion_impossible(web, tmp_path, monkeypatch):  # noqa: F811
    client, _ = web
    out = _synth(tmp_path, seconds=3)
    client.post("/test-login/1")
    r = client.post("/tracking-3d/upload", data={"title": "HDV"},
                    files={"video": ("q1.mp4", (out / "video.mp4").read_bytes(), "video/mp4")}, follow_redirects=False)
    job_id = int(r.headers["location"].split("/")[3])

    def refuse(path, timeout=3600):
        raise ValueError("vidéo à pixels non carrés (rapport 4:3) et conversion en pixels carrés impossible : "
                         "la calibration de la caméra serait faussée.")
    monkeypatch.setattr(vd, "ensure_square_pixels", refuse)
    assert client.post(f"/tracking-3d/jobs/{job_id}/start", json={"start_s": 0, "end_s": 3, "ocr": False,
                                                                  "overlay": False}).status_code == 200
    st = client.get(f"/tracking-3d/jobs/{job_id}/status").json()
    assert st["status"] == "error" and "pixels non carrés" in st["message"]
