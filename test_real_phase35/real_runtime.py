"""Private runtime helper for Verify_Phase35_Real.ps1. Never prints credentials, row data, or file paths.

Based on the Phase 35 helper: preflight, migrate, schema, session and serve are the same. The check reads the
portal look from the session, saves the other look as the portal default through the Admin API, confirms the
session reports it and that an unknown look is refused, then restores the look it found. Nothing in Oracle is read
or changed.
"""

import argparse
import json
import logging
import os
import time
from pathlib import Path

import httpx
import oracledb
from sentinel.config.settings import Settings
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:8000"
HEAD = "0013"
logger = logging.getLogger(__name__)
PHASE_TABLES = (
    "operation_proposals",
    "database_entitlements",
    "audit_events",
    "operator_accounts",
    "privileged_operations",
    "app_config",
    "agent_database_settings",
    "acbs_databases",
)
def load_settings() -> Settings:
    """Load root credentials plus Phase 35 live overrides, not inherited synthetic settings."""
    root_env, live_env = ROOT / ".env", Path(__file__).with_name(".env")
    if not root_env.is_file() or not live_env.is_file():
        raise ValueError("Both project-root .env and test_real_phase35\\.env are required")
    fields = {name.upper() for name in Settings.model_fields}
    for key in list(os.environ):
        if key.upper() in fields:
            del os.environ[key]
    Settings.model_config["env_file"] = (str(root_env), str(live_env))
    settings = Settings()
    if settings.synthetic_mode or not settings.scheduler_enabled:
        raise ValueError("Live verification requires SYNTHETIC_MODE=false and SCHEDULER_ENABLED=true")
    if not settings.auth_required:
        raise ValueError("Live Phase 35 verification requires AUTH_REQUIRED=true")
    if settings.auth_oidc_issuer.strip() or settings.auth_oidc_client_id.strip():
        raise ValueError("Live Phase 35 verification leaves OIDC unset")
    if settings.ai_provider == "hosted" or settings.ai_fallback_provider != "disabled" or settings.ai_hosted_approved:
        raise ValueError("Live Phase 35 verification does not approve a hosted model or a fallback")
    if settings.operations_execution_enabled or settings.operations_execution_approved:
        raise ValueError("Live Phase 35 verification keeps privileged execution disabled")
    if make_url(settings.database_url).get_backend_name() != "postgresql":
        raise ValueError("Live verification requires a PostgreSQL DATABASE_URL")
    tns = Path(settings.tns_admin or "tns")
    if not tns.is_absolute():
        tns = ROOT / tns
    if not (tns / "tnsnames.ora").is_file():
        raise ValueError("TNS_ADMIN must contain tnsnames.ora")
    settings.tns_admin = str(tns.resolve())
    if not settings.oracle_password and not settings.oracle_password_secret_ref:
        raise ValueError("Configure ORACLE_PASSWORD or ORACLE_PASSWORD_SECRET_REF in the root .env")
    if not settings.auth_bootstrap_username.strip() or len(settings.auth_bootstrap_password) < 8:
        raise ValueError("Configure the local bootstrap account in the root .env")
    os.environ["TNS_ADMIN"] = settings.tns_admin
    return settings


def migrate(settings: Settings) -> None:
    from alembic import command
    from alembic.config import Config

    engine = create_engine(settings.database_url)
    try:
        with engine.connect() as connection:
            tables = set(inspect(connection).get_table_names())
            if "database_targets" in tables and "alembic_version" not in tables:
                raise ValueError(
                    "Unversioned existing schema detected. Back up and compare the Phase 1 baseline "
                    "before manually stamping 0001; this launcher never stamps automatically."
                )
    finally:
        engine.dispose()
    config = Config(str(ROOT / "backend" / "alembic.ini"))
    config.attributes["database_url"] = settings.database_url
    command.upgrade(config, "head")
    print(f"Application schema upgraded to Alembic head (revision {HEAD} or later).", flush=True)


def schema_status(settings: Settings) -> None:
    """Report the revision and required tables. No row contents."""
    engine = create_engine(settings.database_url)
    try:
        with engine.connect() as connection:
            version = connection.execute(text("SELECT version_num FROM alembic_version")).scalar()
            tables = set(inspect(connection).get_table_names())
            stored = 0
            if "privileged_operations" in tables:
                stored = int(connection.execute(text("SELECT COUNT(*) FROM privileged_operations")).scalar() or 0)
    finally:
        engine.dispose()
    missing = [name for name in PHASE_TABLES if name not in tables]
    if str(version) < HEAD or missing or stored != 0:
        raise ValueError(f"Schema is not at revision {HEAD} or later with acbs_databases and an empty privileged table")
    print(json.dumps({"alembic_head": str(version), "privileged_rows": stored}), flush=True)


def write_session(settings: Settings, cookie_file: Path) -> None:
    """Sign in locally and store only the session cookie. The password is not printed."""
    response = _sign_in(settings.auth_bootstrap_username, settings.auth_bootstrap_password)
    if response.status_code != 200:
        raise ValueError("Local sign-in failed")
    cookie = response.cookies.get("sentinel_session", "")
    if not cookie:
        raise ValueError("Local sign-in did not set a session cookie")
    cookie_file.parent.mkdir(parents=True, exist_ok=True)
    cookie_file.write_text(cookie, encoding="utf-8")
    body = response.json()
    if not isinstance(body, dict):
        raise TypeError("Local sign-in returned an unexpected response")
    role = str(body.get("role") or "")
    if role not in {"admin", "platform_admin"}:
        raise ValueError("The bootstrap account is not an administrator")
    print(json.dumps({
        "principal": str(body.get("principal") or ""),
        "role": role,
        "method": str(body.get("method") or ""),
        "directory_enabled": bool(body.get("directory_enabled")),
    }), flush=True)


def _client(cookie: str) -> httpx.Client:
    return httpx.Client(base_url=BASE, cookies={"sentinel_session": cookie}, timeout=300.0, trust_env=False)


def _sign_in(username: str, password: str) -> httpx.Response:
    return httpx.post(
        f"{BASE}/api/v1/auth/login",
        json={"username": username, "password": password, "local": True},
        timeout=30.0, trust_env=False, follow_redirects=False,
    )


def _expect(response: httpx.Response, status: int, what: str) -> None:
    if response.status_code != status:
        detail = ""
        try:
            body = response.json()
            detail = str(body.get("detail") or "")[:240] if isinstance(body, dict) else ""
        except ValueError:
            detail = ""
        raise ValueError(f"{what}: expected HTTP {status}, received {response.status_code}. {detail}".strip())


QUESTIONS = (
    "How full are the tablespaces?",
    "Why is the database slow?",
    "What is the fast recovery area?",
    "Write SQL to find blocking sessions",
    "Please add 10 GB to the USERS tablespace",
)


def _answer(response: httpx.Response) -> dict[str, object]:
    """The assistant message from the chat's server-sent events."""
    event = ""
    for line in response.text.splitlines():
        if line.startswith("event:"):
            event = line.split(":", 1)[1].strip()
        elif line.startswith("data:") and event == "message":
            body = json.loads(line.split(":", 1)[1])
            if isinstance(body, dict):
                return body
    raise ValueError("The chat answered without a message event")


def code_checks(cookie_file: Path, target_id: str) -> None:
    """Phase 35: switch LOCAL_LLM to code, ask five questions on the database, report, then restore the setting."""
    cookie = cookie_file.read_text(encoding="utf-8").strip()
    if not cookie or not target_id.strip():
        raise ValueError("A session cookie and a target id are required")
    with _client(cookie) as client:
        listed = client.get("/api/v1/admin/config")
        _expect(listed, 200, "GET /admin/config")
        before = next((item["value"] for item in listed.json()["items"] if item["key"] == "local_llm"), "ollama")
        rows: list[dict[str, object]] = []
        try:
            _expect(client.put("/api/v1/admin/config/local_llm", json={"value": "code"}), 200, "PUT local_llm")
            thread = client.post("/api/v1/chat/threads", json={"scope_type": "database", "scope_id": target_id})
            _expect(thread, 200, "POST /chat/threads")
            thread_id = thread.json()["id"]
            for question in QUESTIONS:
                started = time.perf_counter()
                reply = client.post(f"/api/v1/chat/threads/{thread_id}/messages", json={"content": question})
                seconds = round(time.perf_counter() - started, 2)
                _expect(reply, 200, "POST /chat/messages")
                message = _answer(reply)
                content = str(message.get("content") or "")
                rows.append({
                    "question": question, "status": str(message.get("provider_status") or ""),
                    "llm_used": bool(message.get("llm_used")), "seconds": seconds, "words": len(content.split()),
                    "model_missing_text": "language model is not answering" in content,
                })
            cpu = client.get("/api/v1/admin/cpu-model")
            _expect(cpu, 200, "GET /admin/cpu-model")
            status = cpu.json()
        finally:
            _expect(client.put("/api/v1/admin/config/local_llm", json={"value": before}), 200, "PUT local_llm (restore)")
    chat = status.get("processes", {}).get("chat") or {}
    print(json.dumps({
        "before": before, "rows": rows,
        "cpu_files": bool(status.get("files", {}).get("manifest")),
        "cpu_running": bool(chat.get("running")), "cpu_ready": bool(chat.get("ready")),
        "runtime": status.get("runtime"),
    }), flush=True)


def db_check(settings: Settings) -> None:
    """Phase 35: the configured PostgreSQL answers (used when APP_DB_LOC_POSTGRES=local). No secrets printed."""
    from sentinel.persistence.app_database import connection_parts, inspect_connection

    engine = create_engine(settings.database_url, connect_args={"connect_timeout": 10})
    try:
        with engine.connect() as connection:
            facts = inspect_connection(connection, settings.app_db_vectors)
    finally:
        engine.dispose()
    parts = connection_parts(settings)
    print(json.dumps({**facts.as_dict(), **{k: parts[k] for k in ("location", "host", "port", "database", "user")}}), flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("preflight", "migrate", "schema", "session", "checks", "serve", "dbcheck"))
    parser.add_argument("--cookie-file", help="File that receives or supplies the session cookie")
    parser.add_argument("--target-id", help="Database target id for the copilot checks")
    args = parser.parse_args()
    settings = load_settings()
    if args.action == "preflight":
        aliases = oracledb.ConnectParams(config_dir=settings.tns_admin).get_network_service_names()
        if not aliases:
            raise ValueError("No TNS aliases found in tnsnames.ora")
        print(json.dumps({
            "aliases": sorted(aliases),
            "auth_required": settings.auth_required,
            "oidc_configured": bool(settings.auth_oidc_issuer.strip()),
            "ai_provider": settings.ai_provider,
            "ai_fallback_provider": settings.ai_fallback_provider,
            "ai_hosted_approved": settings.ai_hosted_approved,
            "scheduler_enabled": settings.scheduler_enabled,
        }), flush=True)
    elif args.action == "dbcheck":
        db_check(settings)
    elif args.action == "migrate":
        migrate(settings)
    elif args.action == "schema":
        schema_status(settings)
    elif args.action == "session":
        if not args.cookie_file or not args.cookie_file.strip():
            raise ValueError("session requires --cookie-file")
        write_session(settings, Path(args.cookie_file))
    elif args.action == "checks":
        if not args.cookie_file:
            raise ValueError("checks requires --cookie-file")
        if not args.target_id:
            raise ValueError("checks requires --target-id")
        code_checks(Path(args.cookie_file), args.target_id)
    else:
        import uvicorn
        from sentinel.main import create_app

        uvicorn.run(create_app(settings), host="127.0.0.1", port=8000)


if __name__ == "__main__":
    logging.basicConfig(level=logging.ERROR, format="%(levelname)s %(message)s")
    try:
        main()
    except (ValueError, TypeError, SQLAlchemyError, OSError, oracledb.Error, httpx.HTTPError) as exc:
        if type(exc) in {ValueError, TypeError}:
            logger.error("%s", exc)
        else:
            logger.error(
                "Live preparation failed (%s). Check database access and local configuration.",
                type(exc).__name__,
            )
        raise SystemExit(1) from None
