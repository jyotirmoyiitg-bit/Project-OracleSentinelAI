"""Phase 34 helper for Setup-LocalPostgres.ps1. Never prints a password.

The application password arrives in the SENTINEL_DB_PASSWORD environment variable of this process only, never on
the command line. Actions:

  migrate         alembic upgrade head as the application role
  verify          print the server version, pgvector state, schema version and table count (JSON)
  write-env       write APP_DB_* to the .env file, password encrypted with SECRET_KEY (backup first)
  export-sql      write the full DDL (offline alembic --sql) to a file; does not connect
  enable-vectors  turn a keyword-only database into a pgvector one (the extension must already exist)
"""

from __future__ import annotations

import argparse
import io
import json
import os
import sys
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND / "src"))

from cryptography.fernet import Fernet
from sentinel.config import env_file
from sentinel.config.settings import Settings, app_database_url
from sentinel.knowledge.constants import EMBEDDING_DIMENSIONS
from sentinel.persistence.app_database import inspect_connection
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError


def _settings(args: argparse.Namespace) -> Settings:
    return Settings(
        _env_file=None, app_db_host=args.host, app_db_port=args.port, app_db_name=args.database,
        app_db_user=args.user, app_db_vectors=args.vectors,
    )


def _url(args: argparse.Namespace) -> str:
    return app_database_url(_settings(args), os.environ.get("SENTINEL_DB_PASSWORD", ""))


def _alembic_config(url: str, vectors: str):  # type: ignore[no-untyped-def]
    from alembic.config import Config

    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "alembic"))
    config.attributes["database_url"] = url
    config.attributes["app_db_vectors"] = vectors
    return config


def migrate(args: argparse.Namespace) -> None:
    from alembic import command

    command.upgrade(_alembic_config(_url(args), args.vectors), "head")
    print("Tables created or brought up to date (alembic upgrade head).", flush=True)


def verify(args: argparse.Namespace) -> None:
    engine = create_engine(_url(args), connect_args={"connect_timeout": 10})
    try:
        with engine.connect() as connection:
            facts = inspect_connection(connection, args.vectors)
    finally:
        engine.dispose()
    print(json.dumps(facts.as_dict()), flush=True)


def write_env(args: argparse.Namespace) -> None:
    path = Path(args.env_file) if args.env_file else env_file.ROOT_ENV
    key = env_file.read_env_value("SECRET_KEY", path) or env_file.read_env_value("SECRET_KEY", env_file.ROOT_ENV) or ""
    password = os.environ.get("SENTINEL_DB_PASSWORD", "")
    try:
        stored = Fernet(key.encode("ascii")).encrypt(password.encode("utf-8")).decode("ascii")
    except (ValueError, TypeError) as exc:
        if not args.allow_plain_password:
            raise SystemExit(
                "SECRET_KEY in .env is not an encryption key, so the password cannot be stored encrypted. "
                "Generate one with: .\\.venv\\Scripts\\python.exe scripts\\encrypt-secret.py key  (note: other "
                "values encrypted with the old key must then be encrypted again), or rerun with -AllowPlainPassword."
            ) from exc
        stored = password
    backup = env_file.update_env_file({
        "APP_DB_LOC_POSTGRES": "local",
        "APP_DB_HOST": args.host,
        "APP_DB_PORT": str(args.port),
        "APP_DB_NAME": args.database,
        "APP_DB_USER": args.user,
        "APP_DB_PASSWORD": stored,
        "APP_DB_VECTORS": args.vectors,
    }, path)
    encrypted = stored != password or not password
    print(json.dumps({"env_file": str(path), "backup": backup.name if backup else "", "encrypted": encrypted}), flush=True)


def export_sql(args: argparse.Namespace) -> None:
    from alembic import command

    url = app_database_url(_settings(args), "password-not-used")
    config = _alembic_config(url, args.vectors)
    buffer = io.StringIO()
    config.output_buffer = buffer
    with redirect_stdout(io.StringIO()):
        command.upgrade(config, "head", sql=True)
    Path(args.output).write_text(buffer.getvalue(), encoding="utf-8")
    print(f"DDL written to {args.output}.", flush=True)


def enable_vectors(args: argparse.Namespace) -> None:
    dimensions = int(EMBEDDING_DIMENSIONS)
    engine = create_engine(_url(args), connect_args={"connect_timeout": 10})
    try:
        with engine.begin() as connection:
            if connection.execute(text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")).first() is None:
                raise SystemExit("The vector extension is not installed in this database. The script creates it first.")
            kind = connection.execute(text(
                "SELECT udt_name FROM information_schema.columns WHERE table_schema = current_schema() "
                "AND table_name = 'document_chunks' AND column_name = 'embedding'",
            )).scalar()
            if kind == "vector":
                print("Knowledge search already uses pgvector.", flush=True)
                return
            connection.execute(text(
                f"ALTER TABLE document_chunks ALTER COLUMN embedding TYPE vector({dimensions}) "
                f"USING NULL::vector({dimensions})",
            ))
            connection.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_document_chunks_embedding_cosine "
                "ON document_chunks USING hnsw (embedding vector_cosine_ops)",
            ))
            # An empty model name never matches a provider, so the next scan embeds every passage.
            connection.execute(text("UPDATE documents SET embedding_model = ''"))
    finally:
        engine.dispose()
    print("Knowledge search now uses pgvector. Run the knowledge indexing step to embed the passages.", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=("migrate", "verify", "write-env", "export-sql", "enable-vectors"))
    parser.add_argument("--host", default="localhost")
    parser.add_argument("--port", type=int, default=5432)
    parser.add_argument("--database", default="sentinel")
    parser.add_argument("--user", default="sentinel_app")
    parser.add_argument("--vectors", choices=("auto", "off"), default="auto")
    parser.add_argument("--env-file", default="")
    parser.add_argument("--output", default="")
    parser.add_argument("--allow-plain-password", action="store_true")
    args = parser.parse_args()
    actions = {
        "migrate": migrate, "verify": verify, "write-env": write_env,
        "export-sql": export_sql, "enable-vectors": enable_vectors,
    }
    try:
        actions[args.action](args)
    except SQLAlchemyError as exc:
        reason = str(getattr(exc, "orig", exc)).splitlines()[0][:240]
        raise SystemExit(f"Database error: {reason}") from None


if __name__ == "__main__":
    main()
