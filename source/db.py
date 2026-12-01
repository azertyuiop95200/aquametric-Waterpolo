import os
from sqlalchemy import String, create_engine, inspect, text
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import declarative_base, sessionmaker


def normalize_database_url(url: str) -> str:
    """Normalize hosted Postgres URLs for SQLAlchemy + psycopg 3.

    Render/local SQLite continues to work unchanged. Supabase/other PostgreSQL
    connection strings can be pasted as postgres:// or postgresql://.
    """
    url = (url or "").strip()
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://"):]
    if url.startswith("postgresql://") and not url.startswith("postgresql+psycopg://"):
        return "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


DATABASE_URL = normalize_database_url(os.getenv("DATABASE_URL", "sqlite:///./aquametric.db"))
is_sqlite = DATABASE_URL.startswith("sqlite")
# prepare_threshold=None keeps psycopg compatible with Supabase/PgBouncer poolers.
connect_args = {"check_same_thread": False} if is_sqlite else {"prepare_threshold": None, "connect_timeout": 15}
engine_kwargs = {"future": True, "pool_pre_ping": True}
if not is_sqlite:
    engine_kwargs["pool_recycle"] = 300
engine = create_engine(DATABASE_URL, connect_args=connect_args, **engine_kwargs)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@compiles(String, "postgresql")
def _postgres_unbounded_varchar(element, compiler, **kw):
    """SQLite ignores VARCHAR lengths, so the app never enforced them. On Postgres
    an over-long team or player name would crash a request: store unbounded text."""
    return "VARCHAR"


def harden_postgres(target_engine=None) -> int:
    """Supabase exposes the public schema through its REST API. Enable row-level
    security (no policy = no API access) on every app table; the app connects as
    the owner and is not affected. Returns the number of tables processed."""
    target_engine = target_engine or engine
    if target_engine.dialect.name != "postgresql":
        return 0
    names = inspect(target_engine).get_table_names(schema="public")
    with target_engine.begin() as connection:
        for name in names:
            connection.execute(text(f'ALTER TABLE public."{name}" ENABLE ROW LEVEL SECURITY'))
    return len(names)
