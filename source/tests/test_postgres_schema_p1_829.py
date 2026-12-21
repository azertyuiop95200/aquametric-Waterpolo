"""P1-829 : l'application ne démarrait pas sur PostgreSQL (hébergement à données durables, pris en charge par ``db``).

1. ``tracking3d_jobs`` créée à l'import avant ``users`` (clé étrangère) ; 2. données de référence plus longues que
``String(n)`` ; 3. caractère NUL refusé dans un texte. La partie « vraie base » tourne si AQUAMETRIC_TEST_POSTGRES_URL
donne une base PostgreSQL VIDE ; le reste (SQL produit) tourne partout."""
import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import String, Text, create_mock_engine
from sqlalchemy.dialects import postgresql, sqlite

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import db as database

SOURCE = Path(__file__).resolve().parents[1]


def test_string_has_no_limit_on_postgresql_only():
    assert String(60).compile(dialect=postgresql.dialect()) == "VARCHAR"
    assert Text().compile(dialect=postgresql.dialect()) == "TEXT"
    assert String(60).compile(dialect=sqlite.dialect()) == "VARCHAR(60)"


def test_tracking3d_schema_creates_users_first():
    from tracking3d_routes import TRACKING3D_TABLES
    statements = []
    engine = create_mock_engine("postgresql+psycopg://", lambda sql, *a, **k: statements.append(
        str(sql.compile(dialect=postgresql.dialect()))))
    database.Base.metadata.create_all(engine, tables=TRACKING3D_TABLES, checkfirst=False)
    created = [s.split("CREATE TABLE ")[1].split(" ")[0] for s in statements if "CREATE TABLE " in s]
    assert created.index("users") < created.index("tracking3d_jobs") < created.index("tracking3d_gemini_runs")


def test_nul_character_removed_from_parameters():
    clean = database._without_nul
    assert clean({"a": "x\x00y", "b": 3, "c": None}) == {"a": "xy", "b": 3, "c": None}
    assert clean([("x\x00",), ("y",)]) == [("x",), ("y",)]


def test_widen_is_a_no_op_on_sqlite():
    if database.is_sqlite:
        assert database.widen_postgres_strings(database.engine) == 0


@pytest.mark.skipif(not os.getenv("AQUAMETRIC_TEST_POSTGRES_URL"), reason="aucune base PostgreSQL de test")
def test_application_starts_on_a_new_postgresql_database(tmp_path):
    code = (
        "from sqlalchemy import text, select\n"
        "import main, db\n"
        "from models import User\n"
        "long = 'N' * 500\n"
        "with db.SessionLocal() as s:\n"
        "    s.add(User(name=long + '\\x00', email='pg@example.org', password_hash='x')); s.commit()\n"
        "    assert s.scalar(select(User.name).where(User.email == 'pg@example.org')) == long\n"
        "with db.engine.begin() as c:\n"
        "    c.execute(text(\"ALTER TABLE matches ALTER COLUMN opponent TYPE VARCHAR(160)\"))\n"
        "assert db.widen_postgres_strings(db.engine) == 1 and db.widen_postgres_strings(db.engine) == 0\n"
        "print('OK-PG')\n")
    env = {**os.environ, "DATABASE_URL": os.environ["AQUAMETRIC_TEST_POSTGRES_URL"], "PYTHONPATH": str(SOURCE),
           "UPLOAD_DIR": str(tmp_path / "u"), "EVIDENCE_DIR": str(tmp_path / "e"), "SECRET_KEY": "test"}
    done = subprocess.run([sys.executable, "-c", code], cwd=SOURCE, env=env, capture_output=True, text=True, timeout=300)
    assert "OK-PG" in done.stdout, done.stderr[-3000:]
