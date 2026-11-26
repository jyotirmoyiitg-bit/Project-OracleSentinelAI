"""ACBS EOD (Phase 31): the ACBS batch and end-of-day pages of one database, as a database tab.

Everything is read as the monitoring account (GSYSTEM); no second Oracle account is used. A database shows the tab
only when GSYSTEM finds the BSDTADLS schema with the ACBS version in BSDTADLS.J_SYSPF. The check is stored and read
again after ACBS_DETECT_HOURS, or when someone chooses Check again.

Who sees what:
- Every signed-in role reads the four EOD options and downloads a run.
- Error log entries are open to every role. The share path, the operating system user, the job number and the
  whole entry as written are shown to an administrator only.
- Only a role with config.write saves the error log path or reads the file to test it.

The license must include ACBS Sentinel as well as Oracle Sentinel, so an Oracle-only key keeps the tab off.
"""

import uuid
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from sentinel.acbs import errorlog, exports, queries, service
from sentinel.acbs.reader import Reader, ReadingError, reader_for
from sentinel.api.v1.databases import find_target, runtime_settings
from sentinel.auth.rbac import PermissionDenied, has_permission, require
from sentinel.config.settings import Settings
from sentinel.knowledge.acl import Caller, caller_from_headers
from sentinel.licensing import acbs_licensed
from sentinel.observability.audit import record_action
from sentinel.persistence.models import AcbsDatabase, DatabaseTarget
from sentinel.persistence.session import get_session

router = APIRouter(prefix="/api/v1/databases", tags=["acbs"], dependencies=[acbs_licensed()])

_READ = "dashboard.read"
_DETAIL = "platform.read"
_MANAGE = "config.write"
STEP_KEY = r"^[\x20-\x7E]{0,40}$"
HIDDEN_FIELDS = {"OS User", "Job Number"}


def _caller(request: Request) -> Caller:
    existing = getattr(request.state, "caller", None)
    if isinstance(existing, Caller):
        return existing
    try:
        return caller_from_headers(request.headers.get("X-Sentinel-Role"), request.headers.get("X-Sentinel-Principal"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _allow(caller: Caller, permission: str = _READ) -> None:
    try:
        require(caller, permission)
    except PermissionDenied as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


def get_reader(request: Request, settings: Annotated[Settings, Depends(runtime_settings)]) -> Reader:
    """Tests set app.state.acbs_reader. Otherwise GSYSTEM through Oracle Sentinel's own connection settings."""
    reader = getattr(request.app.state, "acbs_reader", None)
    return reader if reader is not None else reader_for(settings)


CallerDep = Annotated[Caller, Depends(_caller)]
SessionDep = Annotated[Session, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(runtime_settings)]
ReaderDep = Annotated[Reader, Depends(get_reader)]
BatchQuery = Annotated[str, Query(min_length=1, max_length=80)]
RunDateQuery = Annotated[str, Query(min_length=1, max_length=20)]


class ErrorLogState(BaseModel):
    configured: bool
    path: str | None = None
    roots: list[str] | None = None
    can_set: bool
    changed_by: str | None = None


class AcbsStatus(BaseModel):
    database_id: str
    status: str  # acbs, no_access, not_acbs, or unknown (never checked, and the check failed)
    hosts_acbs: bool
    show_tab: bool
    message: str
    version: str = ""
    major_version: str = ""
    minor_version: str = ""
    service_pack: str = ""
    build_number: str = ""
    readable_tables: list[str] = []
    missing_tables: list[str] = []
    checked_at: datetime | None = None
    check_error: str | None = None
    error_log: ErrorLogState
    detail: bool


def _target(session: Session, target_id: str) -> DatabaseTarget:
    target = find_target(session, target_id)
    if not target.enabled or not (target.tns_alias or "").strip() or target.engine != "oracle":
        raise HTTPException(status_code=404, detail="Database target not found")
    return target


def _alias(target: DatabaseTarget) -> str:
    return (target.tns_alias or "").strip()


def _store(session: Session, target: DatabaseTarget, found: service.Detection) -> AcbsDatabase:
    row = session.get(AcbsDatabase, target.id)
    if row is None:
        row = AcbsDatabase(target_id=target.id, error_log_path="", error_log_changed_by="")
        session.add(row)
    row.status = found.status
    row.message = found.message[:2000]
    row.major_version, row.minor_version = found.major[:16], found.minor[:16]
    row.service_pack, row.build_number = found.service_pack[:16], found.build[:16]
    row.readable_tables = list(found.readable_tables)
    row.checked_at = service.now()
    return row


def _stale(row: AcbsDatabase, settings: Settings) -> bool:
    return service.now() - row.checked_at > timedelta(hours=settings.acbs_detect_hours)


def _detection(row: AcbsDatabase) -> service.Detection:
    return service.Detection(
        row.status, row.message, row.major_version, row.minor_version, row.service_pack, row.build_number,
        list(row.readable_tables or []),
    )


def _payload(target: DatabaseTarget, row: AcbsDatabase | None, caller: Caller, settings: Settings, check_error: str | None = None) -> AcbsStatus:
    detail = has_permission(caller.role, _DETAIL)
    can_set = has_permission(caller.role, _MANAGE)
    log = ErrorLogState(
        configured=bool(row and row.error_log_path),
        path=(row.error_log_path if row else "") if detail else None,
        roots=errorlog.parse_roots(settings.acbs_error_log_roots) if detail else None,
        can_set=can_set,
        changed_by=(row.error_log_changed_by or None) if row and detail else None,
    )
    if row is None:
        return AcbsStatus(
            database_id=str(target.id), status="unknown", hosts_acbs=False, show_tab=False,
            message="This database has not been checked for ACBS yet.", check_error=check_error, error_log=log, detail=detail,
        )
    found = _detection(row)
    return AcbsStatus(
        database_id=str(target.id), status=row.status, hosts_acbs=row.status == service.HOSTS_ACBS,
        # A database with the BSDTADLS schema shows the tab even before GSYSTEM is granted, so it can say which grant is missing.
        show_tab=row.status in (service.HOSTS_ACBS, service.NO_ACCESS),
        message=row.message, version=found.version, major_version=row.major_version, minor_version=row.minor_version,
        service_pack=row.service_pack, build_number=row.build_number, readable_tables=found.readable_tables,
        missing_tables=found.missing_tables, checked_at=row.checked_at, check_error=check_error, error_log=log, detail=detail,
    )


def _check(session: Session, target: DatabaseTarget, reader: Reader, caller: Caller, audited: bool) -> tuple[AcbsDatabase | None, str | None]:
    """Read the ACBS check again. A failed reading keeps the stored check and returns the Oracle message."""
    try:
        found = service.detect(reader, _alias(target))
    except ReadingError as exc:
        if audited:
            record_action(session, caller.principal, "acbs.check", str(target.id), "failed", {"error": str(exc)[:300]})
            session.commit()
        return session.get(AcbsDatabase, target.id), str(exc)
    row = _store(session, target, found)
    if audited:
        record_action(session, caller.principal, "acbs.check", str(target.id), found.status, {"version": found.version})
    session.commit()
    return row, None


def _host(session: Session, target: DatabaseTarget, reader: Reader, caller: Caller, settings: Settings) -> AcbsDatabase:
    """The stored check of a database that hosts ACBS, read first when it is missing or old."""
    row = session.get(AcbsDatabase, target.id)
    error = None
    if row is None or _stale(row, settings):
        row, error = _check(session, target, reader, caller, audited=False)
    if row is None:
        raise HTTPException(502, f"The ACBS check could not run: {error}")
    if row.status == service.NO_ACCESS:
        raise HTTPException(409, row.message)
    if row.status != service.HOSTS_ACBS:
        raise HTTPException(409, f"{target.display_name} does not host ACBS. {row.message}")
    return row


def _read(target: DatabaseTarget, run: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    try:
        result = run()
    except ReadingError as exc:
        raise HTTPException(502, f"GSYSTEM could not read ACBS on {target.display_name}: {exc}") from exc
    return result


def _batch(value: str) -> str:
    try:
        return queries.clean_batch_name(value)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


def _run_date(value: str) -> str:
    try:
        return queries.clean_run_date(value)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/{target_id}/acbs", response_model=AcbsStatus)
def acbs_status(target_id: str, caller: CallerDep, session: SessionDep, settings: SettingsDep, reader: ReaderDep) -> AcbsStatus:
    """Whether this database hosts ACBS. The stored check is used until it is ACBS_DETECT_HOURS old."""
    _allow(caller)
    target = _target(session, target_id)
    row = session.get(AcbsDatabase, target.id)
    error = None
    if row is None or _stale(row, settings):
        row, error = _check(session, target, reader, caller, audited=False)
    return _payload(target, row, caller, settings, error)


@router.post("/{target_id}/acbs/check", response_model=AcbsStatus)
def acbs_check(target_id: str, caller: CallerDep, session: SessionDep, settings: SettingsDep, reader: ReaderDep) -> AcbsStatus:
    """Check again now, for example after the BSDTADLS grants were run."""
    _allow(caller)
    target = _target(session, target_id)
    row, error = _check(session, target, reader, caller, audited=True)
    if row is None:
        raise HTTPException(502, f"The ACBS check could not run: {error}")
    return _payload(target, row, caller, settings, error)


@router.get("/{target_id}/acbs/batches", dependencies=[acbs_licensed("eod_batches")])
def acbs_batches(target_id: str, caller: CallerDep, session: SessionDep, settings: SettingsDep, reader: ReaderDep) -> dict[str, Any]:
    """1. List Batch Job History: Query01."""
    _allow(caller)
    target = _target(session, target_id)
    _host(session, target, reader, caller, settings)
    result = _read(target, lambda: service.list_batches(reader, _alias(target)))
    return {**result, "database_id": str(target.id)}


@router.get("/{target_id}/acbs/run-dates", dependencies=[acbs_licensed("eod_batches")])
def acbs_run_dates(
    target_id: str, batch: BatchQuery, caller: CallerDep, session: SessionDep, settings: SettingsDep, reader: ReaderDep,
) -> dict[str, Any]:
    """2. List Run Date History for Batches: Query02 for one batch."""
    _allow(caller)
    name = _batch(batch)
    target = _target(session, target_id)
    _host(session, target, reader, caller, settings)
    result = _read(target, lambda: service.list_run_dates(reader, _alias(target), name))
    return {**result, "database_id": str(target.id)}


@router.get("/{target_id}/acbs/eod-run-history", dependencies=[acbs_licensed("eod_batches")])
def acbs_eod_run_history(
    target_id: str, batch: BatchQuery, run_date: RunDateQuery,
    caller: CallerDep, session: SessionDep, settings: SettingsDep, reader: ReaderDep,
) -> dict[str, Any]:
    """3. List EOD Run History: Query03 for one batch and run date."""
    _allow(caller)
    name, day = _batch(batch), _run_date(run_date)
    target = _target(session, target_id)
    _host(session, target, reader, caller, settings)
    result = _read(target, lambda: service.eod_run_history(reader, _alias(target), name, day))
    return {**result, "database_id": str(target.id)}


@router.get("/{target_id}/acbs/eod-run-history/export", dependencies=[acbs_licensed("eod_batches"), acbs_licensed("exports")])
def acbs_eod_run_history_export(
    target_id: str,
    batch: BatchQuery,
    run_date: RunDateQuery,
    caller: CallerDep,
    session: SessionDep,
    settings: SettingsDep,
    reader: ReaderDep,
    format: Annotated[str, Query(pattern="^(csv|xlsx|pdf)$")] = "csv",
    sort: Annotated[str, Query(pattern="^(seq|duration)$")] = "seq",
    direction: Annotated[str, Query(pattern="^(asc|desc)$")] = "asc",
) -> Response:
    """The whole grid of one EOD run, read again, in the order the page shows."""
    _allow(caller)
    name, day = _batch(batch), _run_date(run_date)
    target = _target(session, target_id)
    _host(session, target, reader, caller, settings)
    result = _read(target, lambda: service.eod_run_history(reader, _alias(target), name, day))
    steps = exports.sort_steps(result["steps"], sort, direction)
    longest = max(steps, key=lambda step: exports.duration_seconds(step["duration"]) or -1, default=None)
    order = "run order" if sort == "seq" and direction == "asc" else (
        "last step first" if sort == "seq" else "longest first" if direction == "desc" else "shortest first")
    alias = _alias(target)
    summary = [
        ("Database", target.display_name if target.display_name.casefold() == alias.casefold() else f"{target.display_name} ({alias})"),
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
    record_action(session, caller.principal, "acbs.export", str(target.id), "success",
                  {"batch": name, "run_date": day, "format": format, "steps": result["total"]})
    session.commit()
    filename = exports.file_name(name, day, extension)
    return Response(body, media_type=content_type, headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/{target_id}/acbs/current-eod", dependencies=[acbs_licensed("eod_batches")])
def acbs_current_eod(
    target_id: str, batch: BatchQuery, caller: CallerDep, session: SessionDep, settings: SettingsDep, reader: ReaderDep,
) -> dict[str, Any]:
    """4. Current EOD: Query03 for today's run of the batch, with today taken from the database clock."""
    _allow(caller)
    name = _batch(batch)
    target = _target(session, target_id)
    _host(session, target, reader, caller, settings)
    result = _read(target, lambda: service.current_eod(reader, _alias(target), name))
    return {**result, "database_id": str(target.id)}


# The LANSA error log on the ACBS app server


class ErrorLogBody(BaseModel):
    path: str = Field(default="", max_length=errorlog.PATH_CAP)


def _log_path(settings: Settings, row: AcbsDatabase) -> str:
    if not row.error_log_path:
        raise HTTPException(409, "No error log is set for this database. An administrator sets its path on the ACBS EOD overview")
    try:
        # The allowed folders may have changed since the path was saved.
        return errorlog.clean_path(row.error_log_path, errorlog.parse_roots(settings.acbs_error_log_roots))
    except ValueError as exc:
        raise HTTPException(409, f"The saved error log path is no longer allowed: {exc}") from exc


def _tail(session: Session, caller: Caller, target: DatabaseTarget, settings: Settings, path: str, action: str) -> errorlog.Tail:
    try:
        return errorlog.read_tail(path, settings.acbs_error_log_read_mb * 1024 * 1024)
    except errorlog.ErrorLogError as exc:
        record_action(session, caller.principal, action, str(target.id), "failed", {"error": str(exc)[:300]})
        session.commit()
        # The message names the path, which an administrator only sees.
        message = str(exc) if has_permission(caller.role, _DETAIL) else "The error log could not be read. An administrator can test it on the ACBS EOD overview."
        raise HTTPException(502, message) from exc


@router.put("/{target_id}/acbs/error-log", response_model=AcbsStatus, dependencies=[acbs_licensed("error_log")])
def acbs_set_error_log(
    target_id: str, body: ErrorLogBody, caller: CallerDep, session: SessionDep, settings: SettingsDep, reader: ReaderDep,
) -> AcbsStatus:
    """Saves the error log path. It must be a .log file under a folder in ACBS_ERROR_LOG_ROOTS. Empty clears it."""
    _allow(caller, _MANAGE)
    target = _target(session, target_id)
    row = _host(session, target, reader, caller, settings)
    try:
        path = errorlog.clean_path(body.path, errorlog.parse_roots(settings.acbs_error_log_roots))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    row.error_log_path = path
    row.error_log_changed_by = caller.principal[:200]
    record_action(session, caller.principal, "acbs.error_log.set", str(target.id), "cleared" if not path else "saved", {"path": path})
    session.commit()
    return _payload(target, row, caller, settings)


@router.post("/{target_id}/acbs/error-log/test", dependencies=[acbs_licensed("error_log")])
def acbs_test_error_log(target_id: str, caller: CallerDep, session: SessionDep, settings: SettingsDep, reader: ReaderDep) -> dict[str, Any]:
    """Reads the end of the saved log once: size, last change, and the entries it can tell apart."""
    _allow(caller, _MANAGE)
    target = _target(session, target_id)
    row = _host(session, target, reader, caller, settings)
    path = _log_path(settings, row)
    tail = _tail(session, caller, target, settings, path, "acbs.error_log.test")
    result = errorlog.describe_file(tail, path, settings.acbs_error_log_date_order)
    record_action(session, caller.principal, "acbs.error_log.test", str(target.id), "success", {"path": path, "entries": result["entries_read"]})
    session.commit()
    return {**result, "read_at": datetime.now().isoformat(sep=" ", timespec="seconds")}


def _trim_entries(result: dict[str, Any]) -> dict[str, Any]:
    """For a role other than administrator: no operating system user, job number, or entry as written."""
    entries = [
        {**entry, "text": "", "cut": False, "fields": [item for item in entry["fields"] if item["label"] not in HIDDEN_FIELDS]}
        for entry in result["entries"]
    ]
    return {**result, "entries": entries, "tail_lines": []}


@router.get("/{target_id}/acbs/step-error-log", dependencies=[acbs_licensed("error_log")])
def acbs_step_error_log(
    target_id: str,
    batch: BatchQuery,
    run_date: RunDateQuery,
    seq: Annotated[str, Query(max_length=40, pattern=STEP_KEY)],
    caller: CallerDep,
    session: SessionDep,
    settings: SettingsDep,
    reader: ReaderDep,
    step: Annotated[str, Query(max_length=40, pattern=STEP_KEY)] = "",
    margin: Annotated[int, Query(ge=0, le=240)] = 5,
    scope: Annotated[str, Query(pattern="^(step|day)$")] = "step",
) -> dict[str, Any]:
    """The error log entries written while one step of a run ran. The step and its times are read again with Query03."""
    _allow(caller)
    name, day = _batch(batch), _run_date(run_date)
    target = _target(session, target_id)
    row = _host(session, target, reader, caller, settings)
    path = _log_path(settings, row)
    run = _read(target, lambda: service.eod_run_history(reader, _alias(target), name, day))
    found = next((item for item in run["steps"] if str(item["seq"] or "") == seq and (not step or str(item["step"] or "") == step)), None)
    if found is None:
        raise HTTPException(404, f"Step {seq} is not in the run of {name} on {day}")
    tail = _tail(session, caller, target, settings, path, "acbs.error_log.read")
    result = errorlog.entries_for_step(
        tail, found, margin, settings.acbs_error_log_date_order,
        following=errorlog.next_start(found, run["steps"]), whole_day=scope == "day",
    )
    record_action(session, caller.principal, "acbs.error_log.read", str(target.id), "success",
                  {"batch": name, "run_date": day, "seq": seq, "scope": scope, "entries": result["total"]}, str(uuid.uuid4()))
    session.commit()
    detail = has_permission(caller.role, _DETAIL)
    shown = result if detail else _trim_entries(result)
    return {
        **shown,
        "batch": name,
        "run_date": day,
        "step": found,
        "detail": detail,
        "log": {
            "path": path if detail else None, "size": tail.size, "modified": tail.modified.isoformat(sep=" ", timespec="seconds"),
            "whole_file": tail.start == 0, "bytes_read": tail.size - tail.start, "encoding": tail.encoding,
        },
        "read_at": datetime.now().isoformat(sep=" ", timespec="seconds"),
    }
