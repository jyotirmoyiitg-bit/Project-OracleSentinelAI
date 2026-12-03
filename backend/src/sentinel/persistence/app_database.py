"""Phase 34: what the application database is and what it supports, for Admin and the setup script.

Nothing here returns or logs a password. A connection test opens its own short-lived connection.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine, make_url
from sqlalchemy.exc import SQLAlchemyError

from sentinel.config.settings import Settings, app_database_url
from sentinel.knowledge.vectors import (
    embedding_column_is_vector,
    pgvector_available,
    pgvector_installed,
)

SCHEMA_HEAD = "0013"


@dataclass
class DatabaseFacts:
    ok: bool
    message: str
    server_version: str = ""
    pgvector: str = "unknown"  # in_use, installed, available, not_available, unknown
    search_mode: str = "unknown"  # vectors, keywords
    schema_version: str = ""
    schema_head: str = SCHEMA_HEAD
    tables: int = 0

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def connection_parts(settings: Settings) -> dict[str, Any]:
    """Where the app connects, without the password. Parts come from APP_DB_* or from DATABASE_URL."""
    from_parts = bool(settings.app_db_host.strip())
    try:
        url = make_url(settings.database_url)
        host, port, name, user = url.host or "", url.port or 5432, url.database or "", url.username or ""
        password_set = bool(url.password)
        backend = url.get_backend_name()
    except (ValueError, TypeError):
        host, port, name, user, password_set, backend = "", 5432, "", "", False, "unknown"
    return {
        "location": settings.app_db_loc_postgres,
        "source": "APP_DB_* settings" if from_parts else "DATABASE_URL",
        "backend": backend,
        "host": host,
        "port": port,
        "database": name,
        "user": user,
        "password_set": password_set,
        "vectors_setting": settings.app_db_vectors,
    }


def inspect_connection(connection: Connection, vectors_setting: str) -> DatabaseFacts:
    """Read the version, pgvector, schema version and table count over an open connection."""
    if connection.dialect.name != "postgresql":
        return DatabaseFacts(True, "Not PostgreSQL (tests or preview use SQLite).", search_mode="keywords")
    version = str(connection.execute(text("SHOW server_version")).scalar() or "")
    available = pgvector_available(connection)
    installed = pgvector_installed(connection)
    tables = int(connection.execute(text(
        "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = current_schema()",
    )).scalar() or 0)
    schema = ""
    if connection.execute(text(
        "SELECT 1 FROM information_schema.tables WHERE table_schema = current_schema() AND table_name = 'alembic_version'",
    )).first():
        schema = str(connection.execute(text("SELECT version_num FROM alembic_version")).scalar() or "")
    column_vector = embedding_column_is_vector(connection)
    in_use = installed and column_vector and vectors_setting != "off"
    state = "in_use" if in_use else "installed" if installed else "available" if available else "not_available"
    return DatabaseFacts(
        True, "Connected.", server_version=version, pgvector=state,
        search_mode="vectors" if in_use else "keywords", schema_version=schema, tables=tables,
    )


def describe(settings: Settings, engine: Engine) -> dict[str, Any]:
    """The Admin summary of the running connection."""
    parts = connection_parts(settings)
    try:
        with engine.connect() as connection:
            facts = inspect_connection(connection, settings.app_db_vectors)
    except SQLAlchemyError as exc:
        facts = DatabaseFacts(False, f"The database did not answer ({type(exc).__name__}).")
    return {**parts, **facts.as_dict()}


def try_connection(settings: Settings, values: dict[str, Any], timeout_seconds: int = 8) -> DatabaseFacts:
    """Try new connection values. A blank password keeps the saved one. Nothing is changed."""
    trial = settings.model_copy(update={
        "app_db_host": str(values.get("host") or "").strip(),
        "app_db_port": int(values.get("port") or 5432),
        "app_db_name": str(values.get("database") or "").strip(),
        "app_db_user": str(values.get("user") or "").strip(),
        "app_db_vectors": str(values.get("vectors") or settings.app_db_vectors),
    })
    if not trial.app_db_host or not trial.app_db_name or not trial.app_db_user:
        return DatabaseFacts(False, "Host, database and user are required.")
    password = str(values.get("password") or "")
    if not password:
        password = saved_password(settings)
    engine = create_engine(
        app_database_url(trial, password), pool_pre_ping=False, connect_args={"connect_timeout": timeout_seconds},
    )
    try:
        with engine.connect() as connection:
            return inspect_connection(connection, trial.app_db_vectors)
    except SQLAlchemyError as exc:
        reason = str(getattr(exc, "orig", exc)).splitlines()[0][:200]
        # psycopg2 messages name the host and user but never the password.
        return DatabaseFacts(False, f"Connection failed: {reason}")
    finally:
        engine.dispose()


def saved_password(settings: Settings) -> str:
    from sentinel.config.secrets import SecretResolver

    if settings.app_db_password:
        return SecretResolver(settings.secret_key).resolve(settings.app_db_password) or ""
    try:
        return make_url(settings.database_url).password or ""
    except (ValueError, TypeError):
        return ""
