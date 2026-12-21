"""P3-412 : fichier SON seul (enregistrement audio en .mp4 ; .m4a est déjà refusé par son extension) importé comme vidéo du match.

Avant : match créé, analyse en échec « fichier corrompu, export incomplet ou format non vidéo » (fichier unique) ou
« Assemblage impossible : … aucune piste vidéo décodable » (plusieurs parties). Maintenant : refus clair à l'import,
aucun match créé, aucun fichier laissé sur le disque."""
import os
import shutil
import subprocess
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import pytest

from services.video_parts import audio_only, audio_only_message

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg requis")


def _ff(*args):
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *args], check=True)


@needs_ffmpeg
def test_audio_only_detection(tmp_path):
    sound, video, junk = tmp_path / "son.mp4", tmp_path / "v.mp4", tmp_path / "x.mp4"
    _ff("-f", "lavfi", "-i", "sine=duration=2", "-c:a", "aac", str(sound))
    _ff("-f", "lavfi", "-i", "testsrc=size=160x120:rate=10:duration=2", "-f", "lavfi", "-i", "sine=duration=2",
        "-pix_fmt", "yuv420p", "-shortest", str(video))
    junk.write_bytes(b"\x00\x00\x00\x18ftypmp42" + os.urandom(2048))
    assert audio_only(sound) is True
    assert audio_only(video) is False and audio_only(junk) is False and audio_only(tmp_path / "absent.mp4") is False
    assert audio_only_message(["a.mp4"]).startswith("« a.mp4 » ne contient que du son")
    assert "ne contiennent" in audio_only_message(["a.mp4", "b.mp4"])


@needs_ffmpeg
def test_upload_of_sound_file_is_refused_before_creating_the_match(tmp_path):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    from analysis_product_routes import UPLOAD_DIR
    from db import SessionLocal
    from main import app
    from models import Match, Team
    sound, video = tmp_path / "son.mp4", tmp_path / "v.mp4"
    _ff("-f", "lavfi", "-i", "sine=duration=2", "-c:a", "aac", str(sound))
    _ff("-f", "lavfi", "-i", "testsrc=size=160x120:rate=10:duration=2", "-pix_fmt", "yuv420p", str(video))
    client = TestClient(app)
    email = f"p3412-{uuid.uuid4().hex[:10]}@example.com"
    assert client.post("/register", data={"name": "T", "email": email, "password": "password123"},
                       follow_redirects=False).status_code == 303
    before = set(UPLOAD_DIR.iterdir())
    for files in ([("video_file", ("Q1.mp4", sound.read_bytes(), "video/mp4"))],
                  [("video_file", ("Q1.mp4", video.read_bytes(), "video/mp4")),
                   ("video_file", ("Q2.mp4", sound.read_bytes(), "video/mp4"))]):
        team = f"Equipe {uuid.uuid4().hex[:6]}"
        r = client.post("/matches", data={"team_name": team, "opponent": "Adv", "video_url": ""}, files=files,
                        follow_redirects=False)
        assert r.status_code == 400, r.text
        name = files[-1][1][0]
        assert f"« {name} » ne contient que du son" in r.text
        assert set(UPLOAD_DIR.iterdir()) == before
        with SessionLocal() as db:
            assert not db.query(Match).join(Team, Match.team_id == Team.id).filter(Team.name == team).count()
