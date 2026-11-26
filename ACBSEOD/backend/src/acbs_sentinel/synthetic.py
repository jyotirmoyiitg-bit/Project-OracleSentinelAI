"""Demonstration data with the shape Oracle returns, for SYNTHETIC_MODE=true and the tests."""

from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta

from acbs_sentinel import queries
from acbs_sentinel.oracle import ReadingError, Row
from acbs_sentinel.queries import Account, Statement

# J_RRGI is CHAR, so names come back padded.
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


def _eod_steps(run_date: str, in_progress: bool = False) -> list[Row]:
    """Query03's shape: SEQ, STEP, SEQUENCE_NUMBER, STEPNAME, RUNPROCESS, RUNFUNCTION, RUNSTAT, STARTED, ENDED, DURATION, ELAPSED."""
    start = datetime.strptime(run_date, "%Y%m%d") + timedelta(hours=19)
    rows: list[Row] = []
    elapsed = 0
    for index, (name, process, function) in enumerate(STEPS, start=1):
        seconds = 120 + (index * 97) % 900
        end = start + timedelta(seconds=seconds)
        if in_progress and index == 8:
            # Today's run: step 8 has started and not ended; steps 9 and 10 have not started, so Query03 leaves them out.
            rows.append((
                f"{index:03d}", f"{index * 10:09d}", 4000 + index, f"{name:<40}", process, function, f"{'RUNNING':<20}",
                start.strftime("%Y-%m-%d %H:%M:%S"), None, None,
                f"{elapsed // 3600:02d}:{elapsed % 3600 // 60:02d}:{elapsed % 60:02d}",
            ))
            break
        elapsed += seconds
        rows.append((
            f"{index:03d}", f"{index * 10:09d}", 4000 + index, f"{name:<40}", process, function, f"{'Completed':<20}",
            start.strftime("%Y-%m-%d %H:%M:%S"), end.strftime("%Y-%m-%d %H:%M:%S"),
            f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}",
            f"{elapsed // 3600:02d}:{elapsed % 3600 // 60:02d}:{elapsed % 60:02d}",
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


class SyntheticGateway:
    def __init__(self, aliases: list[str] | None = None, today: date | None = None, failing: set[str] | None = None) -> None:
        self._aliases = aliases or ["ACBSDEMO"]
        self._today = today or date.today()
        self.failing = failing or set()
        self.calls: list[tuple[str, Account, str, dict[str, object]]] = []

    def aliases(self) -> list[str]:
        return list(self._aliases)

    def read(self, alias: str, account: Account, statements: Sequence[tuple[Statement, Mapping[str, object]]]) -> list[list[Row]]:
        if account in self.failing:
            raise ReadingError("ORA-01017: invalid username/password; logon denied")
        results: list[list[Row]] = []
        for statement, binds in statements:
            if statement.account != account or set(binds) != set(statement.binds):
                raise ReadingError(f"{statement.name} was called wrongly")
            self.calls.append((alias, account, statement.name, dict(binds)))
            results.append(self._rows(statement, binds))
        return results

    def _rows(self, statement: Statement, binds: Mapping[str, object]) -> list[Row]:
        if statement is queries.DATABASE_IDENTITY:
            return [("ACBSDEMO", "READ WRITE", "acbsdemo1", "19.0.0.0.0", "ACBSPDB")]
        if statement is queries.ACBS_CONTAINER:
            return [("ACBSPDB", "ACBSUSER")]
        if statement is queries.ACBS_BATCH_TABLE:
            return [(1,)]
        if statement is queries.ACBS_READABLE_TABLES:
            return [("BSDTADLS", 412), ("LX_DTA", 96)]
        if statement is queries.ACBS_WRITE_GRANTS:
            return [(0,)]
        if statement is queries.LIST_BATCHES:
            return [(f"{name:<12}",) for name in sorted(BATCHES)]
        if statement is queries.LIST_RUN_DATES:
            pattern = str(binds["batch_prefix"])
            prefix = pattern.removesuffix("%").replace("\\_", "_").replace("\\%", "%").replace("\\\\", "\\")
            found: set[datetime] = set()
            for name in BATCHES:
                if name.startswith(prefix):
                    found.update(_run_dates(name, self._today))
            # J_DYA8 is CHAR(8), written YYYYMMDD.
            return [(value.strftime("%Y%m%d"),) for value in sorted(found, reverse=True)]
        if statement is queries.DATABASE_TODAY:
            return [(self._today.strftime("%Y%m%d"), f"{self._today.isoformat()} 19:30:00")]
        if statement is queries.EOD_RUN_HISTORY:
            name = str(binds["batch_name"]).strip()
            day = str(binds["run_date"])
            if name in BATCHES and day == self._today.strftime("%Y%m%d") and "EOD" in name:
                return _eod_steps(day, in_progress=True)
            if name not in BATCHES or datetime.strptime(day, "%Y%m%d") not in _run_dates(name, self._today):
                return []
            return _eod_steps(day)
        raise ReadingError(f"No demonstration data for {statement.name}")
