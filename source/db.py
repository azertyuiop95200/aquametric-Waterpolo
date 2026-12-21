import os
from sqlalchemy import String, create_engine, event, text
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
connect_args = {"check_same_thread": False} if is_sqlite else {}
engine_kwargs = {"future": True, "pool_pre_ping": True}
if not is_sqlite:
    engine_kwargs["pool_recycle"] = 300
engine = create_engine(DATABASE_URL, connect_args=connect_args, **engine_kwargs)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
Base = declarative_base()


@compiles(String, "postgresql")
def _unbounded_postgres_string(type_, compiler, **kw):
    """``String(60)`` -> VARCHAR sans limite sur PostgreSQL, comme sur SQLite (qui n'applique jamais la longueur).

    Sinon un nom ou une source un peu longs, acceptés partout ailleurs, donnent une erreur 500 (et l'application ne
    démarrait pas : ses propres données de référence dépassent les longueurs déclarées)."""
    return "VARCHAR"


def widen_postgres_strings(bind) -> int:
    """Colonnes VARCHAR(n) d'une base PostgreSQL créée par une version antérieure : limite retirée (aucune donnée
    modifiée). Renvoie le nombre de colonnes changées ; sans effet sur SQLite."""
    if bind.dialect.name != "postgresql":
        return 0
    quote = bind.dialect.identifier_preparer.quote
    with bind.begin() as conn:
        known = set(Base.metadata.tables)
        rows = [r for r in conn.execute(text(
            "SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = current_schema() "
            "AND data_type = 'character varying' AND character_maximum_length IS NOT NULL")) if r[0] in known]
        for table, column in rows:
            conn.execute(text(f"ALTER TABLE {quote(table)} ALTER COLUMN {quote(column)} TYPE VARCHAR"))
    return len(rows)


def _without_nul(value):
    if isinstance(value, str):
        return value.replace("\x00", "") if "\x00" in value else value
    if isinstance(value, dict):
        return {k: _without_nul(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return type(value)(_without_nul(v) for v in value)
    return value


if engine.dialect.name == "postgresql":
    @event.listens_for(engine, "before_cursor_execute", retval=True)
    def _strip_nul_parameters(conn, cursor, statement, parameters, context, executemany):
        """PostgreSQL refuse le caractère NUL dans un texte (fichier abîmé) : retiré au lieu d'une erreur 500."""
        return statement, _without_nul(parameters)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
