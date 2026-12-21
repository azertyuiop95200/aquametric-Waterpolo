"""P1-875 : « Relancer » (interpréteur automatique, espace de travail) lance l'analyse complète, jamais une lecture réduite qui
remplacerait la bonne dans le rapport."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import pytest
from sqlalchemy import select

from db import SessionLocal
from models import AnalysisJob, AutonomousAnalysis, Match
from tests.test_concurrent_analysis_start_p1_351 import _client, _video_match


@pytest.mark.parametrize("path", ["/matches/{}/autonomy/run", "/match-analysis/{}/rapid-run"])
def test_rerun_queues_the_complete_analysis(monkeypatch, path):
    import video_action_routes as routes
    client = _client()
    match_id = _video_match(monkeypatch, client)
    started = []
    monkeypatch.setattr(routes, "upload_analysis_background", lambda mid, job, audio: started.append(mid))
    with SessionLocal() as db:
        db.add(AutonomousAnalysis(match_id=match_id, status="complete", engine_version="complete", observations_json="[]"))
        db.commit()
        before = db.scalar(select(AutonomousAnalysis.id).where(AutonomousAnalysis.match_id == match_id)
                           .order_by(AutonomousAnalysis.id.desc()))
    answer = client.post(path.format(match_id), follow_redirects=False)
    assert answer.status_code == 303 and answer.headers["location"] == f"/matches/{match_id}/analysis/result"
    assert started == [match_id]
    with SessionLocal() as db:
        latest = db.scalar(select(AutonomousAnalysis.id).where(AutonomousAnalysis.match_id == match_id)
                           .order_by(AutonomousAnalysis.id.desc()))
        assert latest == before  # l'analyse du rapport reste en place jusqu'à la fin de la nouvelle
        assert db.scalar(select(AnalysisJob).where(AnalysisJob.match_id == match_id, AnalysisJob.status == "queued"))
    # Deuxième clic pendant l'analyse : pas de seconde analyse.
    assert client.post(path.format(match_id), follow_redirects=False).status_code == 303 and started == [match_id]


def test_rerun_refused_for_someone_else_or_without_the_file(monkeypatch):
    owner = _client()
    match_id = _video_match(monkeypatch, owner)
    assert _client().post(f"/matches/{match_id}/autonomy/run", follow_redirects=False).status_code == 404
    with SessionLocal() as db:
        db.get(Match, match_id).video_path = "absent.mp4"
        db.commit()
    assert owner.post(f"/matches/{match_id}/autonomy/run", follow_redirects=False).status_code == 404
