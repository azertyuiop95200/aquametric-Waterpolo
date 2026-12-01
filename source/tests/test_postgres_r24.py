"""Runs only when DATABASE_URL points to PostgreSQL (CI 'postgres' job)."""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

pytestmark = pytest.mark.skipif(not os.getenv("DATABASE_URL", "").startswith("postgres"), reason="PostgreSQL only")


def test_app_boots_and_tables_are_rls_protected():
    import main  # noqa: F401  boots, creates tables, hardens
    from sqlalchemy import text
    from db import engine

    with engine.connect() as conn:
        tables = conn.execute(text("select count(*) from pg_tables where schemaname='public'")).scalar()
        unprotected = conn.execute(text("select count(*) from pg_tables where schemaname='public' and not rowsecurity")).scalar()
    assert tables > 20
    assert unprotected == 0


def test_long_names_do_not_overflow_on_postgres():
    import main  # noqa: F401
    from db import SessionLocal
    from models import OfficialDataSource, OfficialFixture

    with SessionLocal() as db:
        src = OfficialDataSource(name="pg-long-" + "x" * 10, url="https://example.test")
        db.add(src)
        db.flush()
        db.add(OfficialFixture(source_id=src.id, external_key="pg-" + "k" * 300, competition="C" * 400,
                               home_team="H" * 400, away_team="A" * 400, status="s" * 80))
        db.commit()


def test_key_pages_render_on_postgres():
    from fastapi.testclient import TestClient
    import main

    client = TestClient(main.app)
    client.post("/register", data={"email": "pg@example.com", "password": "password123", "name": "PG"})
    r = client.post("/login", data={"email": "pg@example.com", "password": "password123"}, follow_redirects=False)
    assert r.status_code in (302, 303)
    for path in ("/my-team", "/calendar", "/competitions"):
        page = client.get(path)
        assert page.status_code == 200, (path, page.status_code)
    assert "Prochain match" in client.get("/my-team").text
