"""P1-291 : champs numériques « inf » / « nan » des routes de capture neutralisés à l'entrée de v16."""
from __future__ import annotations

import json
import math
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

import capture_turbo_routes_v16 as v16
from analysis_product_routes import _capture_session_dir
from capture_turbo_routes import _read_state
from db import SessionLocal
from main import app
from models import Match, User

client = TestClient(app)


def test_finite_form_replaces_non_finite_values():
    assert v16._finite_form(float("inf"), 0.0) == 0.0
    assert v16._finite_form(float("-inf"), 2.0) == 2.0
    assert v16._finite_form(float("nan"), 1.0) == 1.0
    assert v16._finite_form("abc", 3.0) == 3.0
    assert v16._finite_form(12.5, 0.0) == 12.5
    assert v16._finite_form(0.0, 100.0) == 0.0


def test_session_with_infinite_fields_keeps_finite_state():
    email = f"p1291-{uuid.uuid4().hex[:10]}@example.com"
    r = client.post("/register", data={"name": "P1-291", "email": email, "password": "password123"},
                    follow_redirects=False)
    assert r.status_code == 303
    r = client.post("/analysis/url/create", data={
        "team_name": "Granville", "opponent": "Inf Test",
        "video_url": "https://www.youtube.com/watch?v=Guo_UU282pI",
    }, follow_redirects=False)
    assert r.status_code == 303
    match_id = int(r.headers["location"].split("/matches/", 1)[1].split("/", 1)[0])

    r = client.post(f"/matches/{match_id}/analysis/browser-capture/session", data={
        "source_start_second": "inf", "source_duration_seconds": "Infinity", "playback_rate": "nan",
        "analysis_scope_start_second": "inf", "analysis_scope_end_second": "nan",
    })
    assert r.status_code == 200, r.text
    session_id = r.json()["session_id"]
    with SessionLocal() as db:
        match = db.get(Match, match_id)
        user = db.get(User, match.owner_id)
        state = _read_state(_capture_session_dir(user, match, session_id))
    text = json.dumps(state)  # json.dumps écrit « Infinity » / « NaN » s'il en reste
    assert "Infinity" not in text and "NaN" not in text
    for value in state.values():
        if isinstance(value, float):
            assert math.isfinite(value)
