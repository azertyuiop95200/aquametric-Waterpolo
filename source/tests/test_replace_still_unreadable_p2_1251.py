"""P2-1251 : remplacer une vidéo importée illisible par un fichier LUI AUSSI illisible.

Avant : accepté, l'ancien fichier effacé, l'analyse relancée échouait de nouveau et la page redisait « illisible :
remplace-le » sans dire que c'était le nouveau fichier. Désormais : refus immédiat (400) nommant le fichier, rien
n'est remplacé, aucune analyse relancée."""
import os
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from sqlalchemy import select

from db import SessionLocal
from models import AnalysisJob, Match
from tests.test_replace_unreadable_video_p1_359 import _client, _readable_mp4, _unreadable_match


def _jobs(match_id):
    with SessionLocal() as db:
        return db.scalars(select(AnalysisJob).where(AnalysisJob.match_id == match_id,
                                                   AnalysisJob.stage == "video_workflow")).all()


def test_unreadable_replacement_is_refused_and_nothing_changes(monkeypatch, tmp_path):
    from analysis_product_routes import UPLOAD_DIR
    calls = []
    client = _client()
    match_id = _unreadable_match(client, monkeypatch, calls)
    with SessionLocal() as db:
        before = db.get(Match, match_id).video_path
    stored_before = set(os.listdir(UPLOAD_DIR))
    r = client.post(f"/matches/{match_id}/video/replace",
                    files={"video_file": ("encore_casse.mp4", os.urandom(4096), "video/mp4")}, follow_redirects=False)
    assert r.status_code == 400, r.text
    assert "lui aussi illisible" in r.text and "encore_casse.mp4" in r.text and "Rien n’a été remplacé" in r.text
    assert calls == ["analysis"]  # aucune nouvelle analyse
    assert len(_jobs(match_id)) == 1
    with SessionLocal() as db:
        match = db.get(Match, match_id)
        assert match.video_path == before and match.status == "analysis_failed"
    assert (UPLOAD_DIR / Path(before).name).is_file()
    assert set(os.listdir(UPLOAD_DIR)) - stored_before == set()  # copie refusée effacée


def test_parts_replacement_names_the_unreadable_part(monkeypatch, tmp_path):
    calls = []
    client = _client()
    match_id = _unreadable_match(client, monkeypatch, calls)
    r = client.post(f"/matches/{match_id}/video/replace",
                    files=[("video_file", ("Q1.mp4", _readable_mp4(tmp_path), "video/mp4")),
                           ("video_file", ("Q2.mp4", os.urandom(4096), "video/mp4"))], follow_redirects=False)
    assert r.status_code == 400, r.text
    assert "« Q2.mp4 »" in r.text and "Q1.mp4" not in r.text
    assert calls == ["analysis"] and len(_jobs(match_id)) == 1
