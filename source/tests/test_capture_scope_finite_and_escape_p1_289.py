"""P1-289 / P1-290 : page de capture par lien — portée non finie et paramètres de l'adresse échappés."""
import os
import re
import uuid
from urllib.parse import parse_qs

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

from analysis_input_routes_v3 import _scope_query
from main import app


def _client_with_match(opponent="Adversaire P1-289"):
    client = TestClient(app)
    email = f"scope-{uuid.uuid4().hex[:10]}@example.com"
    r = client.post("/register", data={"name": "Scope", "email": email, "password": "password123"},
                    follow_redirects=False)
    assert r.status_code == 303
    r = client.post("/analysis/url/create", data={
        "team_name": "Granville", "opponent": opponent,
        "video_url": "https://www.youtube.com/watch?v=Guo_UU282pI",
    }, follow_redirects=False)
    assert r.status_code == 303
    match_id = int(r.headers["location"].split("/matches/", 1)[1].split("/", 1)[0])
    return client, match_id


def _scope_values(html):
    m = re.search(r"requestedScopeStart=([^,;]+),requestedScopeEnd=([^,;]+);", html)
    assert m, "variables de portée absentes du script"
    return m.group(1), m.group(2)


def test_manual_scope_query_never_emits_infinite_values():
    for bad in (float("inf"), float("nan"), float("-inf")):
        q = parse_qs(_scope_query("manual", bad, bad))
        assert q["scope_start"] == ["0.000"]
        assert q["scope_end"] == ["0.000"]
    q = parse_qs(_scope_query("manual", 465.0, float("inf")))
    assert q["scope_start"] == ["465.000"] and q["scope_end"] == ["0.000"]


def test_capture_page_script_never_contains_inf_or_nan():
    client, match_id = _client_with_match()
    for mode in ("manual", "auto"):
        for raw in ("inf", "1e999", "nan", "Infinity"):
            page = client.get(f"/matches/{match_id}/analysis/browser-capture"
                              f"?scope_mode={mode}&scope_start={raw}&scope_end={raw}")
            assert page.status_code == 200
            start, end = _scope_values(page.text)
            for value in (start, end):
                float(value)  # nombre JS littéral valide
                assert "inf" not in value.lower() and "nan" not in value.lower()
    page = client.get(f"/matches/{match_id}/analysis/browser-capture?scope_mode=manual&scope_start=120&scope_end=900")
    assert _scope_values(page.text) == ("120.000", "900.000")


def test_capture_page_does_not_reflect_scope_mode_as_markup():
    client, match_id = _client_with_match()
    payload = "</script><script>alert(1)</script>"
    page = client.get(f"/matches/{match_id}/analysis/browser-capture", params={"scope_mode": payload})
    assert page.status_code == 200
    assert "alert(1)" not in page.text
    assert "Portée : automatique." in page.text  # libellé français (P3-75), valeur repliée sur « auto »


def test_capture_page_escapes_team_and_opponent_names():
    client, match_id = _client_with_match(opponent="<img src=x onerror=alert(2)>")
    page = client.get(f"/matches/{match_id}/analysis/browser-capture")
    assert page.status_code == 200
    assert "<img src=x onerror=alert(2)>" not in page.text
    assert "&lt;img src=x onerror=alert(2)&gt;" in page.text
