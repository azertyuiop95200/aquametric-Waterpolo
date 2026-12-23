"""P1-318 : match codé sur le lecteur YouTube, puis fichier vidéo importé (« Ajouter la vidéo du match »).
Les instants vidéo des actions codées avant l'import se rapportent au lien YouTube ; le fichier importé peut commencer
ailleurs. Avant : ces instants étaient présentés comme ceux du fichier importé (liens « Revoir », 3D des tirs du suivi
vidéo appariée à des images du fichier) sans aucun avertissement. Ils sont maintenant signalés « à vérifier » et retirés
du suivi vidéo, jamais recalés ni devinés ; rien n'est signalé si la vidéo importée a la même durée que les liens."""
import os
import shutil
import uuid

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from services.coding_timebase import event_keys, notice_text, strip_flagged
from tests.tiny_video import tiny_mp4

CSV = ("periode,chrono,equipe,joueur,type,issue,video_s\n"
       "1,7:30,A,4,tir,but,40\n1,6:55,B,5,tir,arret,80.5\n1,6:00,A,7,perte,,\n")


def test_keys_and_strip_only_touch_flagged_rows():
    keys = event_keys(CSV)
    assert len(keys) == 2  # la ligne sans instant n'est jamais signalée
    one = {k for k in keys if "|b|" in k}
    out = strip_flagged(CSV, one)
    lines = out.strip().splitlines()
    assert lines[1].endswith(",40") and lines[2].endswith(",") and "80.5" not in out
    assert strip_flagged(CSV, set()) == CSV
    assert "2 actions codées" in notice_text(2) and notice_text(0) == ""


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p1318-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _no_analysis(monkeypatch):
    import services.complete_analysis_runner as complete
    import services.deep_analysis_sequences as sequences
    monkeypatch.setattr(complete, "run_complete_analysis", lambda *a, **kw: None)
    monkeypatch.setattr(sequences, "materialize_deep_sequence_pack", lambda *a, **kw: None)


def _youtube_match(client, extra=""):
    r = client.post("/analysis/url/create", data={
        "team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv", "video_url": "https://youtu.be/AAAAAAAAAAA",
        "extra_video_urls": extra, "input_device": "phone"}, follow_redirects=False)
    return int(r.headers["location"].split("/matches/")[1].split("/")[0])


def _import(client, match_id, text):
    return client.post(f"/matches/{match_id}/codage/import", files={"files": ("ev.csv", text.encode(), "text/csv")},
                       data={"mode": "remplacer"}, headers={"accept": "application/json"}).json()


def test_instants_coded_on_youtube_are_flagged_after_attaching_a_file(monkeypatch):
    _no_analysis(monkeypatch)
    client = _client()
    match_id = _youtube_match(client)
    assert _import(client, match_id, CSV)["evenements"] == 3
    # Avant l'import du fichier : instants du lien YouTube, rien à signaler.
    assert 'id="youtubeTimebaseNotice"' not in client.get(f"/matches/{match_id}/analysis/result").text
    r = client.post(f"/matches/{match_id}/video/attach", files={"video_file": ("m.mp4", tiny_mp4(36), "video/mp4")},
                    follow_redirects=False)
    assert r.status_code == 303
    result = client.get(f"/matches/{match_id}/analysis/result").text
    assert 'id="youtubeTimebaseNotice"' in result and "2 actions codées sur le lien YouTube" in result
    coding = client.get(f"/matches/{match_id}/codage").text
    assert 'id="youtubeTimebaseNotice"' in coding and "Remplacer le codage" in coding
    stats = client.get(f"/matches/{match_id}/statistiques").text
    assert "2 actions codées sur le lien YouTube" in stats and "non utilisés pour la 3D des tirs" in stats
    # Le suivi vidéo reçoit le codage SANS ces instants.
    import tracking_routes
    seen = []
    real = tracking_routes.load_tracking
    monkeypatch.setattr(tracking_routes, "load_tracking", lambda db, match, text, **kw: seen.append(text) or None)
    client.get(f"/matches/{match_id}/statistiques")
    monkeypatch.setattr(tracking_routes, "load_tracking", real)
    assert seen and "80.5" not in seen[-1] and ",40\n" not in seen[-1]
    # Codage refait sur la vidéo importée (nouveaux instants) : plus rien à signaler.
    _import(client, match_id, CSV.replace(",40\n", ",52\n").replace(",80.5\n", ",93\n"))
    assert 'id="youtubeTimebaseNotice"' not in client.get(f"/matches/{match_id}/analysis/result").text
    assert 'id="youtubeTimebaseNotice"' not in client.get(f"/matches/{match_id}/codage").text


def test_no_notice_without_prior_coding_or_for_a_plain_upload(monkeypatch):
    _no_analysis(monkeypatch)
    client = _client()
    match_id = _youtube_match(client)
    client.post(f"/matches/{match_id}/video/attach", files={"video_file": ("m.mp4", tiny_mp4(36), "video/mp4")})
    _import(client, match_id, CSV)  # codé APRÈS l'import : instants du fichier importé
    assert 'id="youtubeTimebaseNotice"' not in client.get(f"/matches/{match_id}/analysis/result").text


def test_same_duration_as_the_youtube_parts_is_not_flagged(monkeypatch, tmp_path):
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg requis")
    import subprocess
    _no_analysis(monkeypatch)
    clip = tmp_path / "m.mp4"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    "testsrc=size=160x90:rate=10:duration=4", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(clip)],
                   check=True)

    def run(durations):
        client = _client()
        match_id = _youtube_match(client, "https://youtu.be/BBBBBBBBBBB")
        for i, d in enumerate(durations, 1):
            client.post(f"/api/matches/{match_id}/youtube/parts/{i}/duration", json={"duration_s": d})
        _import(client, match_id, CSV.replace(",40\n", ",1\n").replace(",80.5\n", ",3\n"))
        client.post(f"/matches/{match_id}/video/attach", files={"video_file": ("m.mp4", clip.read_bytes(), "video/mp4")})
        return client.get(f"/matches/{match_id}/analysis/result").text
    assert 'id="youtubeTimebaseNotice"' not in run([2.0, 2.0])  # 4 s = durée du fichier importé
    assert 'id="youtubeTimebaseNotice"' in run([2.0, 30.0])  # durées différentes : à vérifier
