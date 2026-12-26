"""P2-1463 : page « Coder le match » sur un fichier entier : période / chrono rarement lus (lectures de l'analyse espacées).

À la pause / après un saut sans lecture qui encadre l'instant, la page demande une relecture du tableau sur la vidéo
téléversée (`/api/matches/{id}/codage/tableau?s=`, 2 images autour de l'instant) ; lectures réelles seulement.
"""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

from main import app
from tests.tiny_video import tiny_mp4


def _client():
    client = TestClient(app)
    email = f"tab-{uuid.uuid4().hex[:10]}@example.com"
    client.post("/register", data={"name": "T", "email": email, "password": "password123"}, follow_redirects=False)
    return client


def _match(client, monkeypatch):
    import services.complete_analysis_runner as complete
    import services.deep_analysis_sequences as sequences
    monkeypatch.setattr(complete, "run_complete_analysis", lambda *a, **kw: None)
    monkeypatch.setattr(sequences, "materialize_deep_sequence_pack", lambda *a, **kw: None)
    r = client.post("/matches", data={"team_name": f"GRA {uuid.uuid4().hex[:5]}", "opponent": "LIL", "video_url": ""},
                    files={"video_file": ("m.mp4", tiny_mp4(63), "video/mp4")}, follow_redirects=False)
    return int(r.headers["location"].rstrip("/").rsplit("/", 1)[-1])


class _Reader:
    def __init__(self):
        self.asked, self.closed = [], False

    def __call__(self, s, context=None):
        self.asked.append(s)
        return [(s - 3, 1, int(480 - (s - 3))), (s + 3, 1, int(480 - (s + 3)))]

    def close(self):
        self.closed = True


def test_relecture_a_la_demande_rend_des_lectures_reelles(monkeypatch):
    import match_stats_routes as msr
    client = _client()
    mid = _match(client, monkeypatch)
    reader = _Reader()
    monkeypatch.setattr(msr, "_board_reader", lambda db, m: reader)
    j = client.get(f"/api/matches/{mid}/codage/tableau?s=471.5").json()
    assert j == {"lectures": [[468.5, 1, 11], [474.5, 1, 5]], "disponible": True}
    assert reader.asked == [471.5] and reader.closed
    assert client.get(f"/api/matches/{mid}/codage/tableau?s=-2").status_code == 400
    assert _client().get(f"/api/matches/{mid}/codage/tableau?s=10").status_code == 404  # autre compte


def test_sans_video_analysee_rien_n_est_relu(monkeypatch):
    client = _client()
    mid = _match(client, monkeypatch)
    assert client.get(f"/api/matches/{mid}/codage/tableau?s=10").json() == {"lectures": [], "disponible": False}


def test_page_de_codage_demande_la_relecture_a_la_pause(monkeypatch):
    client = _client()
    mid = _match(client, monkeypatch)
    html = client.get(f"/matches/{mid}/codage").text
    assert "/codage/tableau?s=" in html and "vid.addEventListener('pause',askBoard)" in html
    assert "BOARD.length=0;boardRemote=false;" in html  # fichier local : autre vidéo, jamais relue
