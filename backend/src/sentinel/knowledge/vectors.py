"""Phase 34: whether knowledge search may use pgvector.

A local Windows PostgreSQL often has no pgvector. Then (or with APP_DB_VECTORS=off) passages are stored without an
embedding and found by full-text and ORA-code search. The decision is made once per engine.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import Session

_CACHE: dict[int, bool] = {}


def pgvector_available(connection: Connection) -> bool:
    """The server can install pgvector (it is in pg_available_extensions)."""
    if connection.dialect.name != "postgresql":
        return False
    return connection.execute(text("SELECT 1 FROM pg_available_extensions WHERE name = 'vector'")).first() is not None


def pgvector_installed(connection: Connection) -> bool:
    """pgvector is installed in this database."""
    if connection.dialect.name != "postgresql":
        return False
    return connection.execute(text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")).first() is not None


def embedding_column_is_vector(connection: Connection) -> bool:
    if connection.dialect.name != "postgresql":
        return False
    row = connection.execute(text(
        "SELECT udt_name FROM information_schema.columns "
        "WHERE table_name = 'document_chunks' AND column_name = 'embedding' AND table_schema = current_schema()"
    )).first()
    return row is not None and str(row[0]) == "vector"


def migration_uses_vectors(connection: Connection, setting: str | None) -> bool:
    """Used by migrations 0005 and 0012: PostgreSQL, pgvector available, and APP_DB_VECTORS not off."""
    if (setting or "auto").strip().lower() == "off":
        return False
    return pgvector_available(connection)


def vectors_setting(attributes: dict[str, Any] | None = None) -> str:
    """APP_DB_VECTORS for a migration: the Alembic attribute first, then the settings."""
    if attributes and attributes.get("app_db_vectors"):
        return str(attributes["app_db_vectors"])
    try:
        from sentinel.config.settings import get_settings

        return get_settings().app_db_vectors
    except (ValueError, OSError):  # a migration must not fail because unrelated settings are incomplete
        return "auto"


def vectors_in_use(bind: Engine | Connection | Session | None, setting: str = "auto") -> bool:
    """Search and indexing may use pgvector: PostgreSQL, the extension installed, the column a vector, not off."""
    if bind is None or setting == "off":
        return False
    engine: Any = bind.get_bind() if isinstance(bind, Session) else bind
    if engine is None or engine.dialect.name != "postgresql":
        return False
    key = id(engine.engine if isinstance(engine, Connection) else engine)
    if key not in _CACHE:
        if isinstance(engine, Connection):
            _CACHE[key] = pgvector_installed(engine) and embedding_column_is_vector(engine)
        else:
            with engine.connect() as connection:
                _CACHE[key] = pgvector_installed(connection) and embedding_column_is_vector(connection)
    return _CACHE[key]


def keyword_only(bind: Engine | Connection | Session | None, setting: str = "auto") -> bool:
    """PostgreSQL without pgvector in use: index without embeddings and search by full text.

    SQLite (the tests) keeps its own Python ranking, so it is never keyword-only here.
    """
    if bind is None:
        return False
    engine: Any = bind.get_bind() if isinstance(bind, Session) else bind
    if engine is None or engine.dialect.name != "postgresql":
        return False
    return not vectors_in_use(engine, setting)


def forget_vectors_cache() -> None:
    _CACHE.clear()
