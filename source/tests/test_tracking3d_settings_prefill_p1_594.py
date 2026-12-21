"""P1-594 : page « Réglages » d'une analyse Tracking 3D.

- tâche rattachée à un match masculin (bassin 30 m) : le bassin du match est présélectionné — avant, 25 × 20 m par
  défaut, et une analyse lancée sans y penser plaçait tous les joueurs sur un bassin trop court (positions, distances,
  zones fausses) ;
- relance d'une analyse : les réglages précédents sont repris (bassin, segment, bonnets, côté, mi-temps, ballon…) au
  lieu des défauts remis en silence.
"""
import json
import os
import re

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import pytest

pytest.importorskip("fastapi")

from db import SessionLocal
from match_stats_models import MatchPoolSettings, MatchTacticsLink
from models import Match
from tests.test_tactics_link_routes import _client, _job, _match


def _selected(page, select_id):
    part = page[page.index(f'id="{select_id}"'):]
    part = part[:part.index("</select>")]
    return re.findall(r'<option value="([^"]+)"\s*selected', part)


def _value(page, input_id):
    m = re.search(rf'id="{input_id}"[^>]*value="([^"]*)"', page)
    return m.group(1) if m else None


def _linked_job(client, tmp_path, monkeypatch, params=None):
    match_id = _match(client)
    with SessionLocal() as db:
        owner = db.get(Match, match_id).owner_id
    job_id = _job(owner, tmp_path, monkeypatch, status="uploaded", with_json=False)
    import tracking3d_routes as t3d
    with SessionLocal() as db:
        job = db.get(t3d.Tracking3DJob, job_id)
        job.duration_s, job.fps, job.width, job.height = 600.0, 25.0, 1280, 720
        db.add(MatchTacticsLink(match_id=match_id, owner_id=owner, job_id=job_id))
        db.commit()
    return match_id, owner, job_id


def test_unlinked_job_keeps_form_defaults(tmp_path, monkeypatch):
    client = _client()
    match_id = _match(client)
    with SessionLocal() as db:
        owner = db.get(Match, match_id).owner_id
    job_id = _job(owner, tmp_path, monkeypatch, status="uploaded", with_json=False)
    page = client.get(f"/tracking-3d/jobs/{job_id}/calibrate").text
    assert _selected(page, "t3d-pool") == ["25x20"] and _selected(page, "t3d-ac") == ["blanc"]
    assert "t3d-pool-note" not in page and "t3d-prev-note" not in page


def test_men_match_preselects_30m_pool(tmp_path, monkeypatch):
    client = _client()
    match_id, _, job_id = _linked_job(client, tmp_path, monkeypatch)
    with SessionLocal() as db:
        db.get(Match, match_id).team.category = "men"
        db.get(Match, match_id).match_date = "2024-11-16"   # P1-888 : 30 m avant la saison 2025-2026
        db.commit()
    page = client.get(f"/tracking-3d/jobs/{job_id}/calibrate").text
    assert _selected(page, "t3d-pool") == ["30x20"]
    assert 'id="t3d-pool-note"' in page and "30 × 20 m" in page
    with SessionLocal() as db:
        db.get(Match, match_id).match_date = "2025-10-04"
        db.commit()
    assert _selected(client.get(f"/tracking-3d/jobs/{job_id}/calibrate").text, "t3d-pool") == ["25x20"]


def test_custom_match_length_preselects_other(tmp_path, monkeypatch):
    client = _client()
    match_id, owner, job_id = _linked_job(client, tmp_path, monkeypatch)
    with SessionLocal() as db:
        db.add(MatchPoolSettings(match_id=match_id, owner_id=owner, length_m=28.0))
        db.commit()
    page = client.get(f"/tracking-3d/jobs/{job_id}/calibrate").text
    assert _selected(page, "t3d-pool") == ["custom"] and _value(page, "t3d-L") == "28" and _value(page, "t3d-W") == "20"
    custom = page[page.index('id="t3d-pool"'):]
    assert '<label class="t3d-custom">' in custom and '<label class="t3d-custom" hidden>' not in custom


def test_relaunch_reuses_previous_settings(tmp_path, monkeypatch):
    client = _client()
    _, _, job_id = _linked_job(client, tmp_path, monkeypatch)
    import tracking3d_routes as t3d
    params = {"pool_length": 30.0, "pool_width": 20.0, "start_s": 120.0, "end_s": 300.5, "team_a_color": "noir",
              "team_b_color": "blanc", "team_a_defends_left": False, "halftime_s": 250.5, "ocr": False,
              "overlay": False, "ball_color": next(iter(t3d.BALL_LABELS))}
    assert params["team_a_color"] in t3d.COLOR_LABELS
    with SessionLocal() as db:
        job = db.get(t3d.Tracking3DJob, job_id)
        job.params_json, job.status = json.dumps(params), "error"
        db.commit()
    page = client.get(f"/tracking-3d/jobs/{job_id}/calibrate").text
    assert _selected(page, "t3d-pool") == ["30x20"]
    assert _value(page, "t3d-s") == "120" and _value(page, "t3d-e") == "300.5" and _value(page, "t3d-ht") == "250.5"
    assert _selected(page, "t3d-ac") == ["noir"] and _selected(page, "t3d-bc") == ["blanc"]
    assert _selected(page, "t3d-side") == ["right"] and _selected(page, "t3d-ball") == [params["ball_color"]]
    assert re.search(r'id="t3d-ocr"\s*>', page) and re.search(r'id="t3d-ov"\s*>', page)
    assert 'id="t3d-prev-note"' in page
