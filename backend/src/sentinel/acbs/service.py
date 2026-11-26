"""The readings behind the ACBS EOD tab. Plain functions over a Reader, all as GSYSTEM.

A database hosts ACBS when it has the BSDTADLS schema and BSDTADLS.J_SYSPF holds the ACBS version.
"""

from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sentinel.acbs import queries
from sentinel.acbs.reader import GRANT_HINT, Reader

# What detection found.
HOSTS_ACBS = "acbs"  # BSDTADLS is there and J_SYSPF holds the version
NO_ACCESS = "no_access"  # BSDTADLS is there, but GSYSTEM cannot read J_SYSPF
NOT_ACBS = "not_acbs"  # no BSDTADLS schema, or no version in J_SYSPF
STATUSES = (HOSTS_ACBS, NO_ACCESS, NOT_ACBS)


def now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _text(value: object) -> str:
    return "" if value is None else str(value).rstrip()


@dataclass
class Detection:
    status: str
    message: str
    major: str = ""
    minor: str = ""
    service_pack: str = ""
    build: str = ""
    readable_tables: list[str] = field(default_factory=list)

    @property
    def version(self) -> str:
        """V8.00.00, with the build number when J_SYSPF holds one."""
        if not self.major:
            return ""
        parts = [part for part in (self.major, self.minor, self.service_pack) if part]
        label = ".".join(parts)
        return f"{label} build {self.build}" if self.build else label

    @property
    def missing_tables(self) -> list[str]:
        return [name for name in queries.ACBS_TABLES if name not in self.readable_tables]

    def as_dict(self) -> dict[str, Any]:
        return {**asdict(self), "version": self.version, "missing_tables": self.missing_tables}


def detect(reader: Reader, alias: str) -> Detection:
    """Three statements on one session: is there a BSDTADLS schema, its version, and which ACBS tables GSYSTEM can read."""
    schema_rows, version_rows, table_rows = reader.read(alias, [
        (queries.SCHEMA_PRESENT, {}), (queries.ACBS_VERSION, {}), (queries.READABLE_TABLES, {}),
    ])
    schema = None if schema_rows is None else bool(schema_rows and int(schema_rows[0][0] or 0))
    readable = sorted({_text(row[0]).upper() for row in table_rows or []} & set(queries.ACBS_TABLES))
    if schema is False:
        return Detection(NOT_ACBS, "This database has no BSDTADLS schema, so it does not host ACBS.")
    if version_rows is None:
        if schema:
            return Detection(
                NO_ACCESS, f"The BSDTADLS schema is here, but GSYSTEM cannot read BSDTADLS.J_SYSPF. {GRANT_HINT}",
                readable_tables=readable,
            )
        return Detection(NOT_ACBS, "BSDTADLS.J_SYSPF could not be read, so this database is not known to host ACBS.")
    if not version_rows:
        return Detection(NOT_ACBS, "BSDTADLS.J_SYSPF holds no ACBS version.", readable_tables=readable)
    major, minor, service_pack, build = (_text(value).strip() for value in (list(version_rows[0]) + [None] * 4)[:4])
    if not major:
        return Detection(NOT_ACBS, "BSDTADLS.J_SYSPF holds no ACBS version.", readable_tables=readable)
    found = Detection(HOSTS_ACBS, "", major, minor, service_pack, build, readable)
    missing = [name for name in found.missing_tables if name != "J_SYSPF"]
    found.message = f"ACBS {found.version}." + (
        f" GSYSTEM cannot read {', '.join(f'BSDTADLS.{name}' for name in missing)} yet. {GRANT_HINT}" if missing else ""
    )
    return found


def _read_at() -> str:
    return now().isoformat(timespec="seconds")


def list_batches(reader: Reader, alias: str) -> dict[str, Any]:
    [rows] = reader.read(alias, [(queries.LIST_BATCHES, {})])
    rows = rows or []
    names = sorted({_text(row[0]) for row in rows if _text(row[0])})
    return {
        "batches": names[: queries.BATCH_CAP],
        "total": min(len(names), queries.BATCH_CAP),
        "capped": len(rows) > queries.BATCH_CAP,
        "read_at": _read_at(),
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


def list_run_dates(reader: Reader, alias: str, batch: str) -> dict[str, Any]:
    name = queries.clean_batch_name(batch)
    [rows] = reader.read(alias, [(queries.LIST_RUN_DATES, {"batch_prefix": queries.batch_prefix(name)})])
    rows = rows or []
    dates = [run_date_value(row[0]) for row in rows[: queries.RUN_DATE_CAP] if row[0] is not None]
    return {
        "batch": name,
        "pattern": f"{name}%",
        "dates": dates,
        "total": len(dates),
        "capped": len(rows) > queries.RUN_DATE_CAP,
        "latest": dates[0]["value"] if dates else None,
        "earliest": dates[-1]["value"] if dates else None,
        "read_at": _read_at(),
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


def eod_run_history(reader: Reader, alias: str, batch: str, run_date: str) -> dict[str, Any]:
    """Query03: the steps of one batch run, for a batch from Query01 and a run date from Query02."""
    name = queries.clean_batch_name(batch)
    day = queries.clean_run_date(run_date)
    [rows] = reader.read(alias, [(queries.EOD_RUN_HISTORY, {"batch_name": name, "run_date": day})])
    rows = rows or []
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
        "capped": len(rows) > queries.EOD_STEP_CAP,
        "statuses": statuses,
        "first_started": starts[0] if starts else None,
        "last_ended": ends[-1] if ends else None,
        "span": span,
        "elapsed": steps[-1]["elapsed"] if steps else None,
        "running": sum(1 for step in steps if step["started"] and not step["ended"]),
        "read_at": _read_at(),
    }


def current_eod(reader: Reader, alias: str, batch: str) -> dict[str, Any]:
    """Query03 for today's run of a batch. Today is the database's date (SYSDATE), not the browser's or this server's."""
    name = queries.clean_batch_name(batch)
    [rows] = reader.read(alias, [(queries.DATABASE_TODAY, {})])
    today, database_time = (str(value) for value in (rows or [("", "")])[0])
    result = eod_run_history(reader, alias, name, today)
    return {**result, "current": True, "database_time": database_time}
