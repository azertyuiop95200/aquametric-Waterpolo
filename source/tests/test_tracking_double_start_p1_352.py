"""P1-352 : double clic sur « Lancer le suivi vidéo ».

Avant (constaté sur un vrai serveur uvicorn, 3 envois simultanés) : 2 réponses en erreur 500 (IntegrityError,
ligne de suivi insérée deux fois) ; avec une ligne déjà présente, deux suivis tournaient en parallèle et écrivaient
le même fichier résultat.
"""
import os
import threading
import time
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

from main import app


def _clip(path):
    import subprocess
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=10",
                    "-t", "3", "-pix_fmt", "yuv420p", str(path)], check=True)
    return path.read_bytes()


def test_simultaneous_tracking_starts_queue_a_single_run(monkeypatch, tmp_path):
    import services.complete_analysis_runner as complete
    import services.deep_analysis_sequences as sequences
    import tracking_routes
    monkeypatch.setattr(complete, "run_complete_analysis", lambda *a, **kw: None)
    monkeypatch.setattr(sequences, "materialize_deep_sequence_pack", lambda *a, **kw: None)
    runs = []
    monkeypatch.setattr(tracking_routes, "_run_tracking", lambda mid: runs.append(mid))
    real_info = tracking_routes._video_info

    def slow_info(video):
        time.sleep(0.3)   # lecture ffprobe : la fenêtre où, sans verrou, les deux demandes passaient la vérification
        return real_info(video)
    monkeypatch.setattr(tracking_routes, "_video_info", slow_info)

    first = TestClient(app)
    email = f"suivi-double-{uuid.uuid4().hex[:10]}@example.com"
    assert first.post("/register", data={"name": "S", "email": email, "password": "password123"},
                      follow_redirects=False).status_code == 303
    r = first.post("/matches", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv", "video_url": ""},
                   files={"video_file": ("m.mp4", _clip(tmp_path / "m.mp4"), "video/mp4")}, follow_redirects=False)
    match_id = int(r.headers["location"].rstrip("/").rsplit("/", 1)[-1])
    clients = [first]
    for _ in range(2):   # TestClient distincts = requêtes réellement simultanées (même session)
        other = TestClient(app)
        other.cookies.update(first.cookies)
        clients.append(other)
    codes = []

    def start(client):
        codes.append(client.post(f"/matches/{match_id}/suivi/lancer", data={"attaque_A": "droite"},
                                 follow_redirects=False).status_code)
    threads = [threading.Thread(target=start, args=(c,)) for c in clients]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert codes == [303, 303, 303]       # aucune erreur 500
    assert runs == [match_id]             # un seul suivi mis en file


def test_background_tracking_never_runs_twice_at_once(monkeypatch):
    import tracking_routes
    inside, release, calls = threading.Event(), threading.Event(), []

    def slow(mid):
        calls.append(mid)
        inside.set()
        release.wait(5)
    monkeypatch.setattr(tracking_routes, "_run_tracking", slow)
    t = threading.Thread(target=tracking_routes.run_tracking, args=(987654,))
    t.start()
    inside.wait(5)
    tracking_routes.run_tracking(987654)   # 2ᵉ lancement pendant le 1ᵉʳ : ignoré
    release.set()
    t.join()
    assert calls == [987654]
    tracking_routes.run_tracking(987654)   # terminé : un nouveau suivi peut partir
    assert calls == [987654, 987654]
