"""Demonstration ACBS data with the shape Oracle returns, for SYNTHETIC_MODE=true and the tests.

A synthetic database hosts ACBS V8.00.00 when its alias is SYNTHETIC_PDB or holds ACBS. An alias that holds NOGRANT
has the BSDTADLS schema, but GSYSTEM has not been granted its tables. Every other alias has no ACBS schema.
"""

from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta

from sentinel.acbs import queries
from sentinel.acbs.queries import Statement
from sentinel.acbs.reader import GRANT_HINT, ReadingError, Results, Row, _check

# J_RRGI is CHAR, so names come back padded. The number marks month-end batches.
BATCHES = {
    "ACBSSTDEOD": 0,
    "ACBSSTDBOD": 0,
    "ACBSMTHEND": 1,
    "ACBSINTACR": 0,
    "LXGLPOST": 0,
    "LX_FEED_OUT": 0,
}

STEPS = [
    ("PRE-EOD CHECKS", "ACBSPRE", "CHKOPEN"),
    ("FREEZE ONLINE POSTING", "ACBSFRZ", "FREEZE"),
    ("ACCRUE INTEREST", "ACBSINT", "ACCRUAL"),
    ("ACCRUE FEES", "ACBSFEE", "FEEACR"),
    ("BILLING", "ACBSBIL", "BILLGEN"),
    ("PAST DUE PROCESSING", "ACBSPDU", "PASTDUE"),
    ("GL EXTRACT", "LXGLEXT", "GLEXTR"),
    ("GL POSTING", "LXGLPST", "GLPOST"),
    ("REPORTS", "ACBSRPT", "RPTGEN"),
    ("ROLL BUSINESS DATE", "ACBSROL", "ROLLDT"),
]


def hosts_acbs(alias: str) -> bool:
    name = alias.upper()
    return name == "SYNTHETIC_PDB" or "ACBS" in name or "NOGRANT" in name


def _clock(seconds: int) -> str:
    return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def _eod_steps(run_date: str, in_progress: bool = False) -> list[Row]:
    """Query03's shape: SEQ, STEP, SEQUENCE_NUMBER, STEPNAME, RUNPROCESS, RUNFUNCTION, RUNSTAT, STARTED, ENDED, DURATION, ELAPSED."""
    start = datetime.strptime(run_date, "%Y%m%d") + timedelta(hours=19)
    rows: list[Row] = []
    elapsed = 0
    for index, (name, process, function) in enumerate(STEPS, start=1):
        seconds = 120 + (index * 97) % 900
        end = start + timedelta(seconds=seconds)
        if in_progress and index == 8:
            # Today's run: step 8 has started and not ended; later steps have not started, so Query03 leaves them out.
            rows.append((
                f"{index:03d}", f"{index * 10:09d}", 4000 + index, f"{name:<40}", process, function, f"{'RUNNING':<20}",
                start.strftime("%Y-%m-%d %H:%M:%S"), None, None, _clock(elapsed),
            ))
            break
        elapsed += seconds
        status = "ABNORMAL COMPLETION" if index == 6 and not in_progress and run_date.endswith("5") else "Completed"
        rows.append((
            f"{index:03d}", f"{index * 10:09d}", 4000 + index, f"{name:<40}", process, function, f"{status:<20}",
            start.strftime("%Y-%m-%d %H:%M:%S"), end.strftime("%Y-%m-%d %H:%M:%S"), _clock(seconds), _clock(elapsed),
        ))
        start = end + timedelta(seconds=5)
    return rows


def _run_dates(name: str, today: date) -> list[datetime]:
    days: list[datetime] = []
    cursor = today - timedelta(days=1)
    while len(days) < (12 if BATCHES[name] else 45):
        if cursor.weekday() < 5 and (not BATCHES[name] or (cursor + timedelta(days=1)).month != cursor.month):
            days.append(datetime(cursor.year, cursor.month, cursor.day))
        cursor -= timedelta(days=1)
    return days


class SyntheticReader:
    def __init__(self, today: date | None = None, unreachable: set[str] | None = None) -> None:
        self._today = today or date.today()
        self.unreachable = unreachable or set()
        self.calls: list[tuple[str, str, dict[str, object]]] = []

    def read(self, alias: str, statements: Sequence[tuple[Statement, Mapping[str, object]]]) -> Results:
        _check(statements)
        if alias.upper() in self.unreachable:
            raise ReadingError("ORA-12541: Cannot connect. No listener at host 127.0.0.1 port 1521.", 12541)
        results: Results = []
        for statement, binds in statements:
            self.calls.append((alias, statement.name, dict(binds)))
            results.append(self._rows(alias.upper(), statement, binds))
        return results

    def _rows(self, alias: str, statement: Statement, binds: Mapping[str, object]) -> list[Row] | None:
        if statement is queries.SCHEMA_PRESENT:
            return [(1 if hosts_acbs(alias) else 0,)]
        if statement is queries.DATABASE_TODAY:
            return [(self._today.strftime("%Y%m%d"), f"{self._today.isoformat()} 19:30:00")]
        granted = hosts_acbs(alias) and "NOGRANT" not in alias
        if statement is queries.READABLE_TABLES:
            return [(name,) for name in queries.ACBS_TABLES] if granted else []
        if not granted:
            if statement.optional:
                return None
            raise ReadingError(f"ORA-00942: table or view does not exist. GSYSTEM cannot read an ACBS table. {GRANT_HINT}", 942)
        if statement is queries.ACBS_VERSION:
            return [("V8", "00", "00", "    ")]
        if statement is queries.LIST_BATCHES:
            return [(f"{name:<12}",) for name in sorted(BATCHES)]
        if statement is queries.LIST_RUN_DATES:
            pattern = str(binds["batch_prefix"])
            prefix = pattern.removesuffix("%").replace("\\_", "_").replace("\\%", "%").replace("\\\\", "\\")
            found: set[datetime] = set()
            for name in BATCHES:
                if name.startswith(prefix):
                    found.update(_run_dates(name, self._today))
            return [(value.strftime("%Y%m%d"),) for value in sorted(found, reverse=True)]
        if statement is queries.EOD_RUN_HISTORY:
            name = str(binds["batch_name"]).strip()
            day = str(binds["run_date"])
            if name in BATCHES and day == self._today.strftime("%Y%m%d") and "EOD" in name:
                return _eod_steps(day, in_progress=True)
            if name not in BATCHES or datetime.strptime(day, "%Y%m%d") not in _run_dates(name, self._today):
                return []
            return _eod_steps(day)
        raise ReadingError(f"No demonstration data for {statement.name}")
