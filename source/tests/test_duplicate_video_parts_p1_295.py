"""P1-295 : même fichier vidéo sélectionné deux fois (« Q1.mp4 » et « Q1 (1).mp4 ») → refusé, jamais assemblé.

Avant : les deux copies étaient assemblées, la durée du match et chaque action (buts, tirs, temps de jeu) doublées."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import pytest

from services.video_parts import duplicate_message, duplicate_parts

try:  # fixture de l'application locale (routes /analyser), seulement si fastapi est installé
    from tests.test_local_match_report import local_web  # noqa: F401
except Exception:  # pragma: no cover
    @pytest.fixture
    def local_web():
        pytest.skip("fastapi requis")


def test_identical_content_detected_whatever_the_name(tmp_path):
    a, b, c, d = (tmp_path / n for n in ("a", "b", "c", "d"))
    a.write_bytes(b"x" * 1000)
    b.write_bytes(b"y" * 1000)  # même taille, contenu différent : pas un doublon
    c.write_bytes(b"x" * 1000)
    d.write_bytes(b"x" * 999)
    found = duplicate_parts([(a, "Q1.mp4"), (b, "Q2.mp4"), (c, "Q1 (1).mp4"), (d, "Q3.mp4"),
                             (tmp_path / "absent", "Q4.mp4")])
    assert found == [("Q1 (1).mp4", "Q1.mp4")]
    msg = duplicate_message(found)
    assert "« Q1 (1).mp4 » est identique à « Q1.mp4 »" in msg and "retire le doublon" in msg
    assert duplicate_parts([(a, "Q1.mp4"), (b, "Q2.mp4")]) == []


def test_upload_of_same_file_twice_is_refused_and_cleaned(monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    from analysis_product_routes import UPLOAD_DIR
    from db import SessionLocal
    from main import app
    from models import Match, Team
    client = TestClient(app)
    email = f"p1295-{uuid.uuid4().hex[:10]}@example.com"
    assert client.post("/register", data={"name": "T", "email": email, "password": "password123"},
                       follow_redirects=False).status_code == 303
    before = set(UPLOAD_DIR.iterdir())
    team = f"Equipe {uuid.uuid4().hex[:6]}"
    data = b"\x00\x00\x00\x18ftypmp42" + os.urandom(4096)
    r = client.post("/matches", data={"team_name": team, "opponent": "Adv", "video_url": ""},
                    files=[("video_file", ("Q1.mp4", data, "video/mp4")),
                           ("video_file", ("Q2.mp4", os.urandom(4096), "video/mp4")),
                           ("video_file", ("Q1 (1).mp4", data, "video/mp4"))],
                    follow_redirects=False)
    assert r.status_code == 400
    assert "Q1 (1).mp4" in r.text and "Q1.mp4" in r.text and "double" in r.text
    assert set(UPLOAD_DIR.iterdir()) == before  # aucune partie laissée sur le disque
    with SessionLocal() as db:
        assert not db.query(Match).join(Team, Match.team_id == Team.id).filter(Team.name == team).count()


def test_duplicate_streams_resets_position():
    import io
    from services.video_parts import duplicate_streams
    a, b, c = io.BytesIO(b"abc" * 10), io.BytesIO(b"abd" * 10), io.BytesIO(b"abc" * 10)
    a.read(5)
    assert duplicate_streams([(a, "Q1.mp4"), (b, "Q2.mp4"), (c, "copie.mp4")]) == [("copie.mp4", "Q1.mp4")]
    assert a.tell() == 0 and c.read() == b"abc" * 10


def test_tracking3d_multi_upload_refuses_same_file_twice(tmp_path, monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    import tracking3d_routes as t3d
    from main import app
    monkeypatch.setattr(t3d, "UPLOAD_ROOT", tmp_path / "t3d")
    monkeypatch.setenv("AQUAMETRIC_LOCAL", "1")
    stored = []

    async def fake_store(video, d):
        stored.append(video.filename)
        return {"video_name": video.filename, "duration_s": 480.0}
    monkeypatch.setattr(t3d, "_store_video", fake_store)
    client = TestClient(app)
    email = f"p1295b-{uuid.uuid4().hex[:10]}@example.com"
    assert client.post("/register", data={"name": "T", "email": email, "password": "password123"},
                       follow_redirects=False).status_code == 303
    files = [("video", ("Q1.mp4", b"same" * 100, "video/mp4")), ("video", ("Q2.mp4", b"diff" * 100, "video/mp4")),
             ("video", ("Q1 (1).mp4", b"same" * 100, "video/mp4"))]
    data = {"mode": "tracking", "title": "Match", "team_a_name": "Blancs", "team_b_name": "Bleus"}
    r = client.post("/tracking-3d/new", data=data, files=files, follow_redirects=False)
    assert r.status_code == 400 and "Q1 (1).mp4" in r.text
    assert stored == []  # refusé avant tout enregistrement


def test_part_already_assembled_is_recognised_from_manifest(tmp_path):
    import shutil
    import subprocess
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg requis")
    from services.video_parts import concat_parts, duplicate_of_manifest

    def clip(name, seconds, color):
        path = tmp_path / name
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                        f"color=c={color}:size=160x90:rate=25:duration={seconds}", "-c:v", "libx264", "-pix_fmt",
                        "yuv420p", str(path)], check=True)
        return path
    q1, q2 = clip("q1.mp4", 2, "red"), clip("q2.mp4", 2, "blue")
    keep1, keep2 = tmp_path / "re_q2.mp4", tmp_path / "q3.mp4"
    shutil.copyfile(q2, keep1)
    clip("q3.mp4", 2, "green")
    manifest = concat_parts([q1, q2], tmp_path / "match.mp4", names=["Q1.mp4", "Q2.mp4"])
    assert all(r.get("sha256") and r.get("size") for r in manifest["parts"])
    found = duplicate_of_manifest(manifest, [(keep1, "Q2 (1).mp4"), (keep2, "Q3.mp4")])
    assert found == [("Q2 (1).mp4", "Q2.mp4")]
    assert duplicate_of_manifest({"parts": [{"name": "ancien", "duration": 2}]}, [(keep1, "x.mp4")]) == []


def test_local_regroup_refuses_same_video_analysed_twice(local_web):
    import tracking3d_routes as t3d
    from local_start_routes import LOCAL_EMAIL
    from models import User
    client, factory, _started = local_web
    assert client.get("/analyser").status_code == 200  # session locale ouverte
    with factory() as db:
        user = db.query(User).filter_by(email=LOCAL_EMAIL).one()
        ids = []
        for name, content in (("Q1.mp4", b"same" * 50), ("Q2.mp4", b"other" * 40), ("Q1 copie.mp4", b"same" * 50)):
            job = t3d.Tracking3DJob(owner_id=user.id, token=uuid.uuid4().hex, mode="tracking", video_name=name,
                                    team_a_name="A", team_b_name="B")
            db.add(job)
            db.commit()
            d = t3d._dir(job)
            d.mkdir(parents=True, exist_ok=True)
            (d / "video.mp4").write_bytes(content)
            ids.append(job.id)
    r = client.post("/analyser/match/regrouper", data={"job_id": [str(i) for i in ids]}, follow_redirects=False)
    assert r.status_code == 400 and "Q1 copie.mp4" in r.text and "Q1.mp4" in r.text
    r = client.post("/analyser/match/regrouper", data={"job_id": [str(ids[0]), str(ids[1])]}, follow_redirects=False)
    assert r.status_code == 303
