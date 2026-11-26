"""The readings behind each page. Plain functions over a Gateway, so Oracle Sentinel can call them later."""

from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from acbs_sentinel import queries
from acbs_sentinel.oracle import Gateway, ReadingError


@dataclass
class AccountCheck:
    account: str
    username: str
    status: str  # connected or failed
    message: str
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class ConnectionCheck:
    tns_alias: str
    monitor: AccountCheck
    acbs: AccountCheck
    identity: dict[str, str]

    @property
    def can_register(self) -> bool:
        return self.monitor.status == "connected"

    def as_dict(self) -> dict[str, Any]:
        return {**asdict(self), "can_register": self.can_register}


def check_connection(gateway: Gateway, alias: str, monitor_user: str, acbs_user: str) -> ConnectionCheck:
    identity: dict[str, str] = {}
    try:
        [rows] = gateway.read(alias, "monitor", [(queries.DATABASE_IDENTITY, {})])
        name, open_mode, instance, version, container = (str(value or "") for value in rows[0])
        identity = {"db_name": name, "open_mode": open_mode, "instance_name": instance, "version": version, "container": container}
        monitor = AccountCheck("monitor", monitor_user, "connected", f"Connected to {container or name}, Oracle {version}", identity)
    except ReadingError as exc:
        monitor = AccountCheck("monitor", monitor_user, "failed", str(exc))
    except (IndexError, ValueError):
        monitor = AccountCheck("monitor", monitor_user, "failed", "The database identity could not be read")

    try:
        container_rows, table_rows, readable_rows, write_rows = gateway.read(alias, "acbs", [
            (queries.ACBS_CONTAINER, {}),
            (queries.ACBS_BATCH_TABLE, {}),
            (queries.ACBS_READABLE_TABLES, {}),
            (queries.ACBS_WRITE_GRANTS, {}),
        ])
        acbs_container = str(container_rows[0][0] or "")
        readable = {str(owner): int(count) for owner, count in readable_rows}
        writes = int(write_rows[0][0] or 0)
        details: dict[str, Any] = {
            "container": acbs_container,
            "bsdtadls_tables": readable.get("BSDTADLS", 0),
            "lx_dta_tables": readable.get("LX_DTA", 0),
            "write_grants": writes,
            "batch_table": "readable" if table_rows else "not readable",
        }
        notes = [f"BSDTADLS.J_SYRB readable; {details['bsdtadls_tables']} BSDTADLS and {details['lx_dta_tables']} LX_DTA tables visible"]
        if writes:
            notes.append(f"Warning: {writes} grants allow more than reading. ACBSUSER should be read-only")
        if identity.get("container") and acbs_container and acbs_container != identity["container"]:
            notes.append(f"Warning: ACBSUSER reached {acbs_container}, the monitoring account reached {identity['container']}")
        acbs = AccountCheck("acbs", acbs_user, "connected", ". ".join(notes), details)
    except ReadingError as exc:
        acbs = AccountCheck("acbs", acbs_user, "failed", str(exc))
    return ConnectionCheck(alias, monitor, acbs, identity)


def _text(value: object) -> str:
    return "" if value is None else str(value).rstrip()


def list_batches(gateway: Gateway, alias: str) -> dict[str, Any]:
    [rows] = gateway.read(alias, "acbs", [(queries.LIST_BATCHES, {})])
    names = sorted({_text(row[0]) for row in rows if _text(row[0])})
    capped = len(rows) > queries.BATCH_CAP
    return {
        "batches": names[: queries.BATCH_CAP],
        "total": min(len(names), queries.BATCH_CAP),
        "capped": capped,
        "statement": queries.LIST_BATCHES.sql,
        "read_at": datetime.now(UTC).replace(tzinfo=None).isoformat(timespec="seconds"),
    }


def run_date_value(value: object) -> dict[str, str | None]:
    """J_DYA8 as text, and as a calendar date when it is a DATE or written YYYYMMDD."""
    if isinstance(value, datetime):
        shown = value.strftime("%Y-%m-%d") if value.time() == datetime.min.time() else value.strftime("%Y-%m-%d %H:%M:%S")
        return {"value": shown, "date": value.date().isoformat()}
    if isinstance(value, date):
        return {"value": value.isoformat(), "date": value.isoformat()}
    if isinstance(value, Decimal) and value == value.to_integral_value():
        value = int(value)
    text = _text(value)
    parsed: str | None = None
    if len(text) == 8 and text.isdigit():
        try:
            parsed = datetime.strptime(text, "%Y%m%d").date().isoformat()
        except ValueError:
            parsed = None
    return {"value": text, "date": parsed}


def list_run_dates(gateway: Gateway, alias: str, batch: str) -> dict[str, Any]:
    name = queries.clean_batch_name(batch)
    [rows] = gateway.read(alias, "acbs", [(queries.LIST_RUN_DATES, {"batch_prefix": queries.batch_prefix(name)})])
    capped = len(rows) > queries.RUN_DATE_CAP
    dates = [run_date_value(row[0]) for row in rows[: queries.RUN_DATE_CAP] if row[0] is not None]
    return {
        "batch": name,
        "pattern": f"{name}%",
        "dates": dates,
        "total": len(dates),
        "capped": capped,
        "latest": dates[0]["value"] if dates else None,
        "earliest": dates[-1]["value"] if dates else None,
        "statement": queries.LIST_RUN_DATES.sql,
        "read_at": datetime.now(UTC).replace(tzinfo=None).isoformat(timespec="seconds"),
    }


def _cell(value: object) -> str | int | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int):
        return value
    if isinstance(value, (float, Decimal)):
        return int(value) if value == int(value) else str(value)
    if isinstance(value, datetime):
        return value.isoformat(sep=" ", timespec="seconds")
    text = str(value).rstrip()
    return text or None


def _clock(seconds: int) -> str:
    """Seconds as H:MM:SS. Hours are not wrapped at 24."""
    hours, rest = divmod(max(0, seconds), 3600)
    return f"{hours}:{rest // 60:02d}:{rest % 60:02d}"


def eod_run_history(gateway: Gateway, alias: str, batch: str, run_date: str) -> dict[str, Any]:
    """Query03: the steps of one batch run, for the batch from Query01 and the run date from Query02."""
    name = queries.clean_batch_name(batch)
    day = queries.clean_run_date(run_date)
    [rows] = gateway.read(alias, "acbs", [(queries.EOD_RUN_HISTORY, {"batch_name": name, "run_date": day})])
    capped = len(rows) > queries.EOD_STEP_CAP
    steps = [dict(zip(queries.EOD_RUN_COLUMNS, (_cell(value) for value in row), strict=False)) for row in rows[: queries.EOD_STEP_CAP]]
    statuses: dict[str, int] = {}
    for step in steps:
        label = str(step["runstat"] or "No status")
        statuses[label] = statuses.get(label, 0) + 1
    starts = sorted(str(step["started"]) for step in steps if step["started"])
    ends = sorted(str(step["ended"]) for step in steps if step["ended"])
    span = None
    if starts and ends:
        try:
            first = datetime.strptime(starts[0], "%Y-%m-%d %H:%M:%S")
            last = datetime.strptime(ends[-1], "%Y-%m-%d %H:%M:%S")
            span = _clock(int((last - first).total_seconds()))
        except ValueError:
            span = None
    return {
        "batch": name,
        "run_date": day,
        "steps": steps,
        "total": len(steps),
        "capped": capped,
        "statuses": statuses,
        "first_started": starts[0] if starts else None,
        "last_ended": ends[-1] if ends else None,
        "span": span,
        "elapsed": steps[-1]["elapsed"] if steps else None,
        "running": sum(1 for step in steps if step["started"] and not step["ended"]),
        "statement": queries.EOD_RUN_HISTORY.sql,
        "read_at": datetime.now(UTC).replace(tzinfo=None).isoformat(timespec="seconds"),
    }


def current_eod(gateway: Gateway, alias: str, batch: str) -> dict[str, Any]:
    """Query03 for today's run of a batch. Today is the database's date (SYSDATE), not the browser's or this server's."""
    name = queries.clean_batch_name(batch)
    [rows] = gateway.read(alias, "acbs", [(queries.DATABASE_TODAY, {})])
    today, database_time = (str(value) for value in rows[0])
    result = eod_run_history(gateway, alias, name, today)
    return {**result, "current": True, "database_time": database_time}
