"""P3-592 : la tâche Tracking 3D rattachée au match mais absente de la liste des tâches exploitables est affichée avec
son état réel sur la page de suivi (« en échec », « terminée »…) — avant, toujours « (en cours) », même pour une tâche
en échec ou terminée hors des 50 plus récentes."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import pytest

pytest.importorskip("fastapi")

from db import SessionLocal
from match_stats_models import MatchTacticsLink
from models import Match
from tests.test_tactics_link_routes import _client, _job, _match


@pytest.mark.parametrize("status, label", [("error", "en échec"), ("running", "en cours"), ("uploaded", "à calibrer")])
def test_linked_unlisted_job_shows_its_real_state(tmp_path, monkeypatch, status, label):
    client = _client()
    match_id = _match(client)
    with SessionLocal() as db:
        owner = db.get(Match, match_id).owner_id
    job_id = _job(owner, tmp_path, monkeypatch, status=status, with_json=False)
    with SessionLocal() as db:
        db.add(MatchTacticsLink(match_id=match_id, owner_id=owner, job_id=job_id))
        db.commit()
    page = client.get(f"/matches/{match_id}/suivi").text
    option = page[page.index(f'<option value="{job_id}"'):]
    option = option[:option.index("</option>")]
    assert "selected" in option and f"Q1 Granville ({label})" in option
