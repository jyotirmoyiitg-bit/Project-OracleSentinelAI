"""Helper for Start-NoLlmRun.ps1: prepares a run of Oracle Sentinel without any language model.

Every action prints one JSON object and never a password, a key or row data. Actions:

  env-status         facts about the .env file (true/false and names only, never values of secrets)
  env-write K=V ...  set keys in .env only where they differ (one backup .env.bak-<time> when anything changes).
                     --new-secret-key writes a fresh Fernet SECRET_KEY (refused when encrypted values exist).
                     The admin password, when given, arrives in the SENTINEL_ADMIN_PASSWORD environment variable.
  prepare            connect to the application database, bring the schema to head, store the .env values of the
                     --align keys in app_config (stored values win over .env at start-up), check the bootstrap
                     administrator, and report the settings the API will use
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND / "src"))

from cryptography.fernet import Fernet
from sentinel.auth.passwords import hash_password, verify_password
from sentinel.config import env_file
from sentinel.config.secrets import init_resolver
from sentinel.config.settings import Settings
from sentinel.config.store import sync_public_config
from sentinel.observability.audit import record_action
from sentinel.persistence.app_database import connection_parts, inspect_connection
from sentinel.persistence.models import AppConfig, OperatorAccount
from sqlalchemy import create_engine, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker

PRINCIPAL = "start-no-llm-run"
PLACEHOLDER_KEYS = {"", "change-me-in-production", "change-me"}
# Settings whose values from .env are written into app_config, so that a value stored earlier cannot win.
ALIGNABLE = frozenset({
    "ai_enabled", "ai_provider", "local_llm", "code_llm_runtime", "code_llm_autostart", "scheduler_enabled",
    "auth_required", "auth_bootstrap_username", "auth_bootstrap_role", "synthetic_mode",
})
REPORTED = (
    "ai_enabled", "ai_provider", "local_llm", "code_llm_runtime", "code_llm_autostart", "scheduler_enabled",
    "auth_required", "auth_bootstrap_username", "synthetic_mode", "agents_enabled",
)


def _out(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, default=str), flush=True)


def _value(key: str, path: Path) -> str:
    return env_file.read_env_value(key, path) or ""


def _fernet_ok(key: str) -> bool:
    try:
        Fernet(key.encode("ascii"))
    except (ValueError, TypeError):
        return False
    return True


def _encrypted_keys(path: Path) -> list[str]:
    if not path.exists():
        return []
    names: list[str] = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        key, sep, value = line.partition("=")
        if sep and not key.strip().startswith("#") and value.strip().strip("\"'").startswith("gAAAAA"):
            names.append(key.strip())
    return names


def env_status(path: Path) -> None:
    secret = _value("SECRET_KEY", path)
    tns_admin = _value("TNS_ADMIN", path) or "./tns"
    tns_dir = Path(tns_admin) if Path(tns_admin).is_absolute() else ROOT / tns_admin
    _out({
        "exists": path.exists(),
        "secret_key_placeholder": secret in PLACEHOLDER_KEYS,
        "secret_key_valid": _fernet_ok(secret),
        "encrypted_keys": _encrypted_keys(path),
        "admin_user": _value("AUTH_BOOTSTRAP_USERNAME", path),
        "admin_password_ok": len(_value("AUTH_BOOTSTRAP_PASSWORD", path)) >= 8,
        "synthetic_mode": _value("SYNTHETIC_MODE", path).lower() == "true",
        "oracle_password_set": bool(_value("ORACLE_PASSWORD", path) or _value("ORACLE_PASSWORD_SECRET_REF", path)),
        "tns_admin": str(tns_dir),
        "tnsnames_exists": (tns_dir / "tnsnames.ora").exists(),
        "app_db_loc_postgres": _value("APP_DB_LOC_POSTGRES", path) or "docker",
        "app_db_host_set": bool(_value("APP_DB_HOST", path)),
    })


def env_write(path: Path, pairs: list[str], new_secret_key: bool) -> None:
    updates: dict[str, str] = {}
    for pair in pairs:
        key, _, value = pair.partition("=")
        key = key.strip().upper()
        if key in {"SECRET_KEY", "AUTH_BOOTSTRAP_PASSWORD"} or "PASSWORD" in key:
            raise SystemExit(f"{key} cannot be given on the command line.")
        if _value(key, path) != value.strip():
            updates[key] = value.strip()
    admin_password = os.environ.get("SENTINEL_ADMIN_PASSWORD", "")
    if admin_password and _value("AUTH_BOOTSTRAP_PASSWORD", path) != admin_password:
        updates["AUTH_BOOTSTRAP_PASSWORD"] = admin_password
    if new_secret_key:
        encrypted = _encrypted_keys(path)
        if encrypted:
            raise SystemExit(
                "SECRET_KEY is not changed: these values are encrypted with the current key and would become "
                f"unreadable: {', '.join(encrypted)}.",
            )
        updates["SECRET_KEY"] = Fernet.generate_key().decode("ascii")
    backup = env_file.update_env_file(updates, path) if updates else None
    _out({"changed": sorted(updates), "backup": backup.name if backup else ""})


def _migrate(url: str, vectors: str) -> None:
    from alembic import command
    from alembic.config import Config

    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "alembic"))
    config.attributes["database_url"] = url
    config.attributes["app_db_vectors"] = vectors
    command.upgrade(config, "head")


def prepare(path: Path, align: list[str], reset_admin_password: bool) -> None:
    unknown = sorted(set(align) - ALIGNABLE)
    if unknown:
        raise SystemExit(f"Not alignable: {', '.join(unknown)}")
    target = Settings(_env_file=str(path))  # what .env asks for
    init_resolver(target.secret_key)
    engine = create_engine(target.database_url, connect_args={"connect_timeout": 10}
                           if target.database_url.startswith("postgresql") else {})
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    result: dict[str, Any] = {"ok": True}
    try:
        parts = connection_parts(target)
        result["database"] = {key: parts[key] for key in ("location", "source", "host", "port", "database", "user")}
        with sessions() as session:
            facts = inspect_connection(session.connection(), target.app_db_vectors).as_dict()
        result["migrated"] = False
        if facts.get("schema_version") != facts.get("schema_head"):
            _migrate(target.database_url, target.app_db_vectors)
            result["migrated"] = True
            with sessions() as session:
                facts = inspect_connection(session.connection(), target.app_db_vectors).as_dict()
        result["facts"] = facts

        aligned: dict[str, dict[str, Any]] = {}
        with sessions.begin() as session:
            sync_public_config(session, Settings(_env_file=str(path)))  # inserts rows that are still missing
            for key in align:
                wanted = getattr(target, key)
                row = session.get(AppConfig, key)
                if row is not None and row.value != wanted:
                    aligned[key] = {"was": row.value, "now": wanted}
                    row.value = wanted
                    record_action(session, PRINCIPAL, "config.update", key, "updated",
                                  {"key": key, "by": "Start-NoLlmRun.ps1"})
        result["aligned"] = aligned

        effective = Settings(_env_file=str(path))
        with sessions.begin() as session:
            sync_public_config(session, effective)  # exactly what the API does at start-up
            result["effective"] = {key: getattr(effective, key, None) for key in REPORTED}
            result["no_model"] = (not effective.ai_enabled) or effective.ai_provider == "disabled" or (
                effective.ai_provider == "local" and effective.local_llm == "code"
                and effective.code_llm_runtime == "none"
            )

            username = effective.auth_bootstrap_username.strip().lower()
            admin: dict[str, Any] = {"username": username, "exists": False}
            if username:
                account = session.scalar(select(OperatorAccount).where(OperatorAccount.username == username))
                if account is not None:
                    admin.update(exists=True, role=account.role, enabled=account.enabled)
                    password = target.auth_bootstrap_password
                    admin["password_matches"] = bool(password) and verify_password(password, account.password_hash)
                    if reset_admin_password and password and not admin["password_matches"]:
                        account.password_hash = hash_password(password, effective.auth_password_iterations)
                        account.enabled = True
                        admin.update(password_reset=True, password_matches=True, enabled=True)
                        record_action(session, PRINCIPAL, "auth.password_reset", username, "updated",
                                      {"by": "Start-NoLlmRun.ps1"})
            result["admin"] = admin
    except SQLAlchemyError as exc:
        reason = str(getattr(exc, "orig", exc)).splitlines()[0][:240]
        _out({"ok": False, "error": f"Database error: {reason}"})
        raise SystemExit(2) from None
    finally:
        engine.dispose()
    _out(result)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=("env-status", "env-write", "prepare"))
    parser.add_argument("values", nargs="*")
    parser.add_argument("--env-file", default="")
    parser.add_argument("--new-secret-key", action="store_true")
    parser.add_argument("--align", nargs="*", default=[])
    parser.add_argument("--reset-admin-password", action="store_true")
    args = parser.parse_args()
    path = Path(args.env_file) if args.env_file else env_file.ROOT_ENV
    if args.action == "env-status":
        env_status(path)
    elif args.action == "env-write":
        env_write(path, args.values, args.new_secret_key)
    else:
        prepare(path, args.align, args.reset_admin_password)


if __name__ == "__main__":
    main()
