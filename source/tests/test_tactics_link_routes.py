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


def test_local_multi_file_match_linked_as_whole_match(tmp_path, monkeypatch):
    """P2-32 : logiciel local, plusieurs fichiers lancés depuis un match du site → le match ENTIER (chaîne des
    fichiers, temps cumulé) est rattaché ; rien n'apparaît avant que la chaîne existe ; en ligne, toujours 400."""
    import tracking3d_routes as t3d
    import local_start_routes as local
    monkeypatch.setattr(t3d, "UPLOAD_ROOT", tmp_path / "t3d")

    async def fake_store(video, d):
        return {"video_name": video.filename, "duration_s": 480.0}
    monkeypatch.setattr(t3d, "_store_video", fake_store)

    def fake_launch(db, user, jobs, a, b, request, title=""):
        local._schema(db)
        m = local.LocalMatch(owner_id=user.id, team_a_name=a, team_b_name=b, title=f"{title} · {a} – {b}",
                             job_ids_json=json.dumps([j.id for j in jobs]))
        db.add(m)
        db.commit()
        return m
    monkeypatch.setattr(local, "launch_match", fake_launch)
    client = _client()
    match_id = _match(client)
    files = [("video", ("Q1.mp4", b"x", "video/mp4")), ("video", ("Q2.mp4", b"y", "video/mp4"))]
    data = {"mode": "tracking", "title": "Granville", "team_a_name": "Blancs", "team_b_name": "Bleus",
            "match_id": str(match_id)}
    # en ligne : un seul fichier pour une analyse rattachée
    monkeypatch.setenv("AQUAMETRIC_LOCAL", "0")
    assert client.post("/tracking-3d/new", data=data, files=files).status_code == 400
    monkeypatch.setenv("AQUAMETRIC_LOCAL", "1")
    r = client.post("/tracking-3d/new", data=data, files=files, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/analyser/match/")
    local_id = int(r.headers["location"].rsplit("/", 1)[1])
    from match_stats_models import MatchTacticsLink
    with SessionLocal() as db:
        link = db.query(MatchTacticsLink).filter_by(match_id=match_id).one()
        assert link.local_match_id == local_id and link.offset_s is None
        lm = db.get(local.LocalMatch, local_id)
        assert link.job_id == json.loads(lm.job_ids_json)[0]
        chain = local.chain_dir(lm)
    assert 'id="tactiqueMatchLocal"' in client.get(f"/matches/{match_id}/suivi").text
    # chaîne pas encore construite : rien d'inventé
    assert 'id="tactique"' not in client.get(f"/matches/{match_id}/statistiques").text
    chain.mkdir(parents=True, exist_ok=True)
    (chain / "tactique.json").write_text(json.dumps({"couverture_pct": 75.0, "observations": [
        "Bleus défendent en zone sur tout le match."]}), encoding="utf-8")
    (chain / "rapport_tactique.html").write_text("<html>match entier</html>", encoding="utf-8")
    (chain / "evenements.csv").write_text("type;t_debut_s;de;vers;equipe\ntir;485.0;P7;;A\n", encoding="utf-8")
    report = client.get(f"/matches/{match_id}/statistiques").text
    assert "Bleus défendent en zone sur tout le match." in report and "à vérifier" in report
    assert f"/analyser/match/{local_id}/fichier/rapport_tactique.html" in report
    assert 'id="actionsAuto"' in report and "8:05" in report  # tir du 2e fichier au temps cumulé
    archive = client.get(f"/matches/{match_id}/analysis/export.zip")
    with zipfile.ZipFile(io.BytesIO(archive.content)) as z:
        assert any(n.endswith("/09_tactique/rapport_tactique.html") for n in z.namelist())
    # un autre compte ne voit rien de ce match local
    other = _client()
    other_match = _match(other)
    with SessionLocal() as db:
        db.add(MatchTacticsLink(match_id=other_match, owner_id=db.get(Match, other_match).owner_id,
                                job_id=link.job_id, local_match_id=local_id))
        db.commit()
    assert "Bleus défendent en zone" not in other.get(f"/matches/{other_match}/statistiques").text


def test_tracking3d_halftime_prefilled_from_linked_match_coding(tmp_path, monkeypatch):
    """P2-185 : la page Réglages du Tracking 3D reprend la mi-temps du codage du match rattaché, seulement avec un
    décalage saisi (instant tâche = mi-temps match − décalage), signalée « à vérifier »."""
    import tracking3d_routes as t3d
    from match_stats_models import MatchStatCoding
    client = _client()
    match_id = _match(client)
    with SessionLocal() as db:
        owner = db.get(Match, match_id).owner_id
        from sqlalchemy import select
        coding = db.scalar(select(MatchStatCoding).where(MatchStatCoding.match_id == match_id))
        if coding is None:
            coding = MatchStatCoding(match_id=match_id, owner_id=owner)
            db.add(coding)
        coding.csv_text = ("periode,chrono,equipe,joueur,type,issue,video_s\n"
                           "1,7:00,A,4,tir,but,100\n2,1:00,A,4,tir,but,900\n3,7:00,B,4,tir,but,1300\n")
        db.commit()
    job_id = _job(owner, tmp_path, monkeypatch, status="uploaded", with_json=False)
    with SessionLocal() as db:
        job = db.get(t3d.Tracking3DJob, job_id)
        job.duration_s = 3000.0
        db.commit()
    assert client.post(f"/tracking-3d/jobs/{job_id}/match", data={"match_id": str(match_id)},
                       follow_redirects=False).status_code == 303
    page = client.get(f"/tracking-3d/jobs/{job_id}/calibrate").text
    assert 'id="t3d-ht"' in page and 'id="t3d-ht-note"' not in page          # décalage non saisi : rien de deviné
    assert client.post(f"/matches/{match_id}/tactique/lier", data={"job_id": str(job_id), "offset_s": "100"},
                       follow_redirects=False).status_code == 303
    page = client.get(f"/tracking-3d/jobs/{job_id}/calibrate").text
    assert 'value="1000"' in page and 'id="t3d-ht-note"' in page and "à vérifier" in page
