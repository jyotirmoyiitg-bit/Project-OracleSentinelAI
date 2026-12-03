"""Private runtime helper for Verify_Phase31_Real.ps1. Never prints credentials, batch data, or file paths.

Based on the Phase 28 helper: preflight, migrate, schema, session and serve are the same. The checks are the ACBS EOD
tab's, run against the live API and one real database, as GSYSTEM, read only.
"""

import argparse
import json
import logging
import os
import secrets
from pathlib import Path

import httpx
import oracledb
from sentinel.config.settings import Settings
from sentinel.persistence.models import OperatorAccount
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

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
OPERATOR_USERNAME = "phase31-operator"
GRANT_SCRIPT = "scripts\\oracle\\05_grant_acbs_gsystem.sql"


def load_settings() -> Settings:
    """Load root credentials plus Phase 31 live overrides, not inherited synthetic settings."""
    root_env, live_env = ROOT / ".env", Path(__file__).with_name(".env")
    if not root_env.is_file() or not live_env.is_file():
        raise ValueError("Both project-root .env and test_real_phase31\\.env are required")
    fields = {name.upper() for name in Settings.model_fields}
    for key in list(os.environ):
        if key.upper() in fields:
            del os.environ[key]
    Settings.model_config["env_file"] = (str(root_env), str(live_env))
    settings = Settings()
    if settings.synthetic_mode or not settings.scheduler_enabled:
        raise ValueError("Live verification requires SYNTHETIC_MODE=false and SCHEDULER_ENABLED=true")
    if not settings.auth_required:
        raise ValueError("Live Phase 31 verification requires AUTH_REQUIRED=true")
    if settings.auth_oidc_issuer.strip() or settings.auth_oidc_client_id.strip():
        raise ValueError("Live Phase 31 verification leaves OIDC unset")
    if settings.ai_provider == "hosted" or settings.ai_fallback_provider != "disabled" or settings.ai_hosted_approved:
        raise ValueError("Live Phase 31 verification does not approve a hosted model or a fallback")
    if settings.operations_execution_enabled or settings.operations_execution_approved:
        raise ValueError("Live Phase 31 verification keeps privileged execution disabled")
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


def _remove_operator(settings: Settings) -> None:
    """Remove the temporary operator account. Audit rows are kept."""
    engine = create_engine(settings.database_url)
    try:
        with Session(engine) as session:
            account = session.scalar(select(OperatorAccount).where(OperatorAccount.username == OPERATOR_USERNAME))
            if account is not None:
                session.delete(account)
                session.commit()
    finally:
        engine.dispose()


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


def acbs_checks(settings: Settings, cookie_file: Path, target_id: str, batch: str) -> None:
    """Confirm the ACBS EOD tab against the running API and the real database. Prints states and counts only."""
    cookie = cookie_file.read_text(encoding="utf-8").strip()
    if not cookie or not target_id.strip():
        raise ValueError("checks requires a session cookie and a target id")
    _remove_operator(settings)
    password = secrets.token_urlsafe(18) + "a1"
    result: dict[str, object] = {}
    base = f"/api/v1/databases/{target_id}/acbs"
    with _client(cookie) as admin:
        checked = admin.post(f"{base}/check")
        _expect(checked, 200, "Checking the database for ACBS")
        status = checked.json()
        result["status"] = status.get("status")
        result["version"] = status.get("version") or ""
        result["missing_tables"] = status.get("missing_tables") or []
        if status.get("check_error"):
            raise ValueError(f"The ACBS check could not read the database: {status['check_error']}")
        if status.get("status") == "no_access":
            raise ValueError(f"The BSDTADLS schema is there but GSYSTEM cannot read it. Run {GRANT_SCRIPT} as SYSDBA, then run again.")
        if status.get("status") != "acbs":
            raise ValueError("This database does not host ACBS (no BSDTADLS schema, or no version in BSDTADLS.J_SYSPF)")
        if status.get("missing_tables"):
            raise ValueError(f"GSYSTEM cannot read BSDTADLS {', '.join(status['missing_tables'])}. Run {GRANT_SCRIPT} as SYSDBA.")
        if status.get("show_tab") is not True or status.get("detail") is not True:
            raise ValueError("An administrator was not shown the tab with details")

        listed = admin.get(f"{base}/batches")
        _expect(listed, 200, "Query01 batch list")
        names = [str(name) for name in listed.json().get("batches") or []]
        result["batches"] = len(names)
        if not names:
            raise ValueError("BSDTADLS.J_SYRB has no batch names")
        if batch and batch not in names:
            raise ValueError("The batch given with -Batch is not in the batch list")
        chosen = batch or next((name for name in names if "EOD" in name.upper()), names[0])
        result["batch_source"] = "given" if batch else "first name holding EOD"

        dates = admin.get(f"{base}/run-dates", params={"batch": chosen})
        _expect(dates, 200, "Query02 run dates")
        listing = dates.json()
        result["run_dates"] = int(listing.get("total") or 0)
        result["latest"] = listing.get("latest") or ""
        if listing.get("latest"):
            run = admin.get(f"{base}/eod-run-history", params={"batch": chosen, "run_date": listing["latest"]})
            _expect(run, 200, "Query03 steps of the latest run")
            body = run.json()
            result["steps"] = int(body.get("total") or 0)
            result["statuses"] = body.get("statuses") or {}
            export = admin.get(f"{base}/eod-run-history/export",
                               params={"batch": chosen, "run_date": listing["latest"], "format": "csv"})
            _expect(export, 200, "CSV download of the latest run")
            lines = export.content.decode("utf-8-sig").splitlines()
            if not lines or not lines[0].startswith("Seq") or len(lines) - 1 != result["steps"]:
                raise ValueError("The CSV download does not match the steps of the run")
            result["download"] = "csv"
        today = admin.get(f"{base}/current-eod", params={"batch": chosen})
        _expect(today, 200, "Current EOD")
        current = today.json()
        result["today"] = current.get("run_date") or ""
        result["today_steps"] = int(current.get("total") or 0)
        result["today_running"] = int(current.get("running") or 0)

        try:
            _expect(admin.post("/api/v1/admin/operators", json={
                "username": OPERATOR_USERNAME, "password": password, "role": "operator",
            }), 201, "Creating the temporary operator")
            signed = _sign_in(OPERATOR_USERNAME, password)
            _expect(signed, 200, "Operator sign-in")
            with _client(signed.cookies.get("sentinel_session") or "") as operator:
                seen = operator.get(base)
                _expect(seen, 200, "An operator reading the ACBS check")
                body = seen.json()
                log = body.get("error_log") or {}
                if body.get("detail") is not False or log.get("path") is not None or log.get("can_set") is not False:
                    raise ValueError("An operator was shown the error log path or allowed to set it")
                _expect(operator.get(f"{base}/batches"), 200, "An operator reading the batch list")
                _expect(operator.put(f"{base}/error-log", json={"path": ""}), 403, "An operator saving the error log path")
            result["operator"] = "reads_without_path"
        finally:
            _remove_operator(settings)
    result["restored"] = "yes"
    print(json.dumps(result), flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("preflight", "migrate", "schema", "session", "checks", "serve"))
    parser.add_argument("--cookie-file", help="File that receives or supplies the session cookie")
    parser.add_argument("--target-id", help="Database target id for the checks")
    parser.add_argument("--batch", default="", help="Batch to read; default the first name holding EOD")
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
    elif args.action == "migrate":
        migrate(settings)
    elif args.action == "schema":
        schema_status(settings)
    elif args.action == "session":
        if not args.cookie_file or not args.cookie_file.strip():
            raise ValueError("session requires --cookie-file")
        write_session(settings, Path(args.cookie_file))
    elif args.action == "checks":
        if not (args.cookie_file and args.target_id):
            raise ValueError("checks requires --cookie-file and --target-id")
        acbs_checks(settings, Path(args.cookie_file), args.target_id, args.batch.strip())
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
