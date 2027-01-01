"""Parcours d'import vidéo unique (AnalysisJob) et rapport relié aux statistiques complètes."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient
from sqlalchemy import select

from main import app
from db import SessionLocal
from models import AnalysisJob, Match, Team
from tests.tiny_video import tiny_mp4


def _client():
    client = TestClient(app)
    email = f"import-{uuid.uuid4().hex[:10]}@example.com"
    r = client.post("/register", data={"name": "Import", "email": email, "password": "password123"}, follow_redirects=False)
    assert r.status_code == 303
    return client


def test_upload_queues_single_tracked_workflow_and_keeps_chosen_category(monkeypatch):
    import services.complete_analysis_runner as complete
    import services.deep_analysis_sequences as sequences
    calls = []
    monkeypatch.setattr(complete, "run_complete_analysis", lambda *a, **kw: calls.append("analysis"))
    monkeypatch.setattr(sequences, "materialize_deep_sequence_pack", lambda *a, **kw: calls.append("media"))
    client = _client()
    team_name = f"Equipe masculine {uuid.uuid4().hex[:6]}"
    r = client.post(
        "/matches",
        data={"team_name": team_name, "category": "Men", "opponent": "Adversaire", "video_url": ""},
        files={"video_file": ("match.mp4", tiny_mp4(48), "video/mp4")},
        follow_redirects=False,
    )
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].rstrip("/").rsplit("/", 1)[-1])
    assert calls == ["analysis", "media"]
    with SessionLocal() as db:
        match = db.get(Match, match_id)
        assert db.get(Team, match.team_id).category == "Men"
        jobs = db.scalars(select(AnalysisJob).where(AnalysisJob.match_id == match_id,
                                                   AnalysisJob.stage == "video_workflow")).all()
        assert len(jobs) == 1 and jobs[0].status == "complete" and jobs[0].progress == 100
        assert match.status == "analysis_ready"
    status = client.get(f"/api/premium/matches/{match_id}/status").json()
    assert status["status"] == "analysis_ready" and status["analysis_flow"] is True


def test_failed_upload_analysis_is_reported_not_hidden(monkeypatch):
    import services.complete_analysis_runner as complete

    def boom(*a, **kw):
        raise RuntimeError("vidéo illisible")
    monkeypatch.setattr(complete, "run_complete_analysis", boom)
    client = _client()
    r = client.post(
        "/matches",
        data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv", "video_url": ""},
        files={"video_file": ("match.mp4", tiny_mp4(49), "video/mp4")},
        follow_redirects=False,
    )
    match_id = int(r.headers["location"].rstrip("/").rsplit("/", 1)[-1])
    with SessionLocal() as db:
        job = db.scalar(select(AnalysisJob).where(AnalysisJob.match_id == match_id))
        assert job.status == "failed" and db.get(Match, match_id).status == "analysis_failed"


def test_upload_rejects_non_video_content_type():
    client = _client()
    r = client.post(
        "/matches",
        data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv", "video_url": ""},
        files={"video_file": ("match.mp4", b"MZ", "text/plain")},
        follow_redirects=False,
    )
    assert r.status_code == 400


def test_result_page_links_full_statistics_import_and_relaunch(monkeypatch):
    import services.complete_analysis_runner as complete
    import services.deep_analysis_sequences as sequences
    monkeypatch.setattr(complete, "run_complete_analysis", lambda *a, **kw: None)
    monkeypatch.setattr(sequences, "materialize_deep_sequence_pack", lambda *a, **kw: None)
    client = _client()
    r = client.post(
        "/matches",
        data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv", "video_url": ""},
        files={"video_file": ("match.mp4", tiny_mp4(32), "video/mp4")},
        follow_redirects=False,
    )
    match_id = int(r.headers["location"].rstrip("/").rsplit("/", 1)[-1])
    page = client.get(f"/matches/{match_id}/analysis/result")
    assert page.status_code == 200
    html = page.text
    assert 'id="fullStatistics"' in html
    assert f'href="/matches/{match_id}/statistiques"' in html
    assert f'href="/matches/{match_id}/statistiques_joueuses.csv"' in html and 'id="statsSpreadsheets"' in html
    assert f'href="/matches/{match_id}/codage"' in html
    assert f'action="/matches/{match_id}/codage/import"' in html and 'name="files"' in html and "multiple" in html
    assert f'action="/matches/{match_id}/analysis/start"' in html
    # Le rapport statistique reste accessible et honnête sans codage.
    stats = client.get(f"/matches/{match_id}/statistiques")
    assert stats.status_code == 200 and "Aucun codage statistique" in stats.text


def _clip(path, seconds):
    import subprocess
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    f"testsrc=size=320x180:rate=15:duration={seconds}", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    str(path)], check=True)
    return path.read_bytes()


def test_several_video_files_of_one_match_are_assembled_in_name_order(tmp_path, monkeypatch):
    import shutil
    import pytest
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg requis")
    import services.complete_analysis_runner as complete
    import services.deep_analysis_sequences as sequences
    from analysis_product_routes import UPLOAD_DIR
    from services.video_parts import read_manifest
    seen = []
    monkeypatch.setattr(complete, "run_complete_analysis", lambda db, match, *a, **kw: seen.append(match.video_path))
    monkeypatch.setattr(sequences, "materialize_deep_sequence_pack", lambda *a, **kw: None)
    q1, q2 = _clip(tmp_path / "a.mp4", 2), _clip(tmp_path / "b.mp4", 3)
    client = _client()
    before = set(UPLOAD_DIR.iterdir())
    r = client.post(
        "/matches",
        data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv", "video_url": ""},
        files=[("video_file", ("Q2.mp4", q2, "video/mp4")), ("video_file", ("Q1.mp4", q1, "video/mp4"))],
        follow_redirects=False,
    )
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].rstrip("/").rsplit("/", 1)[-1])
    with SessionLocal() as db:
        match = db.get(Match, match_id)
        job = db.scalar(select(AnalysisJob).where(AnalysisJob.match_id == match_id))
        assert job.status == "complete" and match.status == "analysis_ready"
        assert match.video_path and seen == [match.video_path]
        manifest = read_manifest(UPLOAD_DIR / match.video_path)
    assert [p["name"] for p in manifest["parts"]] == ["Q1.mp4", "Q2.mp4"]
    assert abs(manifest["duration"] - 5) < 0.6 and abs(manifest["parts"][1]["offset"] - 2) < 0.3
    # Les parties temporaires sont supprimées : seule la vidéo assemblée (et son manifeste) reste.
    new_files = {p.name for p in set(UPLOAD_DIR.iterdir()) - before}
    assert new_files == {match.video_path, match.video_path + ".parts.json"}
    assert client.get(f"/matches/{match_id}/video").status_code == 200
    page = client.get(f"/matches/{match_id}/analysis/result").text
    assert 'id="videoParts"' in page and "Q1.mp4" in page and "Q2.mp4" in page
    portable = client.get(f"/matches/{match_id}/analysis/report.html").text
    assert 'id="videoParts"' in portable and "Q1.mp4" in portable


def test_mkv_and_avi_uploads_are_converted_to_mp4_before_analysis_p2_119(tmp_path, monkeypatch):
    """P2-119 : .mkv seul puis .avi + .mp4 en plusieurs parties → .mp4 lisible, originaux supprimés, analyse lancée."""
    import shutil
    import subprocess
    import pytest
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg requis")
    import services.complete_analysis_runner as complete
    import services.deep_analysis_sequences as sequences
    from analysis_product_routes import UPLOAD_DIR
    from services.video_parts import read_manifest
    seen = []
    monkeypatch.setattr(complete, "run_complete_analysis", lambda db, match, *a, **kw: seen.append(match.video_path))
    monkeypatch.setattr(sequences, "materialize_deep_sequence_pack", lambda *a, **kw: None)

    def encode(name, codec):
        path = tmp_path / name
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                        "testsrc=size=320x180:rate=15:duration=2", "-c:v", codec, "-pix_fmt", "yuv420p", str(path)],
                       check=True)
        return path.read_bytes()

    client = _client()
    before = set(UPLOAD_DIR.iterdir())
    r = client.post("/matches", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv"},
                    files={"video_file": ("match.mkv", encode("m.mkv", "libx264"), "video/x-matroska")},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].rstrip("/").rsplit("/", 1)[-1])
    with SessionLocal() as db:
        match = db.get(Match, match_id)
        job = db.scalar(select(AnalysisJob).where(AnalysisJob.match_id == match_id))
        assert job.status == "complete" and match.video_path.endswith(".mp4") and seen == [match.video_path]
    # P1-2562 : le nom d'origine (« match.mkv ») suit la vidéo convertie ; aucune copie .mkv laissée
    assert {p.name for p in set(UPLOAD_DIR.iterdir()) - before} == {match.video_path, match.video_path + ".name.txt"}
    assert (UPLOAD_DIR / (match.video_path + ".name.txt")).read_text(encoding="utf-8") == "match.mkv"
    assert client.get(f"/matches/{match_id}/video").status_code == 200

    seen.clear()
    before = set(UPLOAD_DIR.iterdir())
    r = client.post("/matches", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv"},
                    files=[("video_file", ("Q2.mp4", _clip(tmp_path / "b.mp4", 2), "video/mp4")),
                           ("video_file", ("Q1.avi", encode("a.avi", "mpeg4"), "video/x-msvideo"))],
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].rstrip("/").rsplit("/", 1)[-1])
    with SessionLocal() as db:
        match = db.get(Match, match_id)
        job = db.scalar(select(AnalysisJob).where(AnalysisJob.match_id == match_id))
        assert job.status == "complete", job.message
        assert match.video_path.endswith(".mp4") and seen == [match.video_path]
        manifest = read_manifest(UPLOAD_DIR / match.video_path)
    assert [p["name"] for p in manifest["parts"]] == ["Q1.avi", "Q2.mp4"] and abs(manifest["duration"] - 4) < 0.6
    assert {p.name for p in set(UPLOAD_DIR.iterdir()) - before} == {match.video_path, match.video_path + ".parts.json"}


def test_corrupt_mkv_upload_fails_with_french_message_p2_119(monkeypatch):
    import services.video_readable as _vr  # P2-1255 : fichier qui passe le contrôle d’import mais échoue ensuite
    monkeypatch.setattr(_vr, "refused_at_import", lambda path: False)
    import shutil
    import pytest
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg requis")
    import services.complete_analysis_runner as complete
    calls = []
    monkeypatch.setattr(complete, "run_complete_analysis", lambda *a, **kw: calls.append(1))
    client = _client()
    r = client.post("/matches", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv"},
                    files={"video_file": ("match.mkv", b"pas une video", "video/x-matroska")}, follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].rstrip("/").rsplit("/", 1)[-1])
    with SessionLocal() as db:
        match = db.get(Match, match_id)
        job = db.scalar(select(AnalysisJob).where(AnalysisJob.match_id == match_id))
        assert job.status == "failed" and match.status == "analysis_failed" and "Import impossible" in job.message
    assert calls == []


def test_unreadable_part_fails_explicitly_without_analysis(tmp_path, monkeypatch):
    import services.video_readable as _vr  # P2-1255 : fichier qui passe le contrôle d’import mais échoue ensuite
    monkeypatch.setattr(_vr, "refused_at_import", lambda path: False)
    import shutil
    import pytest
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg requis")
    import services.complete_analysis_runner as complete
    calls = []
    monkeypatch.setattr(complete, "run_complete_analysis", lambda *a, **kw: calls.append(1))
    client = _client()
    r = client.post(
        "/matches",
        data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv", "video_url": ""},
        files=[("video_file", ("Q1.mp4", _clip(tmp_path / "a.mp4", 1), "video/mp4")),
               ("video_file", ("Q2.mp4", b"pas une video", "video/mp4"))],
        follow_redirects=False,
    )
    match_id = int(r.headers["location"].rstrip("/").rsplit("/", 1)[-1])
    with SessionLocal() as db:
        job = db.scalar(select(AnalysisJob).where(AnalysisJob.match_id == match_id))
        assert job.status == "failed" and "Partie 2" in job.message
        assert db.get(Match, match_id).status == "analysis_failed" and not calls


def test_running_upload_stays_active_beyond_job_age_window(monkeypatch):
    from contextlib import contextmanager
    from types import SimpleNamespace
    import video_action_routes as routes
    import services.complete_analysis_runner as complete
    import services.deep_analysis_sequences as sequences
    stale_db = SimpleNamespace(scalar=lambda *a, **kw: None)     # aucun job récent en base
    observed = []
    match, job = SimpleNamespace(id=4242, status=""), SimpleNamespace(status="queued", progress=0, message="")

    @contextmanager
    def session():
        yield SimpleNamespace(get=lambda model, key: match if model is Match else job,
                              commit=lambda: None, rollback=lambda: None)
    monkeypatch.setattr(routes, "SessionLocal", session)
    monkeypatch.setattr(complete, "run_complete_analysis",
                        lambda *a, **kw: observed.append(routes.workflow_active(stale_db, 4242)))
    monkeypatch.setattr(sequences, "materialize_deep_sequence_pack", lambda *a, **kw: None)
    assert routes.workflow_active(stale_db, 4242) is False
    routes.upload_analysis_background(4242, 1, False)
    assert observed == [True]                                    # actif pendant le traitement
    assert routes.workflow_active(stale_db, 4242) is False       # libéré à la fin
    assert match.status == "analysis_ready"


def test_youtube_link_match_can_attach_its_video_file_and_analyse(monkeypatch):
    import services.complete_analysis_runner as complete
    import services.deep_analysis_sequences as sequences
    calls = []
    monkeypatch.setattr(complete, "run_complete_analysis", lambda db, match, *a, **kw: calls.append(match.video_path))
    monkeypatch.setattr(sequences, "materialize_deep_sequence_pack", lambda *a, **kw: None)
    client = _client()
    url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": url, "input_device": "phone"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    page = client.get(f"/matches/{match_id}/analysis/result").text
    assert f'action="/matches/{match_id}/video/attach"' in page and "ne télécharge pas les vidéos YouTube" in page
    # Sans fichier, le codage se fait sur le lecteur YouTube du lien.
    assert 'id="youtubeCodingHint"' in page
    assert 'data-youtube-id="dQw4w9WgXcQ"' in client.get(f"/matches/{match_id}/codage").text
    r = client.post(f"/matches/{match_id}/video/attach", files={"video_file": ("match.mp4", tiny_mp4(32), "video/mp4")},
                    follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/matches/{match_id}/analysis/result"
    with SessionLocal() as db:
        match = db.get(Match, match_id)
        assert match.video_source == "upload" and match.video_path and match.video_url == url
        assert calls == [match.video_path] and match.status == "analysis_ready"
        jobs = db.scalars(select(AnalysisJob).where(AnalysisJob.match_id == match_id)).all()
        assert len(jobs) == 1 and jobs[0].status == "complete"
    # Une vidéo déjà importée n'est pas remplacée silencieusement ; le formulaire disparaît.
    again = client.post(f"/matches/{match_id}/video/attach", files={"video_file": ("b.mp4", b"x", "video/mp4")})
    assert again.status_code == 409
    assert f'action="/matches/{match_id}/video/attach"' not in client.get(f"/matches/{match_id}/analysis/result").text
    # Avec le fichier importé, le codage utilise la vidéo importée (plus le lecteur YouTube).
    assert 'data-youtube-id' not in client.get(f"/matches/{match_id}/codage").text


def test_attach_video_requires_owner():
    owner = _client()
    r = owner.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                 "video_url": "https://www.youtube.com/watch?v=abc", "input_device": "phone"},
                   follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    other = _client()
    r = other.post(f"/matches/{match_id}/video/attach", files={"video_file": ("m.mp4", b"x", "video/mp4")})
    assert r.status_code == 404


def test_result_page_summarises_imported_stats_coverage():
    client = _client()
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": "https://www.youtube.com/watch?v=abc", "input_device": "phone"},
                    follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    assert 'id="codingSummary"' not in client.get(f"/matches/{match_id}/analysis/result").text
    csv_text = ("periode,chrono,equipe,joueur,type,issue\n1,07:00,A,4,tir,but\n1,06:00,B,7,tir,arret\n"
                "2,05:00,B,3,tir,but\n2,04:00,B,3,tir,but\n")
    r = client.post(f"/matches/{match_id}/codage/import", files={"files": ("q1.csv", csv_text.encode(), "text/csv")},
                    data={"mode": "remplacer"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    html = client.get(f"/matches/{match_id}/analysis/result").text
    assert 'id="codingSummary"' in html and "4 événements" in html
    assert "1 – 2" in html and "Distances, vitesses, charge" in html and "Non mesuré" in html
    assert 'id="codedTimeline"' in html and "4 événements)" in html
    assert 'id="missingPeriods"' in html and "Périodes 3, 4 sans aucun événement codé" in html  # P1-58
    # P1-137 : le score du bandeau de tête n'est pas présenté comme final quand des périodes manquent.
    assert 'id="heroScorePartial"' in html and "partiel : périodes 3, 4 non codées" in html
    portable = client.get(f"/matches/{match_id}/analysis/report.html")
    assert portable.status_code == 200
    assert 'id="missingPeriods"' in portable.text
    assert 'id="codingSummary"' in portable.text and "1 – 2" in portable.text and "Non mesuré" in portable.text
    assert 'id="boxScoreSummary"' not in html
    sheet = "equipe,joueur,buts,tirs\nA,4,1,2\nB,3,2,3\n"
    r = client.post(f"/matches/{match_id}/codage/import", files={"files": ("feuille.csv", sheet.encode(), "text/csv")},
                    data={"mode": "remplacer"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    html = client.get(f"/matches/{match_id}/analysis/result").text
    assert 'id="boxScoreSummary"' in html and "2 joueuses, buts 1 – 2" in html
    assert "4 événements" in html  # la feuille de totaux ne remplace pas le codage


def test_coded_score_is_checked_against_scoreboard_reading(monkeypatch):
    import analysis_result_clean_v2 as page
    real = page.analysis_snapshot

    def with_ocr(db, match):
        snap = real(db, match)
        snap.setdefault("diagnostics", {})["latest_repeated_score"] = {"left": 4, "right": 1, "second": 1800.0}
        return snap
    monkeypatch.setattr(page, "analysis_snapshot", with_ocr)
    client = _client()
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": "https://www.youtube.com/watch?v=abc", "input_device": "phone"},
                    follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    csv_text = "periode,chrono,equipe,joueur,type,issue,video_s\n1,07:00,A,4,tir,but,95\n1,06:00,B,7,tir,but,\n"
    client.post(f"/matches/{match_id}/codage/import", files={"files": ("q1.csv", csv_text.encode(), "text/csv")},
                data={"mode": "remplacer"}, follow_redirects=False)
    html = client.get(f"/matches/{match_id}/analysis/result").text
    assert 'id="scoreCheck"' in html and 'data-status="ecart"' in html and "Écart à vérifier" in html
    assert f'href="/matches/{match_id}#t=95.0"' in html and "▶ 01:35" in html
    # P2-6 : vue unifiée, source étiquetée, ligne sans instant vidéo à la fin
    assert 'id="unifiedTimeline"' in html and "2 lignes (2 codées · 0 vérifiée · 0 candidat à vérifier)" in html
    assert html.count('data-source="codé"') == 2 and "1 ligne sans instant vidéo" in html
    portable = client.get(f"/matches/{match_id}/analysis/report.html").text
    assert 'id="unifiedTimeline"' in portable and "2 lignes : 2 codées" in portable


def test_full_app_youtube_parts_and_stats_only_match():
    """P2-15/P2-17/P0-8 dans l'application complète (ordre réel des routes)."""
    client = _client()
    url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": url, "input_device": "phone"}, follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    links = url + "\nhttps://youtu.be/AAAAAAAAAAA\n"
    r = client.post(f"/matches/{match_id}/youtube/parts", data={"links": links}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/matches/{match_id}/codage"
    assert client.post(f"/api/matches/{match_id}/youtube/parts/1/duration", json={"duration_s": 900}).status_code == 200
    page = client.get(f"/matches/{match_id}/analysis/result").text
    assert 'id="youtubeParts"' in page and "Partie 2" in page and "début à 15:00" in page
    assert 'id="youtubePartsCapture"' in page and "agrège la dernière capture de chaque partie" in page
    r = client.get(f"/matches/{match_id}/video/at?t=905", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "https://youtu.be/AAAAAAAAAAA?t=5s"
    detail = client.get(f"/matches/{match_id}").text
    assert 'id="youtubeParts"' in detail and "Partie 2" in detail and "début à 15:00" in detail
    assert f"/matches/{match_id}/video/at?t=900" in detail
    # Nouvelle analyse sans vidéo, depuis un fichier de stats.
    csv_text = "periode,chrono,equipe,joueur,type,issue,situation\n1,7:30,A,4,tir,but,jeu_place\n2,5:00,B,7,tir,but,penalty\n"
    r = client.post("/stats/import/new", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Men",
                                               "opponent": "Adv"},
                    files={"files": ("match.csv", csv_text.encode(), "text/csv")}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].endswith("/statistiques?import=1"), r.text
    report = client.get(r.headers["location"])
    assert report.status_code == 200 and "1 – 1" in report.text
    # Le dossier d'export complet contient les statistiques du match (P2-21), sans zéro inventé.
    import io
    import zipfile
    stats_match_id = int(r.headers["location"].split("/")[2])
    archive = client.get(f"/matches/{stats_match_id}/analysis/export.zip")
    assert archive.status_code == 200
    with zipfile.ZipFile(io.BytesIO(archive.content)) as z:
        names = z.namelist()
        def read(suffix):
            return z.read(next(n for n in names if n.endswith(suffix))).decode("utf-8-sig")
        assert "1 – 1" in read("/07_statistiques/rapport_statistique.html")
        coded = read("/07_statistiques/evenements_codes.csv")
        assert coded.startswith("periode") and coded.count("\n") >= 3
        assert not any(n.endswith("/07_statistiques/feuille_totaux.csv") for n in names)
        assert "\nButs,1,1\n" in read("/07_statistiques/statistiques_equipes.csv")
        assert read("/07_statistiques/statistiques_joueuses.csv").startswith("equipe,joueuse")
        assert read("/07_statistiques/statistiques_periodes.csv").startswith("equipe,periode,buts")
        assert "cellule vide = non mesuré" in read("/07_statistiques/README.txt")
        assert "Suivi vidéo calibré : absent" in read("/07_statistiques/README.txt")
        assert "(défaut de la catégorie)" in read("/07_statistiques/README.txt")   # P1-28 : terrain écrit
        assert not any("/08_suivi_video/" in n for n in names)
        assert "07_statistiques" in read("/00_README.txt")


def test_capture_page_for_one_youtube_part_uses_its_link_and_known_offset():
    """P2-18 (a) : capture d'une partie YouTube précise, décalage connu sinon refus (rien n'est deviné)."""
    client = _client()
    url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": url}, follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    client.post(f"/matches/{match_id}/youtube/parts", data={"links": url + "\nhttps://youtu.be/AAAAAAAAAAA\n"})
    base = f"/matches/{match_id}/analysis/browser-capture"
    assert client.get(base + "?partie=2").status_code == 409          # durée de la partie 1 pas encore relevée
    assert client.get(base + "?partie=3").status_code == 404
    assert client.post(f"/api/matches/{match_id}/youtube/parts/1/duration", json={"duration_s": 900}).status_code == 200
    page = client.get(base + "?partie=2")
    assert page.status_code == 200
    assert 'const rawVideoUrl = "https://youtu.be/AAAAAAAAAAA";' in page.text
    assert "f.append('youtube_part','2')" in page.text and 'id="youtubePartCapture"' in page.text and "15:00" in page.text
    plain = client.get(base).text
    assert "youtube_part" not in plain and 'id="youtubePartCapture"' not in plain
    session = client.post(base + "/session", data={"source_start_second": "0", "source_duration_seconds": "1200",
                                                    "youtube_part": "2"})
    assert session.status_code == 200, session.text
    body = session.json()
    assert body["youtube_part"] == 2 and body["youtube_part_offset_s"] == 900.0
    assert client.post(base + "/session", data={"youtube_part": "5"}).status_code == 404


def test_each_youtube_part_capture_keeps_its_own_shifted_candidates():
    """P2-18 (b) : la capture d'une partie garde ses candidats, recalés sur la chronologie du match."""
    from analysis_product_routes import CAPTURE_SESSION_ROOT
    from capture_turbo_routes_v16 import _record_part_analyses_safely
    from models import AutonomousAnalysis, AutonomousEventCandidate, VisionAnalysis
    client = _client()
    url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": url}, follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    client.post(f"/matches/{match_id}/youtube/parts", data={"links": url + "\nhttps://youtu.be/AAAAAAAAAAA\n"})
    client.post(f"/api/matches/{match_id}/youtube/parts/1/duration", json={"duration_s": 900})
    base = f"/matches/{match_id}/analysis/browser-capture"
    assert f'{base}?partie=2"' in client.get(f"/matches/{match_id}/analysis/result").text
    session_id = client.post(base + "/session", data={"source_duration_seconds": "600", "youtube_part": "2"}).json()["session_id"]
    root = next(CAPTURE_SESSION_ROOT.glob(f"*_m{match_id}_{session_id}"))
    _record_part_analyses_safely(match_id, root)          # rien produit encore : aucune analyse attribuée
    page = client.get(f"/matches/{match_id}/analysis/result").text
    assert 'data-part="2"' in page and "analyse en cours ou sans mesure" in page
    with SessionLocal() as db:
        db.add(VisionAnalysis(match_id=match_id, duration_seconds=600, sample_count=10, source_kind="browser_capture"))
        auto = AutonomousAnalysis(match_id=match_id)
        db.add(auto)
        db.flush()
        db.add(AutonomousEventCandidate(analysis_id=auto.id, match_id=match_id, second=42, event_type="goal_candidate",
                                        confidence_label="LOW"))
        db.commit()
    _record_part_analyses_safely(match_id, root)
    # Enrichissement d'une partie en cours : pas de 2e capture de partie simultanée (attribution croisée).
    import json
    state_path = root / "progress.json"
    state = json.loads(state_path.read_text())
    state_path.write_text(json.dumps(dict(state, enrichment_status="running")))
    assert client.post(base + "/session", data={"youtube_part": "1"}).status_code == 409
    state_path.write_text(json.dumps(dict(state, enrichment_status="complete")))
    page = client.get(f"/matches/{match_id}/analysis/result").text
    block = page.split('data-part="2"', 1)[1].split("</div>", 1)[0]
    assert "1 candidat automatique à vérifier" in block and "10:00 lues" in block
    assert f'href="/matches/{match_id}/video/at?t=942.0"' in block and "15:42" in block and "candidat à vérifier" in block


def test_main_report_aggregates_all_captured_youtube_parts():
    """P2-18 (b2) : le rapport automatique principal agrège la dernière capture de CHAQUE partie (instants recalés)."""
    from match_stats_models import MatchCapturePart
    from models import AutonomousAnalysis, AutonomousEventCandidate, VisionAnalysis
    from services.analysis_product import analysis_snapshot
    client = _client()
    url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": url}, follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    client.post(f"/matches/{match_id}/youtube/parts",
                data={"links": url + "\nhttps://youtu.be/AAAAAAAAAAA\nhttps://youtu.be/BBBBBBBBBBB\n"})
    with SessionLocal() as db:
        for part, offset, second in ((1, 0.0, 42.0), (2, 900.0, 30.0)):
            vision = VisionAnalysis(match_id=match_id, duration_seconds=600, sample_count=10, source_kind="browser_capture")
            auto = AutonomousAnalysis(match_id=match_id)
            db.add_all([vision, auto])
            db.flush()
            db.add(AutonomousEventCandidate(analysis_id=auto.id, match_id=match_id, second=second,
                                            event_type="goal_candidate", confidence_label="LOW"))
            db.add(MatchCapturePart(match_id=match_id, session_id=f"s{match_id}-{part}", part=part, offset_s=offset,
                                    vision_id=vision.id, autonomous_id=auto.id))
        db.commit()
        snap = analysis_snapshot(db, db.get(Match, match_id))
    assert [c["second"] for c in snap["automatic"]["candidates"]] == [42.0, 930.0]
    assert [c["partie"] for c in snap["automatic"]["candidates"]] == [1, 2]
    assert snap["vision"]["sample_count"] == 20 and snap["vision"]["duration_seconds"] == 1200
    assert "Parties non capturées : 3" in snap["vision"]["limitations"][0]
    assert snap["youtube_capture_parts"] == {"parts": [1, 2], "missing": [3]}
    # Une capture classique plus récente (non liée à une partie) reprend la main : rien n'est mélangé.
    with SessionLocal() as db:
        db.add(VisionAnalysis(match_id=match_id, duration_seconds=50, sample_count=3, source_kind="browser_capture"))
        db.commit()
        snap = analysis_snapshot(db, db.get(Match, match_id))
    assert snap["vision"]["sample_count"] == 3 and "youtube_capture_parts" not in snap


def test_part_captures_follow_their_video_when_youtube_list_changes():
    """P1-125 : liste des parties modifiée après capture — la capture suit SA vidéo ; vidéo retirée = hors rapport."""
    from match_stats_models import MatchCapturePart
    from models import AutonomousAnalysis, AutonomousEventCandidate, VisionAnalysis
    from services.analysis_product import analysis_snapshot
    client = _client()
    url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    other = "https://youtu.be/AAAAAAAAAAA"
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": url}, follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    client.post(f"/matches/{match_id}/youtube/parts", data={"links": url + "\n" + other + "\n"})
    client.post(f"/api/matches/{match_id}/youtube/parts/1/duration", json={"duration_s": 900})
    client.post(f"/api/matches/{match_id}/youtube/parts/2/duration", json={"duration_s": 600})
    with SessionLocal() as db:
        vision = VisionAnalysis(match_id=match_id, duration_seconds=600, sample_count=10, source_kind="browser_capture")
        auto = AutonomousAnalysis(match_id=match_id)
        db.add_all([vision, auto])
        db.flush()
        db.add(AutonomousEventCandidate(analysis_id=auto.id, match_id=match_id, second=30.0,
                                        event_type="goal_candidate", confidence_label="LOW"))
        db.add(MatchCapturePart(match_id=match_id, session_id=f"m{match_id}-2", part=2, offset_s=900.0,
                                vision_id=vision.id, autonomous_id=auto.id))
        db.commit()
        assert [c["second"] for c in analysis_snapshot(db, db.get(Match, match_id))["automatic"]["candidates"]] == [930.0]
    # Réordonné : la vidéo capturée devient la partie 1, son candidat à 30 s du début du match.
    assert client.post(f"/matches/{match_id}/youtube/parts", data={"links": other + "\n" + url + "\n"},
                       follow_redirects=False).status_code == 303
    with SessionLocal() as db:
        row = db.scalar(select(MatchCapturePart).where(MatchCapturePart.match_id == match_id))
        assert (row.part, row.offset_s) == (1, 0.0)
        snap = analysis_snapshot(db, db.get(Match, match_id))
        assert [(c["second"], c["partie"]) for c in snap["automatic"]["candidates"]] == [(30.0, 1)]
    page = client.get(f"/matches/{match_id}/analysis/result").text
    block = page.split('data-part="1"', 1)[1].split("</div>", 1)[0]
    assert "1 candidat automatique à vérifier" in block
    # Vidéo capturée retirée : capture détachée, plus comptée (rien n'est supprimé).
    client.post(f"/matches/{match_id}/youtube/parts", data={"links": url + "\n"})
    with SessionLocal() as db:
        row = db.scalar(select(MatchCapturePart).where(MatchCapturePart.match_id == match_id))
        assert row.part == 0 and db.get(VisionAnalysis, row.vision_id) is not None
        snap = analysis_snapshot(db, db.get(Match, match_id))
        assert snap["automatic"]["candidates"] == []


def test_part_capture_recorded_after_list_change_follows_captured_video():
    """P1-125 : liste réordonnée PENDANT la capture d'une partie — la ligne enregistrée suit la vidéo capturée."""
    from analysis_product_routes import CAPTURE_SESSION_ROOT
    from capture_turbo_routes_v16 import _record_part_analyses_safely
    from match_stats_models import MatchCapturePart
    client = _client()
    url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    other = "https://youtu.be/AAAAAAAAAAA"
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": url}, follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    client.post(f"/matches/{match_id}/youtube/parts", data={"links": url + "\n" + other + "\n"})
    client.post(f"/api/matches/{match_id}/youtube/parts/1/duration", json={"duration_s": 900})
    base = f"/matches/{match_id}/analysis/browser-capture"
    session_id = client.post(base + "/session", data={"source_duration_seconds": "600", "youtube_part": "2"}).json()["session_id"]
    root = next(CAPTURE_SESSION_ROOT.glob(f"*_m{match_id}_{session_id}"))
    client.post(f"/matches/{match_id}/youtube/parts", data={"links": other + "\n" + url + "\n"})
    _record_part_analyses_safely(match_id, root)
    with SessionLocal() as db:
        row = db.scalar(select(MatchCapturePart).where(MatchCapturePart.match_id == match_id))
        assert (row.part, row.offset_s) == (1, 0.0)


def test_part_capture_notes_full_video_duration_and_starts_at_its_own_link():
    """P1-126 : la durée notée pour une partie est celle de la vidéo entière (pas la fin d'une portée manuelle) ;
    la capture d'une partie démarre à l'instant de SON lien, pas à celui du lien de la partie 1."""
    from match_stats_routes import _youtube_parts
    client = _client()
    url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=465s"
    other = "https://youtu.be/AAAAAAAAAAA"
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": url}, follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    client.post(f"/matches/{match_id}/youtube/parts", data={"links": url + "\n" + other + "\n"})
    base = f"/matches/{match_id}/analysis/browser-capture"
    # Portée manuelle sans durée entière (ancienne page) : rien n'est noté (la fin de portée n'est pas la durée).
    client.post(base + "/session", data={"source_duration_seconds": "1200", "scope_mode": "manual",
                                         "analysis_scope_end_second": "1200", "youtube_part": "1"})
    with SessionLocal() as db:
        assert _youtube_parts(db, match_id)[0]["duration_s"] is None
    client.post(base + "/session", data={"source_duration_seconds": "1200", "scope_mode": "manual",
                                         "analysis_scope_end_second": "1200", "youtube_part_duration": "2400",
                                         "youtube_part": "1"})
    with SessionLocal() as db:
        assert _youtube_parts(db, match_id)[0]["duration_s"] == 2400
    page = client.get(base + "?partie=2").text
    assert 'id="sourceStart"' in page and 'value="0.0"' in page.split('id="sourceStart"', 1)[1].split(">", 1)[0]
    assert "window.__ytPartDuration=d" in page and "youtube_part_duration" in page


def test_result_page_labels_aggregated_part_candidates():
    """P2-18 (b2) : page résultat — candidats agrégés étiquetés par partie, lien « revoir » vers la bonne partie."""
    from match_stats_models import MatchCapturePart
    from models import AutonomousAnalysis, AutonomousEventCandidate
    client = _client()
    url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": url}, follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    client.post(f"/matches/{match_id}/youtube/parts", data={"links": url + "\nhttps://youtu.be/AAAAAAAAAAA\n"})
    with SessionLocal() as db:
        auto = AutonomousAnalysis(match_id=match_id)
        db.add(auto)
        db.flush()
        db.add(AutonomousEventCandidate(analysis_id=auto.id, match_id=match_id, second=30, event_type="goal_candidate",
                                        confidence_label="LOW", summary="pic visuel"))
        db.add(MatchCapturePart(match_id=match_id, session_id=f"r{match_id}-2", part=2, offset_s=900.0,
                                autonomous_id=auto.id))
        db.commit()
    page = client.get(f"/matches/{match_id}/analysis/result").text
    assert "Partie YouTube 2 (instant dans la chronologie du match)" in page
    assert f'href="/matches/{match_id}/video/at?t=930.0">revoir</a>' in page
    assert "parties 1 non capturées" in page
    import io, zipfile
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/matches/{match_id}/analysis/export.zip").content))
    csv_text = z.read(next(n for n in z.namelist() if n.endswith("04_sequences/auto_candidates.csv"))).decode("utf-8-sig")
    assert csv_text.splitlines()[0].endswith(",partie") and "930.0" in csv_text and csv_text.splitlines()[1].endswith(",2")


def test_extra_youtube_links_may_carry_labels_like_the_form_example():
    """P1-121 : « https://youtu.be/… (partie 2) » (exemple du formulaire) et « Q3 : … » acceptés ; lien non YouTube refusé."""
    client = _client()
    url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    data = {"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv", "video_url": url,
            "extra_video_urls": "https://youtu.be/AAAAAAAAAAA (partie 2)\nQ3 : https://youtu.be/BBBBBBBBBBB,https://youtu.be/CCCCCCCCCCC"}
    r = client.post("/analysis/url/create", data=data, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].endswith("&partie=1")
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    from match_stats_routes import _youtube_parts
    with SessionLocal() as db:
        assert [p["video_id"] for p in _youtube_parts(db, match_id)] == ["dQw4w9WgXcQ", "AAAAAAAAAAA", "BBBBBBBBBBB",
                                                                         "CCCCCCCCCCC"]
    data["extra_video_urls"] = "https://youtu.be/AAAAAAAAAAA (partie 2)\npartie 3 https://example.com/v.mp4"
    assert client.post("/analysis/url/create", data=data, follow_redirects=False).status_code == 400


def test_new_analysis_with_several_youtube_links_chains_part_captures():
    """P0-9 : plusieurs liens YouTube dès la création ; la capture d'une partie cale le début de la suivante."""
    client = _client()
    url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    bad = client.post("/analysis/url/create", data={"team_name": "X", "opponent": "Adv", "video_url": url,
                                                    "extra_video_urls": "https://example.com/v.mp4"},
                      follow_redirects=False)
    assert bad.status_code == 400
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": url,
                                                  "extra_video_urls": "https://youtu.be/AAAAAAAAAAA\n\nhttps://youtu.be/BBBBBBBBBBB"},
                    follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].endswith("&partie=1")
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    from match_stats_routes import _youtube_parts
    with SessionLocal() as db:
        assert [p["video_id"] for p in _youtube_parts(db, match_id)] == ["dQw4w9WgXcQ", "AAAAAAAAAAA", "BBBBBBBBBBB"]
    base = f"/matches/{match_id}/analysis/browser-capture"
    # P3-719 : l'aide au codage ne demande pas d'« ajouter les autres liens » déjà donnés
    result = client.get(f"/matches/{match_id}/analysis/result").text
    assert "Les 3 parties ci-dessus se codent" in result and "ajoute les autres liens" not in result
    assert client.get(r.headers["location"]).status_code == 200
    assert client.get(base + "?partie=2").status_code == 409
    # La session de capture de la partie 1 transmet la durée lue par le lecteur : la partie 2 devient calée.
    s1 = client.post(base + "/session", data={"source_duration_seconds": "905.5", "youtube_part": "1"})
    assert s1.status_code == 200, s1.text
    page = client.get(base + "?partie=2")
    assert page.status_code == 200 and "15:05" in page.text
    # Une durée déjà relevée n'est jamais écrasée.
    client.post(base + "/session", data={"source_duration_seconds": "100", "youtube_part": "1"})
    with SessionLocal() as db:
        assert _youtube_parts(db, match_id)[0]["duration_s"] == 905.5
    # Un seul lien : comportement inchangé (pas de parties, pas de ?partie).
    single = client.post("/analysis/url/create", data={"team_name": "Y", "opponent": "Adv", "video_url": url},
                         follow_redirects=False)
    assert "partie=" not in single.headers["location"]


def test_result_page_offers_next_youtube_part_capture():
    """P2-23 : après la capture d'une partie, la page résultat propose la partie suivante (si son début est calé)."""
    from match_stats_models import MatchCapturePart
    client = _client()
    url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": url}, follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    client.post(f"/matches/{match_id}/youtube/parts", data={"links": url + "\nhttps://youtu.be/AAAAAAAAAAA\n"})
    result = f"/matches/{match_id}/analysis/result"
    assert 'id="nextPartCapture"' not in client.get(result).text      # rien capturé : pas d'enchaînement
    with SessionLocal() as db:
        db.add(MatchCapturePart(match_id=match_id, session_id=f"n{match_id}-1", part=1, offset_s=0.0))
        db.commit()
    page = client.get(result).text
    block = page.split('id="nextPartCapture"', 1)[1].split("</p>", 1)[0]
    assert "pas encore calée" in block and "browser-capture?partie=2" not in block
    client.post(f"/api/matches/{match_id}/youtube/parts/1/duration", json={"duration_s": 900})
    block = client.get(result).text.split('id="nextPartCapture"', 1)[1].split("</p>", 1)[0]
    assert f"/matches/{match_id}/analysis/browser-capture?partie=2" in block and "Capturer la partie 2" in block


def test_masked_v2_post_matches_registration_is_removed():
    """P3-4 : l'enregistrement masqué `analysis_input_routes_v2` sur POST /matches est retiré. Avec FastAPI récent,
    les routeurs inclus (dont `premium_ingest_routes`) sont des entrées `_IncludedRouter` placées AVANT les routes
    ajoutées par `install_extensions` : POST /matches reste servi par `premium_create_match`
    (voir test_upload_queues_single_tracked_workflow_and_keeps_chosen_category)."""
    assert not any(getattr(r, "name", "") == "product_create_uploaded_match" for r in app.router.routes)


def test_masked_historic_post_matches_handlers_are_removed():
    """P3-3 : les anciens gestionnaires POST /matches masqués (`main.create_match`,
    `analysis_match_routes.universal_create_match`) et leur upload non validé `main.save_video_upload` sont retirés ;
    un POST /matches avec vidéo reste servi par l'import premium (fichier validé, travail d'analyse suivi)."""
    import main
    import analysis_match_routes
    assert not hasattr(main, "create_match") and not hasattr(main, "save_video_upload")
    assert not hasattr(analysis_match_routes, "universal_create_match")
    client = _client()
    r = client.post("/matches", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv"},
                    files={"video_file": ("match.txt", b"pas une video", "text/plain")}, follow_redirects=False)
    assert r.status_code == 400


def test_masked_historic_main_pages_removed_and_still_served():
    """P3-2 : les pages historiques de main.py masquées par des routes enregistrées avant elles sont retirées ;
    les mêmes adresses restent servies (par les routes qui les masquaient)."""
    import main
    for name in ("new_match_page", "start_analysis", "competitions_page", "scouting_detail", "national_teams_page",
                 "analysis_library_page", "analysis_library_detail"):
        assert not hasattr(main, name), name
    client = _client()
    for path in ("/matches/new", "/competitions", "/national-teams", "/analysis-library"):
        assert client.get(path).status_code == 200, path


def test_box_score_goals_checked_against_scoreboard_on_result_page(monkeypatch):
    """P1-61 : match analysé depuis une feuille de totaux seule — ses buts sont comparés au tableau relu (à vérifier)."""
    import analysis_result_clean_v2 as page
    real = page.analysis_snapshot

    def with_ocr(db, match):
        snap = real(db, match)
        snap.setdefault("diagnostics", {})["latest_repeated_score"] = {"left": 5, "right": 1, "second": 1800.0}
        return snap
    monkeypatch.setattr(page, "analysis_snapshot", with_ocr)
    client = _client()
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": "https://www.youtube.com/watch?v=abc", "input_device": "phone"},
                    follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    sheet = "equipe,joueur,buts,tirs\nA,4,1,2\nB,3,2,3\n"
    r = client.post(f"/matches/{match_id}/codage/import", files={"files": ("feuille.csv", sheet.encode(), "text/csv")},
                    data={"mode": "remplacer"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    html = client.get(f"/matches/{match_id}/analysis/result").text
    assert 'id="boxScoreCheck"' in html and 'data-status="ecart"' in html and "dans la feuille de totaux" in html
    portable = client.get(f"/matches/{match_id}/analysis/report.html").text  # P2-61 : aussi dans le rapport portable
    assert 'id="boxScoreSummary"' in portable and "buts 1 – 2" in portable and 'id="boxScoreCheck"' in portable


def test_parts_can_be_appended_to_an_imported_video(monkeypatch):
    """P2-62 : Q3/Q4 importées plus tard sont ajoutées À LA FIN de la vidéo déjà importée (manifeste fusionné,
    ancienne vidéo remplacée seulement après succès, analyse relancée) ; refus sans vidéo importée ou non propriétaire."""
    import json
    import services.complete_analysis_runner as complete
    import services.deep_analysis_sequences as sequences
    import services.video_parts as video_parts
    from analysis_product_routes import UPLOAD_DIR
    calls, assembled = [], []
    monkeypatch.setattr(complete, "run_complete_analysis", lambda db, match, *a, **kw: calls.append(match.video_path))
    monkeypatch.setattr(sequences, "materialize_deep_sequence_pack", lambda *a, **kw: None)

    def fake_concat(parts, target, *, names=None, timeout=3600):
        assert [p.is_file() for p in parts] == [True] * len(parts)
        target.write_bytes(b"".join(p.read_bytes() for p in parts))
        assembled.append(target.read_bytes())
        rows, offset = [], 0.0
        for i, name in enumerate(names):
            rows.append({"index": i + 1, "name": name, "duration": 100.0, "offset": offset}); offset += 100.0
        manifest = {"file": target.name, "method": "copy", "duration": offset, "parts": rows}
        video_parts.manifest_path(target).write_text(json.dumps(manifest), encoding="utf-8")
        return manifest
    monkeypatch.setattr(video_parts, "concat_parts", fake_concat)
    import services.video_convert as video_convert  # parties = vraies petites vidéos (P2-1253), assemblées telles quelles
    monkeypatch.setattr(video_convert, "needs_conversion", lambda part: False)
    client = _client()
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                                                  "input_device": "phone"}, follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    early = client.post(f"/matches/{match_id}/video/append", files={"video_file": ("Q3.mp4", b"q3", "video/mp4")})
    assert early.status_code == 409  # pas encore de vidéo importée
    r = client.post(f"/matches/{match_id}/video/attach", files={"video_file": ("Q1-Q2.mp4", tiny_mp4(33), "video/mp4")},
                    follow_redirects=False)
    assert r.status_code == 303
    from match_stats_models import MatchTracking
    with SessionLocal() as db:
        m = db.get(Match, match_id)
        first = m.video_path
        db.add(MatchTracking(match_id=match_id, owner_id=m.owner_id, status="done", progress=100, result_path="/x.json"))
        db.commit()
    assert 'id="appendMatchVideo"' in client.get(f"/matches/{match_id}/analysis/result").text
    stranger = _client()
    assert stranger.post(f"/matches/{match_id}/video/append",
                         files={"video_file": ("Q3.mp4", b"q3", "video/mp4")}).status_code == 404
    r = client.post(f"/matches/{match_id}/video/append",
                    files=[("video_file", ("Q4.mp4", tiny_mp4(4), "video/mp4")), ("video_file", ("Q3.mp4", tiny_mp4(3), "video/mp4"))],
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    with SessionLocal() as db:
        match = db.get(Match, match_id)
        assert match.video_path != first and not (UPLOAD_DIR / first).exists()
        # ordre des noms, après la vidéo existante (contenu relevé à l'assemblage : de vraies vidéos sont ensuite
        # réécrites par l'analyse, P2-1253)
        assert assembled == [tiny_mp4(33) + tiny_mp4(3) + tiny_mp4(4)] and (UPLOAD_DIR / match.video_path).is_file()
        manifest = video_parts.read_manifest(UPLOAD_DIR / match.video_path)
        # P1-2562 : la partie d'origine garde le nom du fichier importé, plus le nom technique d'enregistrement (first)
        assert [(p["name"], p["offset"]) for p in manifest["parts"]] == [("Q1-Q2.mp4", 0.0), ("Q3.mp4", 100.0), ("Q4.mp4", 200.0)]
        assert not (UPLOAD_DIR / (first + ".name.txt")).exists()
        assert calls[-1] == match.video_path and match.status == "analysis_ready"
        jobs = db.scalars(select(AnalysisJob).where(AnalysisJob.match_id == match_id)).all()
        assert len(jobs) == 2 and jobs[-1].status == "complete"
        tracking = db.scalar(select(MatchTracking).where(MatchTracking.match_id == match_id))
        assert tracking.status == "calibrated" and "relancer le suivi" in tracking.message  # suivi partiel retiré


def test_youtube_link_pasted_without_scheme_is_accepted():
    """P2-56 : « youtu.be/… » sans https:// (champ texte) est complété, pas refusé."""
    client = _client()
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": "Match : youtu.be/dQw4w9WgXcQ", "input_device": "phone"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    with SessionLocal() as db:
        match = db.get(Match, match_id)
        assert match.video_url == "https://youtu.be/dQw4w9WgXcQ" and match.video_source == "youtube"


def test_youtube_link_with_capitalized_host_is_accepted():
    """P2-332 : « Youtube.com/watch?v=… » (majuscule ajoutée par le clavier d'un téléphone) est reconnu comme YouTube."""
    client = _client()
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": "Youtube.com/watch?v=dQw4w9WgXcQ", "input_device": "phone"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    with SessionLocal() as db:
        match = db.get(Match, match_id)
        assert match.video_url == "https://youtube.com/watch?v=dQw4w9WgXcQ" and match.video_source == "youtube"


def test_stats_report_checks_score_against_scoreboard_reading(monkeypatch):
    """P2-63 : le rapport /statistiques compare aussi le score codé (sinon la feuille de totaux) au tableau relu."""
    import services.analysis_product as product
    real = product.analysis_snapshot
    reading = {"left": 4, "right": 1, "second": 1800.0}

    def with_ocr(db, match):
        snap = real(db, match)
        snap.setdefault("diagnostics", {})["latest_repeated_score"] = dict(reading)
        return snap
    monkeypatch.setattr(product, "analysis_snapshot", with_ocr)
    client = _client()

    def new_match():
        r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                      "video_url": "https://www.youtube.com/watch?v=abc",
                                                      "input_device": "phone"}, follow_redirects=False)
        return int(r.headers["location"].split("/matches/")[1].split("/")[0])
    match_id = new_match()
    csv_text = "periode,chrono,equipe,joueur,type,issue\n1,07:00,A,4,tir,but\n1,06:00,B,7,tir,but\n"
    client.post(f"/matches/{match_id}/codage/import", files={"files": ("q1.csv", csv_text.encode(), "text/csv")},
                data={"mode": "remplacer"}, follow_redirects=False)
    html = client.get(f"/matches/{match_id}/statistiques").text
    assert 'id="scoreBoardCheck"' in html and 'data-status="ecart"' in html and "Écart à vérifier" in html
    reading.update(left=1, right=1)
    html = client.get(f"/matches/{match_id}/statistiques").text
    assert 'id="scoreBoardCheck" data-status="concordant"' in html
    # feuille de totaux seule : ses buts sont contrôlés
    reading.update(left=5, right=1)
    other = new_match()
    sheet = "equipe,joueur,buts,tirs\nA,4,1,2\nB,3,2,3\n"
    client.post(f"/matches/{other}/codage/import", files={"files": ("feuille.csv", sheet.encode(), "text/csv")},
                data={"mode": "remplacer"}, follow_redirects=False)
    html = client.get(f"/matches/{other}/statistiques").text
    assert 'id="scoreBoardCheck" data-status="ecart"' in html and "dans la feuille de totaux" in html
    # sans lecture du tableau : rien d'affiché
    monkeypatch.setattr(product, "analysis_snapshot", real)
    assert 'id="scoreBoardCheck"' not in client.get(f"/matches/{match_id}/statistiques").text


def test_missing_part_inserted_before_existing_video_shifts_coded_instants(monkeypatch):
    """P2-64 : une période oubliée est insérée AVANT une partie ; les instants déjà codés après la coupe sont décalés."""
    import json
    import services.complete_analysis_runner as complete
    import services.deep_analysis_sequences as sequences
    import services.video_parts as video_parts
    from analysis_product_routes import UPLOAD_DIR
    from match_stats_models import MatchStatCoding
    from models import Event
    monkeypatch.setattr(complete, "run_complete_analysis", lambda *a, **kw: None)
    monkeypatch.setattr(sequences, "materialize_deep_sequence_pack", lambda *a, **kw: None)
    seen = {}

    def fake_insert(existing, parts, target, *, names, position, timeout=3600):
        seen["position"] = position
        target.write_bytes(b"".join(p.read_bytes() for p in parts) + existing.read_bytes())
        manifest = {"file": target.name, "method": "reencode", "duration": 300.0, "expected_duration": 300.0,
                    "parts": [{"index": 1, "name": names[0], "duration": 100.0, "offset": 0.0},
                              {"index": 2, "name": existing.name, "duration": 200.0, "offset": 100.0}],
                    "inserted_at": 0.0, "inserted_duration": 100.0}
        video_parts.manifest_path(target).write_text(json.dumps(manifest), encoding="utf-8")
        return manifest
    monkeypatch.setattr(video_parts, "insert_parts", fake_insert)
    import services.video_convert as video_convert  # partie = vraie petite vidéo (P2-1253), insérée telle quelle
    monkeypatch.setattr(video_convert, "needs_conversion", lambda part: False)
    import match_stats_routes  # P2-1254 : vraie petite vidéo jointe (0,6 s) = « Q2–Q4 » de 200 s du manifeste simulé
    monkeypatch.setattr(match_stats_routes, "_video_duration", lambda match, db=None: 200.0)
    client = _client()
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                                                  "input_device": "phone"}, follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    assert client.post(f"/matches/{match_id}/video/attach", files={"video_file": ("Q2-Q4.mp4", tiny_mp4(34), "video/mp4")},
                       follow_redirects=False).status_code == 303
    csv_text = "periode,chrono,equipe,joueur,type,issue,video_s\n2,07:00,A,4,tir,but,95\n2,06:00,B,7,tir,but,\n"
    client.post(f"/matches/{match_id}/codage/import", files={"files": ("q2.csv", csv_text.encode(), "text/csv")},
                data={"mode": "remplacer"}, follow_redirects=False)
    from match_stats_models import MatchTacticsLink
    with SessionLocal() as db:
        db.add(Event(match_id=match_id, second=40.0, event_type="goal"))
        from models import MediaArtifact  # P1-66 : extrait déjà découpé, instants décalés comme l'événement
        db.add(MediaArtifact(match_id=match_id, artifact_type="clip", title="But", second=40.0, start_second=37.0,
                             end_second=45.0, file_path="clip_but.mp4", source="analysis_exact_event"))
        db.add(MatchTacticsLink(match_id=match_id, owner_id=db.get(Match, match_id).owner_id, job_id=987654, offset_s=12.5))
        db.commit()
    page = client.get(f"/matches/{match_id}/analysis/result").text
    assert 'id="appendPosition"' in page and "au début de la vidéo" in page
    bad = client.post(f"/matches/{match_id}/video/append", data={"position": "3"},
                      files={"video_file": ("Q1.mp4", b"q1", "video/mp4")})
    assert bad.status_code == 400  # une seule partie existante : 1 ou « fin »
    r = client.post(f"/matches/{match_id}/video/append", data={"position": "1"},
                    files={"video_file": ("Q1.mp4", tiny_mp4(1), "video/mp4")}, follow_redirects=False)
    assert r.status_code == 303, r.text
    assert seen["position"] == 0
    with SessionLocal() as db:
        match = db.get(Match, match_id)
        assert (UPLOAD_DIR / match.video_path).read_bytes() == tiny_mp4(1) + tiny_mp4(34)
        coding = db.scalar(select(MatchStatCoding).where(MatchStatCoding.match_id == match_id))
        import csv as _csv
        import io as _io
        rows = {r["joueur"]: r for r in _csv.DictReader(_io.StringIO(coding.csv_text))}
        assert float(rows["4"]["video_s"]) == 195.0 and not str(rows["7"].get("video_s") or "").strip()
        assert db.scalar(select(Event).where(Event.match_id == match_id)).second == 140.0
        clip = db.scalar(select(MediaArtifact).where(MediaArtifact.match_id == match_id))
        assert (clip.second, clip.start_second, clip.end_second) == (140.0, 137.0, 145.0)
        assert db.scalar(select(MatchTacticsLink).where(MatchTacticsLink.match_id == match_id)).offset_s == 112.5
        job = db.scalars(select(AnalysisJob).where(AnalysisJob.match_id == match_id)).all()[-1]
        assert job.status == "complete"


def test_scoreboard_readings_of_a_previous_video_version_are_set_aside():
    """P1-65 : l'analyse automatique retient la vidéo lue ; après ajout/insertion de parties (autre fichier),
    ses lectures du tableau et ses périodes ne datent plus rien et un avertissement est affiché."""
    import json
    from models import AutonomousAnalysis
    from services.analysis_product import analysis_snapshot
    client = _client()
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": "https://www.youtube.com/watch?v=abc"},
                    follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    obs = [{"second": 30.0, "raw_text": "1 - 0", "ocr_confidence": 0.9}]
    with SessionLocal() as db:
        match = db.get(Match, match_id)
        match.video_source, match.video_path = "upload", f"u1_t1_m{match_id}_q12.mp4"
        db.commit()
        from models import VisionAnalysis  # P1-67 : vision enregistrée avant l'analyse automatique du même passage
        db.add(VisionAnalysis(match_id=match_id, duration_seconds=1000, sample_count=10, source_kind="upload"))
        db.commit()
        auto = AutonomousAnalysis(match_id=match_id, observations_json=json.dumps(obs),
                                  periods_json=json.dumps([{"period": 1, "start_second": 0, "end_second": 500}]))
        db.add(auto)
        db.commit()
        assert json.loads(auto.summary_json)["source_video"] == f"u1_t1_m{match_id}_q12.mp4"
        snap = analysis_snapshot(db, db.get(Match, match_id))
        assert snap["automatic"]["observations"] == obs and not snap["automatic"].get("stale_source")
        assert not snap["vision"].get("stale_source")
        match = db.get(Match, match_id)
        match.video_path = f"u1_t1_m{match_id}_parts_ab12cd34.mp4"  # Q3–Q4 ajoutées : nouvelle vidéo assemblée
        db.commit()
        snap = analysis_snapshot(db, db.get(Match, match_id))
    assert snap["automatic"]["observations"] == [] and snap["automatic"]["periods"] == []
    assert snap["automatic"]["previous_video"]["observations"] == obs
    assert "version antérieure" in snap["automatic"]["stale_source"]
    assert snap["vision"]["stale_source"] and "version antérieure" in snap["vision"]["limitations"][0]
    html = client.get(f"/matches/{match_id}/analysis/result").text
    assert 'id="staleScoreboard"' in html


def test_coding_page_does_not_offer_candidates_of_a_previous_video_version():
    """P1-68 : les candidats d'une analyse faite sur une version antérieure de la vidéo ne sont plus proposés à la revue
    (saut à l'image) sur la page de codage."""
    import json
    from match_stats_routes import _review_candidates
    from models import AutonomousAnalysis, AutonomousEventCandidate
    client = _client()
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": "https://www.youtube.com/watch?v=abc"},
                    follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    with SessionLocal() as db:
        match = db.get(Match, match_id)
        match.video_source, match.video_path = "upload", f"u1_t1_m{match_id}_q12.mp4"
        db.commit()
        auto = AutonomousAnalysis(match_id=match_id, observations_json=json.dumps([]))
        db.add(auto)
        db.flush()
        db.add(AutonomousEventCandidate(analysis_id=auto.id, match_id=match_id, second=42.0,
                                        event_type="goal_candidate", confidence_label="LOW", summary="but ?"))
        db.commit()
        before = _review_candidates(db, db.get(Match, match_id), "A", "B")
        db.get(Match, match_id).video_path = f"u1_t1_m{match_id}_parts_ab12cd34.mp4"
        db.commit()
        after = _review_candidates(db, db.get(Match, match_id), "A", "B")
    assert before["total"] >= 1
    assert after["total"] == 0


def test_youtube_parts_reordered_after_coding_move_events_and_tracking_offset():
    """P1-122/P1-123 : liste YouTube réordonnée → événements manuels et décalage Tracking 3D suivent leur vidéo."""
    from models import Event
    from match_stats_models import MatchTacticsLink
    client = _client()
    url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": url}, follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    with SessionLocal() as db:
        db.add(Event(match_id=match_id, second=40.0, event_type="goal"))
        db.add(MatchTacticsLink(match_id=match_id, owner_id=db.get(Match, match_id).owner_id, job_id=987655, offset_s=12.5))
        db.commit()
    # Vidéo ajoutée AVANT la vidéo codée, durée inconnue : refus, rien modifié.
    assert client.post(f"/matches/{match_id}/youtube/parts",
                       data={"links": "https://youtu.be/AAAAAAAAAAA\n" + url}).status_code == 409
    assert client.post(f"/matches/{match_id}/youtube/parts", data={"links": url + "\nhttps://youtu.be/AAAAAAAAAAA"},
                       follow_redirects=False).status_code == 303
    client.post(f"/api/matches/{match_id}/youtube/parts/1/duration", json={"duration_s": 600})
    client.post(f"/api/matches/{match_id}/youtube/parts/2/duration", json={"duration_s": 300})
    assert client.post(f"/matches/{match_id}/youtube/parts", data={"links": "https://youtu.be/AAAAAAAAAAA\n" + url},
                       follow_redirects=False).status_code == 303
    with SessionLocal() as db:
        assert db.scalar(select(Event).where(Event.match_id == match_id)).second == 340.0
        assert db.scalar(select(MatchTacticsLink).where(MatchTacticsLink.match_id == match_id)).offset_s == 312.5


def test_import_home_away_column_needs_and_uses_our_venue():
    """P2-90 : « Home / Away » traduit en A / B seulement quand l'utilisateur dit où jouait son équipe."""
    client = _client()
    csv_text = "periode,chrono,equipe,joueur,type,issue\n1,07:00,Home,4,tir,but\n1,06:00,Away,7,tir,but\n1,05:00,Away,7,tir,but\n"
    page = client.get("/matches/new")
    assert 'name="notre_equipe"' in page.text
    r = client.post("/stats/import/new", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                               "notre_equipe": "neutre"},
                    files={"files": ("match.csv", csv_text.encode(), "text/csv")}, follow_redirects=False)
    assert r.status_code == 400
    r = client.post("/stats/import/new", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv"},
                    files={"files": ("match.csv", csv_text.encode(), "text/csv")}, follow_redirects=False,
                    headers={"accept": "application/json"})
    assert r.status_code == 400 and "domicile" in r.text
    r = client.post("/stats/import/new", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                               "notre_equipe": "exterieur"},
                    files={"files": ("match.csv", csv_text.encode(), "text/csv")}, follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/")[2])
    assert "2 – 1" in client.get(r.headers["location"]).text
    html = client.get(f"/matches/{match_id}/analysis/result").text
    assert 'id="venueSelect"' in html and 'name="notre_equipe"' in html
    assert 'id="venue"' in client.get(f"/matches/{match_id}/codage").text


def test_video_upload_refusals_are_in_french():
    """P3-8 : format refusé / vidéo vide expliqués en français (formats acceptés listés), plus de message anglais."""
    client = _client()
    r = client.post("/matches", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv"},
                    files={"video_file": ("match.rmvb", b"x", "video/vnd.rn-realvideo")}, follow_redirects=False)
    assert r.status_code == 400
    assert "Format vidéo non accepté" in r.text and ".mp4" in r.text
    r = client.post("/matches", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv"},
                    files={"video_file": ("match.mp4", b"", "video/mp4")}, follow_redirects=False)
    assert r.status_code == 400 and "vide" in r.text
