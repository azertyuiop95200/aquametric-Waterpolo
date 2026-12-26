"""P2-1466 : rapport SANS codage (événements vérifiés de l'appli) sur un fichier entier : période / chrono « approximés »
pour les événements loin des lectures de l'analyse (une toutes les 12–55 s).

Les relectures à la demande du tableau sont désormais GARDÉES par vidéo (`UPLOAD_DIR/.board_reads/match_<id>.json`, clé
nom + taille du fichier) ; une action saisie (validée) loin de toute lecture déclenche la relecture de 2 images à son
instant. Le rapport lit ensuite période et chrono au tableau, sans jamais relire la vidéo à l'affichage.
"""
import os
import uuid
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

from main import app
from services.scoreboard_on_demand import BoardReader, ReadStore
from tests.tiny_video import tiny_mp4

ROI = [{"x": 0, "y": 0, "w": 1, "h": .1}]
# Lectures de l'analyse, une toutes les 40 s : Q1 qui tourne depuis 8:00 à 0 s.
SPARSE = [{"second": float(t), "period": 1, "clock_seconds": 480 - t, "ocr_confidence": .9} for t in range(0, 400, 40)]


class _Obs:
    def __init__(self, at):
        self.at = at

    def to_dict(self):
        return {"period": 1, "clock_seconds": int(480 - self.at), "ocr_confidence": .9}


def _fake_ocr(monkeypatch, frames):
    import services.scoreboard_ocr as ocr
    monkeypatch.setattr(ocr, "read_frame_observation", lambda cap, at, rois: frames.append(at) or _Obs(at))


def test_relectures_gardees_par_video_et_invalidees_si_la_video_change(tmp_path):
    video = tmp_path / "m.mp4"
    video.write_bytes(b"x" * 100)
    store = ReadStore(tmp_path, 7, video)
    assert store.load() == []
    store.add([(17.0, 1, 463), (23.0, 1, 457)])
    store.add([(23.0, 1, 457), (97.0, 1, 383)])
    assert ReadStore(tmp_path, 7, video).load() == [(17.0, 1, 463), (23.0, 1, 457), (97.0, 1, 383)]
    assert ReadStore(tmp_path, 8, video).load() == []          # autre match
    video.write_bytes(b"x" * 101)                               # vidéo remplacée (parties ajoutées…)
    assert ReadStore(tmp_path, 7, video).load() == []
    (tmp_path / ".board_reads" / "match_9.json").write_text("{pas du json", encoding="utf-8")
    assert ReadStore(tmp_path, 9, video).load() == []


def test_instant_deja_relu_repris_sans_nouvelle_relecture(tmp_path, monkeypatch):
    frames = []
    _fake_ocr(monkeypatch, frames)
    video = tmp_path / "m.mp4"
    video.write_bytes(b"x")
    ctx = [(0.0, 1, 480), (40.0, 1, 440), (200.0, 1, 280)]

    def reader():
        r = BoardReader(video, ROI, 600, store=ReadStore(tmp_path, 1, video))
        r._open = lambda: object()
        return r

    first = reader()
    assert first(100.0, ctx) == [(97.0, 1, 383), (103.0, 1, 377)] and frames == [97.0, 103.0]
    second = reader()  # autre import / autre requête : la relecture gardée suffit
    assert second(100.0, ctx) == [(97.0, 1, 383), (103.0, 1, 377)] and frames == [97.0, 103.0] and second.used == 0
    assert second(101.5, ctx) == [(97.0, 1, 383), (103.0, 1, 377)] and second.used == 0  # encadré par la même relecture
    assert second(150.0, ctx) == [(147.0, 1, 333), (153.0, 1, 327)] and second.used == 1  # loin : relu


def _client():
    client = TestClient(app)
    email = f"rel-{uuid.uuid4().hex[:10]}@example.com"
    client.post("/register", data={"name": "T", "email": email, "password": "password123"}, follow_redirects=False)
    return client


def test_action_saisie_loin_des_lectures_datee_au_tableau_dans_le_rapport(tmp_path, monkeypatch):
    import match_stats_routes as msr
    import services.complete_analysis_runner as complete
    import services.deep_analysis_sequences as sequences
    import services.scoreboard_ocr as ocr
    import services.scoreboard_on_demand as mod
    from analysis_product_routes import UPLOAD_DIR
    from db import SessionLocal
    from models import Match

    monkeypatch.setattr(complete, "run_complete_analysis", lambda *a, **kw: None)
    monkeypatch.setattr(sequences, "materialize_deep_sequence_pack", lambda *a, **kw: None)
    client = _client()
    r = client.post("/matches", data={"team_name": f"GRA {uuid.uuid4().hex[:5]}", "opponent": "LIL", "video_url": ""},
                    files={"video_file": ("m.mp4", tiny_mp4(63), "video/mp4")}, follow_redirects=False)
    mid = int(r.headers["location"].rstrip("/").rsplit("/", 1)[-1])

    frames = []
    _fake_ocr(monkeypatch, frames)
    monkeypatch.setattr(ocr, "ocr_available", lambda: True)
    monkeypatch.setattr(msr, "_scoreboard_readings", lambda db, m: SPARSE)
    monkeypatch.setattr(mod, "_reader_inputs", lambda db, m, up: (Path(UPLOAD_DIR) / Path(m.video_path).name, ROI, 600.0))
    monkeypatch.setattr(BoardReader, "_open", lambda self: object())

    with SessionLocal() as db:
        _, _, banner, _ = msr._stats_source(db, db.get(Match, mid))
    assert banner is None or "lus au tableau" not in banner  # aucune action encore

    for second in (40, 100):  # 40 s : lecture de l'analyse à cet instant ; 100 s : aucune à moins de 8 s
        assert client.post(f"/matches/{mid}/events", data={"event_type": "goal", "second": second, "perspective": "for"},
                           follow_redirects=False).status_code == 303
    assert frames == [97.0, 103.0]  # une seule relecture, pour l'action loin des lectures

    frames.clear()
    with SessionLocal() as db:
        text, _, banner, _ = msr._stats_source(db, db.get(Match, mid))
    assert frames == []  # rapport : jamais de relecture à l'affichage
    assert "période et chrono lus au tableau à l'instant de chaque événement" in banner
    assert "6:20" in text and "7:20" in text  # 100 s → 8:00 − 1:40 ; 40 s → 7:20
