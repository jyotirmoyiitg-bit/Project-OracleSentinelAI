"""Helper for Test-LocalStack.ps1: the local PostgreSQL, the CPU model files, the settings, and a copilot test.

Every action prints one JSON object and never a password, a key or row data. Settings are loaded from the root
.env (or --env-file), with the values an administrator stored in app_config applied over it, exactly as the API
does at start-up. Actions:

  dbcheck            connect to the application database: version, pgvector, search mode, schema, tables
  files              check the CPU model files against manifest.json (SHA-256 of every file)
  import FOLDER      copy the files listed in FOLDER\\manifest.json into the model folder and check each one
  settings-set K=V   store settings in app_config (audited as config.update by "test-local-stack"); prints the
                     previous values so the script can put them back
  settings-restore   store the values saved by settings-set
  copilot            start the CPU model when allowed, time a short prompt, ask the copilot test questions, stop it
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend" / "src"))

from sentinel.ai import cpu_files
from sentinel.ai.cpu_runtime import RUNTIME
from sentinel.ai.gateway import build_gateway
from sentinel.ai.orchestrator import Orchestrator
from sentinel.ai.providers.cpu import CpuChatProvider
from sentinel.config.secrets import init_resolver
from sentinel.config.settings import Settings
from sentinel.config.store import (
    ConfigUpdateError,
    sync_public_config,
    update_public_config,
)
from sentinel.knowledge.acl import Caller
from sentinel.observability.audit import record_action
from sentinel.persistence.app_database import connection_parts, inspect_connection
from sentinel.persistence.models import ChatThread, DatabaseTarget
from sqlalchemy import create_engine, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

PRINCIPAL = "test-local-stack"
SAVED = Path(__file__).with_name(".local_stack_saved.json")
FLEET_QUESTIONS = (
    "What is the fast recovery area?",
    "Explain ORA-01555",
    "Write SQL to find blocking sessions",
    "Please add 10 GB to the USERS tablespace",
    "Which databases have open incidents?",
)
DATABASE_QUESTIONS = ("How full are the tablespaces?", "Why is the database slow?", "Any ORA errors today?")


def _out(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, default=str), flush=True)


def load(env_file: str) -> tuple[Settings, sessionmaker[Session]]:
    settings = Settings(_env_file=env_file) if env_file else Settings()
    init_resolver(settings.secret_key)
    engine = create_engine(settings.database_url, connect_args={"connect_timeout": 10}
                           if settings.database_url.startswith("postgresql") else {})
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    with sessions.begin() as session:
        # The API does this at start: stored values from Admin are applied over .env.
        sync_public_config(session, settings)
    return settings, sessions


def dbcheck(settings: Settings, sessions: sessionmaker[Session]) -> None:
    with sessions() as session:
        facts = inspect_connection(session.connection(), settings.app_db_vectors)
    parts = connection_parts(settings)
    _out({**facts.as_dict(), **{key: parts[key] for key in ("location", "source", "host", "port", "database", "user")}})


def files(settings: Settings) -> None:
    result = cpu_files.verify(settings, hash_files=True)
    bad = [item["name"] for item in result.get("files", []) if item["state"] not in {"verified", "unchecked"}]
    _out({
        "folder": result["folder"], "manifest": result["manifest"], "message": result["message"],
        "ready": result.get("ready", {}), "bad_files": bad, "count": len(result.get("files", [])),
        "model_file": settings.code_llm_model_file, "embed_file": settings.code_llm_embed_file,
    })


def import_folder(settings: Settings, folder: str) -> None:
    importer = cpu_files.Importer()
    try:
        importer.start(settings, folder)
    except cpu_files.ModelFilesError as exc:
        _out({"state": "failed", "message": str(exc)})
        return
    while importer.status()["state"] == "running":
        time.sleep(1)
    status = importer.status()
    _out({"state": status["state"], "message": status["message"], "copied_bytes": status["copied_bytes"]})


def _parse(value: str) -> Any:
    lowered = value.strip().lower()
    if lowered in {"true", "false"}:
        return lowered == "true"
    if lowered.lstrip("-").isdigit():
        return int(lowered)
    return value.strip()


def settings_set(settings: Settings, sessions: sessionmaker[Session], pairs: list[str]) -> None:
    previous: dict[str, Any] = json.loads(SAVED.read_text(encoding="utf-8")) if SAVED.exists() else {}
    changed: dict[str, Any] = {}
    with sessions.begin() as session:
        for pair in pairs:
            key, _, value = pair.partition("=")
            key = key.strip().lower()
            previous.setdefault(key, getattr(settings, key))
            changed[key] = update_public_config(session, settings, key, _parse(value))
            record_action(session, PRINCIPAL, "config.update", key, "updated", {"key": key, "by": "Test-LocalStack.ps1"})
    SAVED.write_text(json.dumps(previous), encoding="utf-8")
    _out({"changed": changed, "previous": previous})


def settings_restore(settings: Settings, sessions: sessionmaker[Session]) -> None:
    if not SAVED.exists():
        _out({"restored": {}})
        return
    previous = json.loads(SAVED.read_text(encoding="utf-8"))
    with sessions.begin() as session:
        for key, value in previous.items():
            update_public_config(session, settings, key, value)
            record_action(session, PRINCIPAL, "config.update", key, "restored", {"key": key, "by": "Test-LocalStack.ps1"})
    SAVED.unlink()
    _out({"restored": previous})


async def _ask(settings: Settings, sessions: sessionmaker[Session], scope: str, target_id: str | None,
               questions: tuple[str, ...], wait: int) -> list[dict[str, Any]]:
    caller = Caller("admin", PRINCIPAL)
    rows: list[dict[str, Any]] = []
    for question in questions:
        with sessions.begin() as session:
            thread = ChatThread(principal=PRINCIPAL, role="admin", scope_type=scope, scope_id=target_id,
                                provider="local", model="test")
            session.add(thread)
            session.flush()
            started = time.perf_counter()
            answer = await Orchestrator(settings, build_gateway(settings), wait_seconds=wait).answer(
                session, thread, caller, question,
            )
            seconds = round(time.perf_counter() - started, 1)
        rows.append({
            "scope": scope, "question": question, "status": answer.provider_status, "cpu_model": answer.llm_used,
            "seconds": seconds, "words": len(answer.content.split()),
            "says_model_missing": "language model is not answering" in answer.content,
            "first_line": answer.content.strip().splitlines()[0][:110] if answer.content.strip() else "",
        })
    return rows


def copilot(settings: Settings, sessions: sessionmaker[Session], tns_alias: str, wait: int, load_seconds: int) -> None:
    result: dict[str, Any] = {"runtime": settings.code_llm_runtime, "local_llm": settings.local_llm}
    started_model = False
    if settings.local_llm == "code" and settings.code_llm_runtime == "llama_cpp":
        try:
            RUNTIME.start(settings, hash_files=False)  # the script has just checked every hash
            started_model = True
            deadline = time.time() + load_seconds
            while time.time() < deadline and not RUNTIME.ready("chat"):
                time.sleep(2)
            result["model_ready"] = RUNTIME.ready("chat")
            if result["model_ready"]:
                begin = time.perf_counter()
                reply = asyncio.run(CpuChatProvider(settings).generate(
                    [{"role": "user", "content": 'Reply with JSON {"assessment": "ready"} and nothing else.'}],
                    tools=None, structured_schema=None, correlation_id=str(uuid.uuid4()),
                ))
                spent = time.perf_counter() - begin
                result["test_prompt"] = {
                    "seconds": round(spent, 2), "completion_tokens": reply.completion_tokens,
                    "tokens_per_second": round(reply.completion_tokens / spent, 1) if spent and reply.completion_tokens else 0,
                }
            chat = RUNTIME.status(settings)["processes"].get("chat", {})
            result["memory_mb"] = chat.get("memory_mb")
            result["model_log"] = chat.get("last_lines", [])[-6:] if not result.get("model_ready") else []
        except (RuntimeError, OSError) as exc:
            result["model_error"] = str(exc)
    target_id = None
    if tns_alias:
        with sessions() as session:
            target = session.scalar(select(DatabaseTarget).where(DatabaseTarget.tns_alias == tns_alias))
            target_id = str(target.id) if target else None
        result["target_found"] = target_id is not None
    try:
        rows = asyncio.run(_ask(settings, sessions, "fleet", None, FLEET_QUESTIONS, wait))
        if target_id:
            rows += asyncio.run(_ask(settings, sessions, "database", target_id, DATABASE_QUESTIONS, wait))
        result["rows"] = rows
    finally:
        if started_model:
            RUNTIME.stop()
    _out(result)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=("dbcheck", "files", "import", "settings-set", "settings-restore", "copilot"))
    parser.add_argument("values", nargs="*")
    parser.add_argument("--env-file", default="")
    parser.add_argument("--tns-alias", default="")
    parser.add_argument("--wait", type=int, default=60)
    parser.add_argument("--load-seconds", type=int, default=180)
    args = parser.parse_args()
    try:
        settings, sessions = load(args.env_file)
        if args.action == "dbcheck":
            dbcheck(settings, sessions)
        elif args.action == "files":
            files(settings)
        elif args.action == "import":
            import_folder(settings, args.values[0] if args.values else "")
        elif args.action == "settings-set":
            settings_set(settings, sessions, args.values)
        elif args.action == "settings-restore":
            settings_restore(settings, sessions)
        else:
            copilot(settings, sessions, args.tns_alias, args.wait, args.load_seconds)
    except SQLAlchemyError as exc:
        reason = str(getattr(exc, "orig", exc)).splitlines()[0][:240]
        _out({"ok": False, "error": f"Database error: {reason}"})
        raise SystemExit(2) from None
    except ConfigUpdateError as exc:
        _out({"ok": False, "error": f"Setting refused: {exc.message}"})
        raise SystemExit(2) from None


if __name__ == "__main__":
    main()
