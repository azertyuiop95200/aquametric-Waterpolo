"""P2-579 : l'export .zip porte le nom de l'équipe du côté du bandeau prouvé (side_team) sur les buts candidats,
comme le rapport (P2-578) ; rien quand aucun côté n'est prouvé."""
import csv
import io
import os
import uuid
import zipfile

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

import services.analysis_product as product
from main import app
from tests.tiny_video import tiny_mp4


def _match(client):
    client.post("/register", data={"name": "Z", "email": f"z-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/matches", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv", "video_url": ""},
                    files={"video_file": ("match.mp4", tiny_mp4(41), "video/mp4")}, follow_redirects=False)
    return int(r.headers["location"].rstrip("/").rsplit("/", 1)[-1])


def _files(client, match_id):
    r = client.get(f"/matches/{match_id}/analysis/export.zip")
    assert r.status_code == 200
    archive = zipfile.ZipFile(io.BytesIO(r.content))
    return {n.split("/", 1)[1]: archive.read(n).decode("utf-8-sig") for n in archive.namelist() if n.endswith((".csv", ".txt"))}


def _patch(monkeypatch, candidates):
    import services.complete_analysis_runner as complete
    import services.deep_analysis_sequences as sequences
    monkeypatch.setattr(complete, "run_complete_analysis", lambda *a, **kw: None)
    monkeypatch.setattr(sequences, "materialize_deep_sequence_pack", lambda *a, **kw: None)
    real = product.analysis_snapshot

    def fake(db, match):
        snap = real(db, match)
        snap["automatic"] = dict(snap["automatic"], candidates=candidates)
        return snap
    monkeypatch.setattr(product, "analysis_snapshot", fake)


def test_sided_candidates_exported_with_team(monkeypatch):
    _patch(monkeypatch, [
        {"id": 1, "second": 30, "event_type": "goal_candidate_home", "confidence": .7, "summary": "s",
         "source": "ocr", "side_team": "Granville Water-Polo"},
        {"id": 2, "second": 50, "event_type": "whistle_candidate", "confidence": .4, "summary": "w", "source": "audio"}])
    client = TestClient(app)
    files = _files(client, _match(client))
    rows = list(csv.DictReader(io.StringIO(files["04_sequences/auto_candidates.csv"])))
    assert [r["side_team"] for r in rows] == ["Granville Water-Polo", ""]
    assert "CÔTÉS DU BANDEAU PROUVÉS" in files["00_README.txt"]


def test_no_side_no_column(monkeypatch):
    _patch(monkeypatch, [{"id": 1, "second": 30, "event_type": "goal_candidate_home", "confidence": .7,
                          "summary": "s", "source": "ocr"}])
    client = TestClient(app)
    files = _files(client, _match(client))
    assert "side_team" not in files["04_sequences/auto_candidates.csv"].splitlines()[0]
    assert "CÔTÉS DU BANDEAU" not in files["00_README.txt"]


def test_unified_timeline_carries_side_team():
    from services.unified_timeline import review_candidates, unified_timeline
    t = unified_timeline(candidates=[
        {"second": 30, "event_type": "goal_candidate_home", "summary": "1–0", "side_team": "Granville Water-Polo"},
        {"second": 40, "event_type": "goal_candidate_away", "summary": "1–1"}])
    rows = [r for r in t["rows"] if r["source"] == "candidat à vérifier"]
    assert [r["team"] for r in rows] == ["Granville Water-Polo", ""]
    assert "côté du bandeau" in rows[0]["detail"] and "côté du bandeau" not in rows[1]["detail"]
    rc = review_candidates(t, "Granville Water-Polo", "CN Marseille")
    assert [r["side"] for r in rc["rows"]] == ["A", ""]
