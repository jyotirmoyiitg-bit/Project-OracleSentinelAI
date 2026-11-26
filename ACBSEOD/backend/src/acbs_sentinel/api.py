"""HTTP API. Paths are under /api/v1/databases so they can move into Oracle Sentinel unchanged."""

from collections.abc import Iterator
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from acbs_sentinel import errorlog, exports, licensing, queries, service
from acbs_sentinel.licensing import licensed
from acbs_sentinel.oracle import Gateway, ReadingError
from acbs_sentinel.settings import Settings
from acbs_sentinel.store import RegisteredDatabase, Store, find_by_alias, record, utcnow

router = APIRouter(prefix="/api/v1")

ENVIRONMENTS = ("dev", "test", "staging", "production")


def get_session(request: Request) -> Iterator[Session]:
    store: Store = request.app.state.store
    yield from store.session()


def get_gateway(request: Request) -> Gateway:
    return request.app.state.gateway


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


SessionDep = Annotated[Session, Depends(get_session)]
GatewayDep = Annotated[Gateway, Depends(get_gateway)]
SettingsDep = Annotated[Settings, Depends(get_app_settings)]


class AliasBody(BaseModel):
    tns_alias: str = Field(min_length=1, max_length=255)


class RegistrationBody(AliasBody):
    display_name: str = Field(min_length=1, max_length=255)
    environment: str = "dev"
    owner: str = Field(default="", max_length=255)


def database_payload(row: RegisteredDatabase) -> dict[str, Any]:
    return {
        "id": row.id,
        "display_name": row.display_name,
        "tns_alias": row.tns_alias,
        "environment": row.environment,
        "owner": row.owner,
        "created_at": row.created_at.isoformat(),
        "checked_at": row.checked_at.isoformat() if row.checked_at else None,
        "monitor_status": row.monitor_status,
        "monitor_message": row.monitor_message,
        "acbs_status": row.acbs_status,
        "acbs_message": row.acbs_message,
        "db_name": row.db_name,
        "container": row.container,
        "instance_name": row.instance_name,
        "version": row.version,
        "open_mode": row.open_mode,
        "error_log_path": row.error_log_path,
    }


def configured_aliases(gateway: Gateway) -> list[str]:
    try:
        return gateway.aliases()
    except ReadingError as exc:
        raise HTTPException(503, str(exc)) from exc
    except Exception as exc:  # a tnsnames.ora that cannot be parsed
        raise HTTPException(503, "Could not read tnsnames.ora; check TNS_ADMIN in ACBSEOD/.env") from exc


def canonical_alias(gateway: Gateway, alias: str) -> str:
    wanted = alias.strip().casefold()
    for name in configured_aliases(gateway):
        if name.casefold() == wanted:
            return name
    raise HTTPException(422, "Choose an alias from the backend's tnsnames.ora")


def find(session: Session, database_id: str) -> RegisteredDatabase:
    row = session.get(RegisteredDatabase, database_id)
    if row is None:
        raise HTTPException(404, "Database not registered")
    return row


def apply_check(row: RegisteredDatabase, check: service.ConnectionCheck) -> None:
    row.checked_at = utcnow()
    row.monitor_status, row.monitor_message = check.monitor.status, check.monitor.message[:1000]
    row.acbs_status, row.acbs_message = check.acbs.status, check.acbs.message[:1000]
    if check.identity:
        row.db_name = check.identity["db_name"][:64]
        row.container = check.identity["container"][:128]
        row.instance_name = check.identity["instance_name"][:64]
        row.version = check.identity["version"][:64]
        row.open_mode = check.identity["open_mode"][:32]


@router.get("/health")
def health(settings: SettingsDep) -> dict[str, Any]:
    return {
        "status": "ok",
        "app": settings.app_name,
        "version": settings.app_version,
        "synthetic": settings.synthetic_mode,
        "accounts": {"monitor": settings.oracle_username, "acbs": settings.acbs_username},
        "error_log": {"roots": errorlog.parse_roots(settings.error_log_roots), "read_mb": settings.error_log_read_mb},
    }


class LicenseKeyBody(BaseModel):
    key: str = Field(min_length=10, max_length=8192)


@router.get("/license")
def license_status(request: Request) -> dict[str, Any]:
    """What the key allows. Open like health, so the portal can show the License page when nothing else works."""
    return licensing.payload(request)


@router.put("/license")
def install_license(body: LicenseKeyBody, request: Request, session: SessionDep) -> dict[str, Any]:
    source = request.app.state.license_source
    try:
        state = source.install(body.key)
    except PermissionError as exc:
        raise HTTPException(409, str(exc)) from exc
    record(session, "license.install", "", "ok" if state.valid else "refused",
           {"license_id": state.license_id, "status": state.status, "edition": state.edition, "expires": state.expires or None})
    session.commit()
    if not state.valid:
        raise HTTPException(422, state.message)
    return licensing.payload(request)


@router.get("/databases", dependencies=[licensed()])
def list_databases(session: SessionDep) -> dict[str, Any]:
    rows = session.scalars(select(RegisteredDatabase).order_by(RegisteredDatabase.display_name)).all()
    return {"items": [database_payload(row) for row in rows], "total": len(rows)}


@router.get("/databases/tns-aliases", dependencies=[licensed()])
def tns_aliases(session: SessionDep, gateway: GatewayDep) -> dict[str, Any]:
    registered = {row.tns_alias.casefold() for row in session.scalars(select(RegisteredDatabase))}
    names = configured_aliases(gateway)
    return {"items": [{"name": name, "registered": name.casefold() in registered} for name in names]}


@router.post("/databases/test-connection", dependencies=[licensed()])
def test_connection(body: AliasBody, session: SessionDep, gateway: GatewayDep, settings: SettingsDep) -> dict[str, Any]:
    alias = canonical_alias(gateway, body.tns_alias)
    check = service.check_connection(gateway, alias, settings.oracle_username, settings.acbs_username)
    record(session, "database.test_connection", "", f"{check.monitor.status}/{check.acbs.status}", {"tns_alias": alias})
    session.commit()
    return check.as_dict()


@router.post("/databases", status_code=201, dependencies=[licensed()])
def register_database(body: RegistrationBody, session: SessionDep, gateway: GatewayDep, settings: SettingsDep) -> dict[str, Any]:
    if body.environment not in ENVIRONMENTS:
        raise HTTPException(422, f"Environment must be one of {', '.join(ENVIRONMENTS)}")
    alias = canonical_alias(gateway, body.tns_alias)
    if find_by_alias(session, alias) is not None:
        raise HTTPException(409, f"{alias} is already registered")
    check = service.check_connection(gateway, alias, settings.oracle_username, settings.acbs_username)
    if not check.can_register:
        record(session, "database.register", "", "refused", {"tns_alias": alias})
        session.commit()
        raise HTTPException(422, f"The monitoring account could not connect: {check.monitor.message}")
    row = RegisteredDatabase(
        display_name=body.display_name.strip(), tns_alias=alias, environment=body.environment, owner=body.owner.strip(),
    )
    apply_check(row, check)
    session.add(row)
    session.flush()
    record(session, "database.register", row.id, "created", {"tns_alias": alias, "acbs": check.acbs.status})
    session.commit()
    return database_payload(row)


@router.get("/databases/{database_id}", dependencies=[licensed()])
def get_database(database_id: str, session: SessionDep) -> dict[str, Any]:
    return database_payload(find(session, database_id))


@router.post("/databases/{database_id}/check", dependencies=[licensed()])
def recheck_database(database_id: str, session: SessionDep, gateway: GatewayDep, settings: SettingsDep) -> dict[str, Any]:
    row = find(session, database_id)
    check = service.check_connection(gateway, row.tns_alias, settings.oracle_username, settings.acbs_username)
    apply_check(row, check)
    record(session, "database.check", row.id, f"{check.monitor.status}/{check.acbs.status}")
    session.commit()
    return {"database": database_payload(row), "check": check.as_dict()}


@router.delete("/databases/{database_id}", status_code=204, dependencies=[licensed()])
def delete_database(database_id: str, session: SessionDep) -> Response:
    row = find(session, database_id)
    record(session, "database.delete", row.id, "deleted", {"tns_alias": row.tns_alias})
    session.delete(row)
    session.commit()
    return Response(status_code=204)


def _reading(session: Session, row: RegisteredDatabase, action: str, run: Any, detail: dict[str, object]) -> dict[str, Any]:
    try:
        result = run()
    except ReadingError as exc:
        record(session, action, row.id, "failed", detail)
        session.commit()
        raise HTTPException(502, f"ACBSUSER could not read {row.display_name}: {exc}") from exc
    record(session, action, row.id, "read", {**detail, "rows": result["total"]})
    session.commit()
    return {**result, "database_id": row.id}


@router.get("/databases/{database_id}/acbs/batches", dependencies=[licensed("eod_batches")])
def acbs_batches(database_id: str, session: SessionDep, gateway: GatewayDep) -> dict[str, Any]:
    row = find(session, database_id)
    return _reading(session, row, "acbs.list_batches", lambda: service.list_batches(gateway, row.tns_alias), {})


@router.get("/databases/{database_id}/acbs/run-dates", dependencies=[licensed("eod_batches")])
def acbs_run_dates(
    database_id: str, session: SessionDep, gateway: GatewayDep, batch: Annotated[str, Query(min_length=1, max_length=80)],
) -> dict[str, Any]:
    row = find(session, database_id)
    try:
        name = queries.clean_batch_name(batch)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return _reading(session, row, "acbs.list_run_dates", lambda: service.list_run_dates(gateway, row.tns_alias, name), {"batch": name})


@router.get("/databases/{database_id}/acbs/eod-run-history", dependencies=[licensed("eod_batches")])
def acbs_eod_run_history(
    database_id: str,
    session: SessionDep,
    gateway: GatewayDep,
    batch: Annotated[str, Query(min_length=1, max_length=80)],
    run_date: Annotated[str, Query(min_length=1, max_length=20)],
) -> dict[str, Any]:
    row = find(session, database_id)
    try:
        name = queries.clean_batch_name(batch)
        day = queries.clean_run_date(run_date)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return _reading(
        session, row, "acbs.eod_run_history",
        lambda: service.eod_run_history(gateway, row.tns_alias, name, day), {"batch": name, "run_date": day},
    )


@router.get("/databases/{database_id}/acbs/eod-run-history/export", dependencies=[licensed("eod_batches"), licensed("exports")])
def acbs_eod_run_history_export(
    database_id: str,
    session: SessionDep,
    gateway: GatewayDep,
    batch: Annotated[str, Query(min_length=1, max_length=80)],
    run_date: Annotated[str, Query(min_length=1, max_length=20)],
    format: Annotated[str, Query(pattern="^(csv|xlsx|pdf)$")] = "csv",
    sort: Annotated[str, Query(pattern="^(seq|duration)$")] = "seq",
    direction: Annotated[str, Query(pattern="^(asc|desc)$")] = "asc",
) -> Response:
    """The whole grid of one EOD run, read again, in the order the page shows."""
    row = find(session, database_id)
    try:
        name = queries.clean_batch_name(batch)
        day = queries.clean_run_date(run_date)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    result = _reading(
        session, row, "acbs.eod_run_history_export",
        lambda: service.eod_run_history(gateway, row.tns_alias, name, day), {"batch": name, "run_date": day, "format": format},
    )
    steps = exports.sort_steps(result["steps"], sort, direction)
    longest = max(steps, key=lambda step: exports.duration_seconds(step["duration"]) or -1, default=None)
    order = "run order" if sort == "seq" and direction == "asc" else (
        "last step first" if sort == "seq" else "longest first" if direction == "desc" else "shortest first")
    summary = [
        ("Database", row.display_name if row.display_name.casefold() == row.tns_alias.casefold() else f"{row.display_name} ({row.tns_alias})"),
        ("Steps", str(result["total"])),
        ("Started", result["first_started"] or "—"),
        ("Ended", result["last_ended"] or "—"),
        ("Start to end", result["span"] or "—"),
        ("Elapsed", str(result["elapsed"] or "—")),
        ("Longest step", f"{longest['duration']} · {longest['stepname'] or ''}".strip(" ·") if longest and longest["duration"] else "—"),
        ("Order", order),
        ("Read (UTC)", result["read_at"].replace("T", " ")),
    ]
    content_type, extension = exports.FORMATS[format]
    body = exports.build(format, steps, "List EOD Run History", f"{name} on {day}", summary)
    filename = exports.file_name(name, day, extension)
    return Response(body, media_type=content_type, headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/databases/{database_id}/acbs/current-eod", dependencies=[licensed("eod_batches")])
def acbs_current_eod(
    database_id: str, session: SessionDep, gateway: GatewayDep, batch: Annotated[str, Query(min_length=1, max_length=80)],
) -> dict[str, Any]:
    """Query03 for today's run of the batch, with today taken from the database clock."""
    row = find(session, database_id)
    try:
        name = queries.clean_batch_name(batch)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return _reading(session, row, "acbs.current_eod", lambda: service.current_eod(gateway, row.tns_alias, name), {"batch": name})


# The LANSA error log on the app server


class ErrorLogBody(BaseModel):
    path: str = Field(default="", max_length=errorlog.PATH_CAP)


STEP_KEY = r"^[\x20-\x7E]{0,40}$"


def _log_path(settings: Settings, row: RegisteredDatabase) -> str:
    if not row.error_log_path:
        raise HTTPException(409, "No error log is set for this database. Set its path on the Connection page")
    try:
        # The allowed folders may have changed in .env since the path was saved.
        return errorlog.clean_path(row.error_log_path, errorlog.parse_roots(settings.error_log_roots))
    except ValueError as exc:
        raise HTTPException(409, f"The saved error log path is no longer allowed: {exc}") from exc


def _tail(session: Session, row: RegisteredDatabase, settings: Settings, path: str, action: str, detail: dict[str, object]) -> errorlog.Tail:
    try:
        return errorlog.read_tail(path, settings.error_log_read_mb * 1024 * 1024)
    except errorlog.ErrorLogError as exc:
        record(session, action, row.id, "failed", {**detail, "path": path})
        session.commit()
        raise HTTPException(502, str(exc)) from exc


@router.put("/databases/{database_id}/error-log", dependencies=[licensed("error_log")])
def set_error_log(database_id: str, body: ErrorLogBody, session: SessionDep, settings: SettingsDep) -> dict[str, Any]:
    """Saves the error log path. It must be a .log file under a folder in ERROR_LOG_ROOTS. Empty clears it."""
    row = find(session, database_id)
    try:
        path = errorlog.clean_path(body.path, errorlog.parse_roots(settings.error_log_roots))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    row.error_log_path = path
    record(session, "error_log.set", row.id, "cleared" if not path else "saved", {"path": path})
    session.commit()
    return database_payload(row)


@router.post("/databases/{database_id}/error-log/test", dependencies=[licensed("error_log")])
def test_error_log(database_id: str, session: SessionDep, settings: SettingsDep) -> dict[str, Any]:
    """Reads the end of the saved log once: size, last change, and the entries it can tell apart."""
    row = find(session, database_id)
    path = _log_path(settings, row)
    tail = _tail(session, row, settings, path, "error_log.test", {})
    result = errorlog.describe_file(tail, path, settings.error_log_date_order)
    record(session, "error_log.test", row.id, "read", {"path": path, "entries": result["entries_read"]})
    session.commit()
    return {**result, "read_at": datetime.now().isoformat(sep=" ", timespec="seconds")}


@router.get("/databases/{database_id}/acbs/step-error-log", dependencies=[licensed("error_log")])
def step_error_log(
    database_id: str,
    session: SessionDep,
    gateway: GatewayDep,
    settings: SettingsDep,
    batch: Annotated[str, Query(min_length=1, max_length=80)],
    run_date: Annotated[str, Query(min_length=1, max_length=20)],
    seq: Annotated[str, Query(max_length=40, pattern=STEP_KEY)],
    step: Annotated[str, Query(max_length=40, pattern=STEP_KEY)] = "",
    margin: Annotated[int, Query(ge=0, le=240)] = 5,
    scope: Annotated[str, Query(pattern="^(step|day)$")] = "step",
) -> dict[str, Any]:
    """The error log entries written while one step of a run ran. The step and its times are read again with Query03."""
    row = find(session, database_id)
    try:
        name = queries.clean_batch_name(batch)
        day = queries.clean_run_date(run_date)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    path = _log_path(settings, row)
    detail: dict[str, object] = {"batch": name, "run_date": day, "seq": seq, "step": step, "scope": scope}
    run = _reading(session, row, "acbs.eod_run_history", lambda: service.eod_run_history(gateway, row.tns_alias, name, day), detail)
    found = next((item for item in run["steps"] if str(item["seq"] or "") == seq and (not step or str(item["step"] or "") == step)), None)
    if found is None:
        raise HTTPException(404, f"Step {seq} is not in the run of {name} on {day}")
    tail = _tail(session, row, settings, path, "error_log.step", detail)
    result = errorlog.entries_for_step(
        tail, found, margin, settings.error_log_date_order,
        following=errorlog.next_start(found, run["steps"]), whole_day=scope == "day",
    )
    record(session, "error_log.step", row.id, "read", {**detail, "path": path, "entries": result["total"]})
    session.commit()
    return {
        **result,
        "batch": name,
        "run_date": day,
        "step": found,
        "log": {
            "path": path, "size": tail.size, "modified": tail.modified.isoformat(sep=" ", timespec="seconds"),
            "whole_file": tail.start == 0, "bytes_read": tail.size - tail.start, "encoding": tail.encoding,
        },
        "read_at": datetime.now().isoformat(sep=" ", timespec="seconds"),
    }
