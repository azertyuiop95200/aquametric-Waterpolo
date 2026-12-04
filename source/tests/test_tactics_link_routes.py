"""P2-25 : une analyse Tracking 3D terminée rattachée à un match — rapport statistique, export, propriété."""
import io
import json
import os
import uuid
import zipfile

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from db import SessionLocal
from main import app
from models import Match


def _client():
    client = TestClient(app)
    email = f"tact-{uuid.uuid4().hex[:10]}@example.com"
    assert client.post("/register", data={"name": "Tact", "email": email, "password": "password123"},
                       follow_redirects=False).status_code == 303
    return client


def _match(client):
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
                    follow_redirects=False)
    return int(r.headers["location"].split("/matches/")[1].split("/")[0])


def _job(owner_id, tmp_path, monkeypatch, status="done", with_json=True):
    import tracking3d_routes as t3d
    monkeypatch.setattr(t3d, "UPLOAD_ROOT", tmp_path / "t3d")
    with SessionLocal() as db:
        job = t3d.Tracking3DJob(owner_id=owner_id, token=uuid.uuid4().hex[:20], title="Q1 Granville", status=status)
        db.add(job)
        db.commit()
        folder = t3d._dir(job) / "resultats"
        folder.mkdir(parents=True, exist_ok=True)
        if with_json:
            (folder / "tactique.json").write_text(json.dumps({
                "couverture_pct": 80.0, "observations": ["Adv défend en zone sur la plupart des attaques."],
                "equipes": {"Adv": {"systemes_defensifs": [{"systeme": "zone", "part_pct": 70.0}],
                                    "situations_attaque_pct": {"attaque placée": 65.0}}}}), encoding="utf-8")
            (folder / "rapport_tactique.html").write_text("<html>tactique</html>", encoding="utf-8")
        return job.id


def test_link_tactics_to_match_report_and_export(tmp_path, monkeypatch):
    client = _client()
    match_id = _match(client)
    with SessionLocal() as db:
        owner = db.get(Match, match_id).owner_id
    job_id = _job(owner, tmp_path, monkeypatch)
    unfinished = _job(owner, tmp_path, monkeypatch, status="running")
    page = client.get(f"/matches/{match_id}/suivi").text
    assert 'id="tactique"' in page and f'<option value="{job_id}"' in page and f'value="{unfinished}"' not in page
    assert client.post(f"/matches/{match_id}/tactique/lier", data={"job_id": str(unfinished)}).status_code == 404
    r = client.post(f"/matches/{match_id}/tactique/lier", data={"job_id": str(job_id)}, follow_redirects=False)
    assert r.status_code == 303
    report = client.get(f"/matches/{match_id}/statistiques").text
    assert 'id="tactique"' in report and "Adv défend en zone" in report and "à vérifier" in report
    assert f"/tracking-3d/jobs/{job_id}/files/rapport_tactique.html" in report and 'href="#tactique"' in report
    archive = client.get(f"/matches/{match_id}/analysis/export.zip")
    with zipfile.ZipFile(io.BytesIO(archive.content)) as z:
        names = z.namelist()
        assert any(n.endswith("/09_tactique/tactique.json") for n in names)
        assert any(n.endswith("/09_tactique/rapport_tactique.html") for n in names)
    # un autre compte ne peut ni rattacher cette tâche ni voir le match
    other = _client()
    other_match = _match(other)
    assert other.post(f"/matches/{other_match}/tactique/lier", data={"job_id": str(job_id)}).status_code == 404
    assert other.post(f"/matches/{match_id}/tactique/lier", data={"job_id": ""}).status_code == 404
    # détacher
    client.post(f"/matches/{match_id}/tactique/lier", data={"job_id": ""})
    assert 'id="tactique"' not in client.get(f"/matches/{match_id}/statistiques").text


def test_link_youtube_gemini_job_shows_detected_actions_as_candidates(tmp_path, monkeypatch):
    import tracking3d_routes as t3d
    client = _client()
    match_id = _match(client)
    with SessionLocal() as db:
        owner = db.get(Match, match_id).owner_id
    monkeypatch.setattr(t3d, "UPLOAD_ROOT", tmp_path / "t3d")
    actions = [{"second": 75.0, "event_type": "goal", "side": "left", "cap_number": "7", "segment_index": 0,
                "confidence": 0.9},
               {"second": 130.0, "event_type": "interception", "side": "right", "cap_number": "", "segment_index": 0,
                "confidence": 0.7}]
    with SessionLocal() as db:
        job = t3d.Tracking3DJob(owner_id=owner, token=uuid.uuid4().hex[:20], title="Lien YouTube", mode="youtube",
                                status="done")
        db.add(job)
        db.commit()
        db.add(t3d.Tracking3DGeminiRun(job_id=job.id, status="complete", segments_json=json.dumps(
            [{"status": "complete", "start": 0, "result": {"actions": actions}}])))
        db.commit()
        job_id = job.id
    assert f'<option value="{job_id}"' in client.get(f"/matches/{match_id}/suivi").text
    assert client.post(f"/matches/{match_id}/tactique/lier", data={"job_id": str(job_id)},
                       follow_redirects=False).status_code == 303
    report = client.get(f"/matches/{match_id}/statistiques").text
    assert 'id="actionsAuto"' in report and "candidats à vérifier" in report and 'id="tactique"' not in report
    assert "1:15" in report
    archive = client.get(f"/matches/{match_id}/analysis/export.zip")
    with zipfile.ZipFile(io.BytesIO(archive.content)) as z:
        names = z.namelist()
        assert any(n.endswith("/09_tactique/actions_detectees.csv") for n in names)
        assert not any(n.endswith("/09_tactique/tactique.json") for n in names)


def test_linked_actions_placed_on_match_timeline_only_when_aligned(tmp_path, monkeypatch):
    import tracking3d_routes as t3d
    client = _client()
    match_id = _match(client)
    with SessionLocal() as db:
        owner = db.get(Match, match_id).owner_id
    monkeypatch.setattr(t3d, "UPLOAD_ROOT", tmp_path / "t3d")
    actions = [{"second": 75.0, "event_type": "goal", "side": "for", "cap_number": "7", "segment_index": 0,
                "confidence": 0.9}]

    def make_job(url):
        with SessionLocal() as db:
            job = t3d.Tracking3DJob(owner_id=owner, token=uuid.uuid4().hex[:20], title="Lien", mode="youtube",
                                    status="done", youtube_url=url)
            db.add(job)
            db.commit()
            db.add(t3d.Tracking3DGeminiRun(job_id=job.id, status="complete", segments_json=json.dumps(
                [{"status": "complete", "start": 0, "result": {"actions": actions}}])))
            db.commit()
            return job.id

    same = make_job("https://youtu.be/dQw4w9WgXcQ")
    other = make_job("https://www.youtube.com/watch?v=aaaaaaaaaaa")
    # même vidéo YouTube que le match : placée à 01:15 dans la chronologie unifiée, comme candidat
    client.post(f"/matches/{match_id}/tactique/lier", data={"job_id": str(same)})
    page = client.get(f"/matches/{match_id}/analysis/result").text
    assert 'id="unifiedTimeline"' in page and "01:15" in page and "candidat à vérifier" in page
    assert "(nom Tracking 3D)" in page  # correspondance des équipes non précisée : nom de l'analyse, signalé
    # P2-30 : proposé dans la page de codage pour être revu à l'image, jamais ajouté au codage
    coding = client.get(f"/matches/{match_id}/codage").text
    assert 'id="reviewCandidates"' in coding and 'data-t="75.0"' in coding and "rien n'est ajouté" in coding.lower()
    assert client.get(f"/api/matches/{match_id}/codage").json()["events"] == []
    # autre vidéo, sans décalage : listée sans instant du match, jamais devinée
    client.post(f"/matches/{match_id}/tactique/lier", data={"job_id": str(other)})
    page = client.get(f"/matches/{match_id}/analysis/result").text
    assert "non aligné" in page and "01:15" not in page
    # décalage invalide refusé, rattachement inchangé
    assert client.post(f"/matches/{match_id}/tactique/lier",
                       data={"job_id": str(same), "offset_s": "abc"}).status_code == 400
    # décalage saisi : 75 s + 30 s = 01:45, valeur réaffichée dans /suivi
    client.post(f"/matches/{match_id}/tactique/lier", data={"job_id": str(other), "offset_s": "30"})
    page = client.get(f"/matches/{match_id}/analysis/result").text
    assert "01:45" in page and "non aligné" not in page
    assert 'name="offset_s"' in client.get(f"/matches/{match_id}/suivi").text
    # correspondance des équipes : invalide refusée ; précisée = noms du match, plus de « nom Tracking 3D »
    assert client.post(f"/matches/{match_id}/tactique/lier",
                       data={"job_id": str(other), "offset_s": "30", "team_a_is": "Z"}).status_code == 400
    client.post(f"/matches/{match_id}/tactique/lier", data={"job_id": str(other), "offset_s": "30", "team_a_is": "B"})
    assert "(nom Tracking 3D)" not in client.get(f"/matches/{match_id}/analysis/result").text
    assert "(nom Tracking 3D)" not in client.get(f"/matches/{match_id}/statistiques").text
    assert '<option value="B" selected>' in client.get(f"/matches/{match_id}/suivi").text


def test_tracking3d_launched_from_match_is_linked(tmp_path, monkeypatch):
    """P2-29 : analyse Tracking 3D / Gemini lancée depuis un match → rattachée d'office, équipes reprises."""
    import tracking3d_routes as t3d
    monkeypatch.setattr(t3d, "UPLOAD_ROOT", tmp_path / "t3d")
    monkeypatch.setattr(t3d, "_submit_gemini", lambda job_id: None)  # aucun appel réel au moteur
    monkeypatch.setenv("AQUAMETRIC_VIDEO_ACTIONS", "1")
    monkeypatch.setenv("GEMINI_API_KEY", "fixture-not-a-real-key")
    client = _client()
    match_id = _match(client)
    with SessionLocal() as db:
        match = db.get(Match, match_id)
        team_name = match.team.name
    # page de lancement : lien YouTube du match et noms des équipes repris, lien depuis /suivi et la page résultat
    page = client.get(f"/tracking-3d?match_id={match_id}").text
    assert 'id="t3dForMatch"' in page and f'name="match_id" value="{match_id}"' in page
    assert 'value="https://www.youtube.com/watch?v=dQw4w9WgXcQ"' in page and f'value="{team_name}"' in page
    assert f'/tracking-3d?match_id={match_id}' in client.get(f"/matches/{match_id}/suivi").text
    assert f'/tracking-3d?match_id={match_id}' in client.get(f"/matches/{match_id}/analysis/result").text
    # le match d'un autre compte : refusé, rien créé
    other = _client()
    with SessionLocal() as db:
        before = db.query(t3d.Tracking3DJob).count()
    assert other.get(f"/tracking-3d?match_id={match_id}").status_code == 404
    r = other.post("/tracking-3d/new", data={"mode": "youtube", "youtube_url": "https://youtu.be/dQw4w9WgXcQ",
                                             "yt_start": "0", "yt_end": "2:00", "match_id": str(match_id)})
    assert r.status_code == 404
    assert client.post("/tracking-3d/new", data={"mode": "youtube", "match_id": "abc"}).status_code == 400
    with SessionLocal() as db:
        assert db.query(t3d.Tracking3DJob).count() == before
    # lancement depuis le match : tâche créée et rattachée, équipe A reconnue, décalage non deviné
    r = client.post("/tracking-3d/new", data={"mode": "youtube", "title": "Match", "team_a_name": team_name,
                                              "team_b_name": "Adv", "youtube_url": "https://youtu.be/dQw4w9WgXcQ",
                                              "yt_start": "0", "yt_end": "2:00", "match_id": str(match_id)},
                    follow_redirects=False)
    assert r.status_code == 303
    job_id = int(r.headers["location"].rstrip("/").split("/")[-1])
    from match_stats_models import MatchTacticsLink
    with SessionLocal() as db:
        link = db.query(MatchTacticsLink).filter_by(match_id=match_id).one()
        assert (link.job_id, link.team_a_is, link.offset_s) == (job_id, "A", None)
    # encore sans résultat : signalée en cours dans /suivi, gardée si l'on réenregistre le formulaire
    suivi = client.get(f"/matches/{match_id}/suivi").text
    assert 'id="tactiqueEnCours"' in suivi and f'<option value="{job_id}" selected>' in suivi
    assert client.post(f"/matches/{match_id}/tactique/lier", data={"job_id": str(job_id), "team_a_is": "A"},
                       follow_redirects=False).status_code == 303
    assert 'id="t3dLinkedMatch"' in client.get(f"/tracking-3d/jobs/{job_id}").text
    # rien d'inventé dans le rapport tant que l'analyse n'a rien produit
    assert 'id="actionsAuto"' not in client.get(f"/matches/{match_id}/statistiques").text


def test_existing_tracking3d_job_linked_from_its_page(tmp_path, monkeypatch):
    """P2-31 : rattacher une tâche existante depuis sa page ; matchs d'un autre compte refusés."""
    client = _client()
    match_id = _match(client)
    with SessionLocal() as db:
        owner = db.get(Match, match_id).owner_id
    job_id = _job(owner, tmp_path, monkeypatch)
    page = client.get(f"/tracking-3d/jobs/{job_id}").text
    assert 'id="t3dLinkMatch"' in page and f'<option value="{match_id}">' in page
    assert client.post(f"/tracking-3d/jobs/{job_id}/match", data={"match_id": ""}).status_code == 400
    other = _client()
    other_match = _match(other)
    assert client.post(f"/tracking-3d/jobs/{job_id}/match", data={"match_id": str(other_match)}).status_code == 404
    assert other.post(f"/tracking-3d/jobs/{job_id}/match", data={"match_id": str(other_match)}).status_code == 404
    r = client.post(f"/tracking-3d/jobs/{job_id}/match", data={"match_id": str(match_id)}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].endswith(f"/matches/{match_id}/suivi#tactique")
    assert "Adv défend en zone" in client.get(f"/matches/{match_id}/statistiques").text
    page = client.get(f"/tracking-3d/jobs/{job_id}").text
    assert 'id="t3dLinkedMatch"' in page and 'id="t3dLinkMatch"' not in page
