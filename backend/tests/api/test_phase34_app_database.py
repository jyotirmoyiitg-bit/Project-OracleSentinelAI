"""Phase 34: the application database may be a local PostgreSQL, described by APP_DB_* settings."""

import io
from contextlib import redirect_stdout
from pathlib import Path

import pytest
from alembic.config import Config
from cryptography.fernet import Fernet
from sqlalchemy import select
from sqlalchemy.engine import make_url

from alembic import command
from sentinel.api.v1 import admin
from sentinel.config import env_file
from sentinel.config.secrets import SecretResolver
from sentinel.config.settings import Settings
from sentinel.config.store import public_config
from sentinel.knowledge.embeddings import KeywordOnlyEmbeddingProvider
from sentinel.knowledge.store import _check_vectors
from sentinel.knowledge.vectors import keyword_only
from sentinel.persistence.app_database import DatabaseFacts
from sentinel.persistence.models import AuditEvent
from tests.api.test_config import _client

BACKEND = Path(__file__).resolve().parents[2]
ADMIN = {"X-Sentinel-Role": "admin", "X-Sentinel-Principal": "sentinel"}
OPERATOR = {"X-Sentinel-Role": "operator", "X-Sentinel-Principal": "olga"}
VALUES = {"location": "local", "host": "db.example", "port": 5433, "database": "sentinel", "user": "sentinel_app",
          "password": "N3w:p@ss/word", "vectors": "off"}


def test_docker_stays_the_default_and_database_url_is_used_without_parts() -> None:
    settings = Settings(_env_file=None, database_url="postgresql+psycopg2://a:b@h:5432/x")
    assert settings.app_db_loc_postgres == "docker" and settings.app_db_vectors == "auto"
    assert settings.database_url == "postgresql+psycopg2://a:b@h:5432/x"


def test_parts_win_and_are_escaped_and_decrypted() -> None:
    key = Fernet.generate_key().decode()
    secret = Fernet(key.encode()).encrypt(b"p@ss:w/rd").decode()
    settings = Settings(
        _env_file=None, secret_key=key, database_url="postgresql+psycopg2://old:old@old:5432/old",
        app_db_loc_postgres="local", app_db_host="localhost", app_db_port=5544, app_db_name="sentinel",
        app_db_user="sentinel_app", app_db_password=secret,
    )
    url = make_url(settings.database_url)
    assert (url.host, url.port, url.database, url.username, url.password) == (
        "localhost", 5544, "sentinel", "sentinel_app", "p@ss:w/rd",
    )


def test_app_db_settings_never_reach_app_config() -> None:
    stored = public_config(Settings(_env_file=None, app_db_host="localhost", app_db_password="x"))
    assert not [key for key in stored if key.startswith("app_db_") or key == "database_url"]


def test_env_file_updates_in_place_keeps_comments_and_backs_up(tmp_path: Path) -> None:
    path = tmp_path / ".env"
    path.write_bytes(b"# my settings\r\nSECRET_KEY=abc\r\nAPP_DB_HOST=old\r\n\r\nLOG_LEVEL=INFO\r\n")
    backup = env_file.update_env_file({"APP_DB_HOST": "new host", "APP_DB_PORT": "5433"}, path)
    text = path.read_bytes().decode()
    assert backup is not None and backup.read_bytes().startswith(b"# my settings")
    assert text.startswith("# my settings\r\nSECRET_KEY=abc\r\nAPP_DB_HOST=\"new host\"\r\n")
    assert "LOG_LEVEL=INFO" in text and text.rstrip().endswith("APP_DB_PORT=5433")
    assert env_file.read_env_value("APP_DB_HOST", path) == "new host"
    with pytest.raises(env_file.EnvFileError):
        env_file.update_env_file({"bad key": "x"}, path)


def test_a_env_file_with_a_byte_order_mark_still_loads_and_keeps_its_mark(tmp_path: Path) -> None:
    """Windows PowerShell 5.1 writes UTF-8 with a BOM; the first key must not be lost."""
    key = Fernet.generate_key().decode()
    path = tmp_path / ".env"
    path.write_bytes(b"\xef\xbb\xbfSECRET_KEY=" + key.encode() + b"\r\nLOG_LEVEL=INFO\r\n")
    assert Settings(_env_file=str(path)).secret_key == key
    assert env_file.read_env_value("SECRET_KEY", path) == key
    env_file.update_env_file({"SECRET_KEY": "replaced"}, path, backup=False)
    assert path.read_bytes().startswith(b"\xef\xbb\xbfSECRET_KEY=replaced\r\n")
    assert path.read_bytes().count(b"SECRET_KEY") == 1


def test_keyword_only_never_applies_to_sqlite(sessions) -> None:
    with sessions() as session:
        assert keyword_only(session, "off") is False
    provider = KeywordOnlyEmbeddingProvider()
    vectors = provider.embed_documents_sync(["a", "b"])
    _check_vectors(2, vectors)  # an empty vector is accepted and stored as NULL
    assert vectors == [[], []] and provider.embed_query_sync("x") == []


@pytest.mark.parametrize("vectors", ["off", "auto"])
def test_offline_sql_uses_pgvector_only_when_allowed(vectors: str) -> None:
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "alembic"))
    config.attributes["database_url"] = "postgresql+psycopg2://u:p@localhost:5432/sentinel"
    config.attributes["app_db_vectors"] = vectors
    buffer = io.StringIO()
    config.output_buffer = buffer
    with redirect_stdout(io.StringIO()):
        command.upgrade(config, "head", sql=True)
    sql = buffer.getvalue()
    assert "CREATE TABLE document_chunks" in sql
    assert ("CREATE EXTENSION IF NOT EXISTS vector" in sql) is (vectors == "auto")
    assert ("vector(768)" in sql) is (vectors == "auto")


@pytest.fixture
def admin_env(tmp_path, monkeypatch, settings):
    path = tmp_path / ".env"
    path.write_text("SECRET_KEY=placeholder\nDATABASE_URL=postgresql+psycopg2://postgres:postgres@localhost/sentinel\n")
    monkeypatch.setattr(env_file, "ROOT_ENV", path)
    settings.secret_key = Fernet.generate_key().decode()
    return path


def test_summary_shows_no_password_and_needs_platform_read(settings, sessions, admin_env) -> None:
    client = _client(settings, sessions)
    try:
        denied = client.get("/api/v1/admin/app-database", headers=OPERATOR)
        summary = client.get("/api/v1/admin/app-database", headers=ADMIN)
    finally:
        client.__exit__(None, None, None)
    assert denied.status_code == 403
    body = summary.json()
    assert summary.status_code == 200 and body["location"] == "docker" and body["source"] == "DATABASE_URL"
    assert "password" not in body and "postgres:postgres" not in summary.text


def test_save_is_refused_when_the_test_fails_unless_forced(settings, sessions, admin_env, monkeypatch) -> None:
    monkeypatch.setattr(admin, "try_connection", lambda _settings, _values: DatabaseFacts(False, "Connection failed: refused"))
    client = _client(settings, sessions)
    try:
        operator = client.put("/api/v1/admin/app-database", json=VALUES, headers=OPERATOR)
        refused = client.put("/api/v1/admin/app-database", json=VALUES, headers=ADMIN)
        before = admin_env.read_text()
        forced = client.put("/api/v1/admin/app-database", json={**VALUES, "force": True}, headers=ADMIN)
    finally:
        client.__exit__(None, None, None)
    assert operator.status_code == 403
    assert refused.status_code == 400 and "Save anyway" in refused.json()["detail"]
    assert "APP_DB_HOST" not in before
    assert forced.status_code == 200 and "Restart the API" in forced.json()["message"]
    assert "N3w:p@ss/word" not in forced.text


def test_save_writes_encrypted_values_backs_up_and_audits(settings, sessions, admin_env, monkeypatch) -> None:
    monkeypatch.setattr(admin, "try_connection", lambda _settings, _values: DatabaseFacts(True, "Connected.", tables=40))
    client = _client(settings, sessions)
    try:
        saved = client.put("/api/v1/admin/app-database", json=VALUES, headers=ADMIN)
    finally:
        client.__exit__(None, None, None)
    assert saved.status_code == 200 and saved.json()["backup"].startswith(".env.bak-")
    text = admin_env.read_text()
    assert "N3w:p@ss/word" not in text and "DATABASE_URL=postgresql" in text
    stored = env_file.read_env_value("APP_DB_PASSWORD", admin_env) or ""
    assert SecretResolver(settings.secret_key).resolve(stored) == "N3w:p@ss/word"
    assert env_file.read_env_value("APP_DB_LOC_POSTGRES", admin_env) == "local"
    assert env_file.read_env_value("APP_DB_VECTORS", admin_env) == "off"
    with sessions.begin() as session:
        audit = session.scalar(select(AuditEvent).where(
            AuditEvent.action == "app_database.update", AuditEvent.outcome == "updated",
        ))
    assert audit is not None and "APP_DB_PASSWORD" in audit.detail["keys"]
    assert "N3w" not in str(audit.detail)


def test_a_real_connection_failure_is_reported_without_the_password(settings) -> None:
    from sentinel.persistence.app_database import try_connection

    facts = try_connection(settings, {**VALUES, "host": "127.0.0.1", "port": 1}, timeout_seconds=2)
    assert facts.ok is False and facts.message.startswith("Connection failed")
    assert "N3w:p@ss/word" not in facts.message
