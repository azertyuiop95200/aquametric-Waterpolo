"""P1-598 : « Supprimer cette analyse » (Tracking 3D) effaçait vidéo, résultats et fichiers sans confirmation, même pour
une analyse reprise dans le rapport d'un match ; et le rattachement au match restait en base, orphelin (une base qui
réutilise le numéro rattachait alors en silence une AUTRE analyse au match)."""
import os

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

pytest.importorskip("fastapi")

from sqlalchemy import select

from db import SessionLocal
from match_stats_models import MatchTacticsLink
from models import Match
from tests.test_tactics_link_routes import _client, _job, _match


def _linked(tmp_path, monkeypatch):
    client = _client()
    match_id = _match(client)
    with SessionLocal() as db:
        owner = db.get(Match, match_id).owner_id
    job_id = _job(owner, tmp_path, monkeypatch)
    with SessionLocal() as db:
        db.add(MatchTacticsLink(match_id=match_id, owner_id=owner, job_id=job_id, offset_s=4.0))
        db.commit()
    return client, match_id, owner, job_id


def _form(html):
    part = html[html.index('id="t3dDelete"'):]
    return part[:part.index(">")]


def test_delete_asks_confirmation_naming_linked_match(tmp_path, monkeypatch):
    client, match_id, owner, job_id = _linked(tmp_path, monkeypatch)
    form = _form(client.get(f"/tracking-3d/jobs/{job_id}").text)
    assert 'onsubmit="return confirm(this.dataset.confirm)"' in form
    assert "Supprimer définitivement cette analyse" in form and "rapport du match contre" in form
    free = _job(owner, tmp_path, monkeypatch)
    form = _form(client.get(f"/tracking-3d/jobs/{free}").text)
    assert "confirm(" in form and "rapport du match" not in form


def test_delete_removes_match_link(tmp_path, monkeypatch):
    client, match_id, owner, job_id = _linked(tmp_path, monkeypatch)
    r = client.post(f"/tracking-3d/jobs/{job_id}/delete", follow_redirects=False)
    assert r.status_code == 303
    with SessionLocal() as db:
        assert db.scalar(select(MatchTacticsLink).where(MatchTacticsLink.match_id == match_id)) is None
    assert client.get(f"/matches/{match_id}/suivi").status_code == 200
    assert client.get(f"/matches/{match_id}/statistiques").status_code == 200
