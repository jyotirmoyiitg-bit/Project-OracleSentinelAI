"""Fixed read-only SQL for copilot questions. No statement accepts user text."""

import logging
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass

import oracledb

from sentinel.config.settings import Settings

logger = logging.getLogger(__name__)

ACCESS_CODES = frozenset({942, 1031, 904})
# Phase 32: rows brought back with the execute itself, so a reading costs one round trip instead of two.
ROWS_PER_TRIP = 500
_ORA = re.compile(r"ORA-(\d{5})")

DATAFILES_SQL = """
    SELECT file_name, tablespace_name, bytes, autoextensible, status, online_status
    FROM (
        SELECT file_name, tablespace_name, bytes, autoextensible, status, online_status
        FROM dba_data_files
        ORDER BY tablespace_name, file_name
    )
    WHERE ROWNUM <= 40
"""
TEMPFILES_SQL = """
    SELECT file_name, tablespace_name, bytes, autoextensible, status
    FROM (
        SELECT file_name, tablespace_name, bytes, autoextensible, status
        FROM dba_temp_files
        ORDER BY tablespace_name, file_name
    )
    WHERE ROWNUM <= 20
"""
MEMORY_SQL = """
    SELECT pool, name, value
    FROM (
        SELECT 'sga' AS pool, name, bytes AS value
        FROM v$sgainfo
        WHERE name IN (
            'Maximum SGA Size', 'Free SGA Memory Available', 'Buffer Cache Size',
            'Shared Pool Size', 'Large Pool Size', 'Java Pool Size'
        )
        UNION ALL
        SELECT 'pga', name, value
        FROM v$pgastat
        WHERE name IN (
            'aggregate PGA target parameter', 'total PGA allocated',
            'total PGA inuse', 'maximum PGA allocated'
        )
    )
"""
TOP_SQL = """
    SELECT sql_id, parsing_schema_name, executions, cpu_time, elapsed_time, buffer_gets, disk_reads, sql_text
    FROM (
        SELECT sql_id, parsing_schema_name, executions, cpu_time, elapsed_time, buffer_gets, disk_reads,
               SUBSTR(sql_text, 1, 160) AS sql_text
        FROM v$sql
        WHERE sql_text IS NOT NULL
          AND NVL(parsing_schema_name, 'SYS') NOT IN ('SYS', 'SYSTEM', 'DBSNMP', 'GSYSTEM')
        ORDER BY cpu_time DESC
    )
    WHERE ROWNUM <= 5
"""
SESSIONS_SQL = """
    SELECT username, status, program, machine, osuser, module, sid, serial_no, logon_time
    FROM (
        SELECT username, status,
               SUBSTR(program, 1, 80) AS program,
               SUBSTR(machine, 1, 80) AS machine,
               SUBSTR(osuser, 1, 40) AS osuser,
               SUBSTR(module, 1, 80) AS module,
               sid, serial# AS serial_no,
               TO_CHAR(logon_time, 'YYYY-MM-DD HH24:MI:SS') AS logon_time
        FROM v$session
        WHERE type = 'USER' AND username IS NOT NULL
        ORDER BY logon_time DESC
    )
    WHERE ROWNUM <= 30
"""
BACKUP_LONGOPS_SQL = """
    SELECT opname, target, sofar, totalwork, units, start_time, time_remaining, username
    FROM (
        SELECT SUBSTR(opname, 1, 80) AS opname, SUBSTR(target, 1, 80) AS target,
               sofar, totalwork, units,
               TO_CHAR(start_time, 'YYYY-MM-DD HH24:MI:SS') AS start_time,
               time_remaining, username
        FROM v$session_longops
        WHERE totalwork > 0 AND sofar < totalwork
          AND (UPPER(opname) LIKE '%RMAN%' OR UPPER(opname) LIKE '%BACKUP%')
        ORDER BY start_time DESC
    )
    WHERE ROWNUM <= 10
"""
BACKUP_JOBS_SQL = """
    SELECT input_type, status, start_time, end_time, output_bytes
    FROM (
        SELECT input_type, status,
               TO_CHAR(start_time, 'YYYY-MM-DD HH24:MI:SS') AS start_time,
               TO_CHAR(end_time, 'YYYY-MM-DD HH24:MI:SS') AS end_time,
               output_bytes
        FROM v$rman_backup_job_details
        ORDER BY start_time DESC
    )
    WHERE ROWNUM <= 5
"""
SCHEDULER_SQL = """
    SELECT owner, job_name, session_id, elapsed_time
    FROM (
        SELECT owner, job_name, session_id, elapsed_time
        FROM dba_scheduler_running_jobs
        ORDER BY owner, job_name
    )
    WHERE ROWNUM <= 20
"""
DBMS_JOBS_SQL = """
    SELECT job, sid, this_date
    FROM (
        SELECT job, sid, TO_CHAR(this_date, 'YYYY-MM-DD HH24:MI:SS') AS this_date
        FROM dba_jobs_running
        ORDER BY job
    )
    WHERE ROWNUM <= 20
"""


class ActivityAccessError(Exception):
    def __init__(self, object_name: str) -> None:
        super().__init__(object_name)
        self.object_name = object_name


class ActivityUnavailable(Exception):
    def __init__(self, code: int | None) -> None:
        super().__init__("unavailable" if code is None else str(code))
        self.code = code


@dataclass(frozen=True)
class FixedQuery:
    source: str
    sql: str
    object_name: str
    required: bool = True
    # Names of bind variables. Only a whole number, or an identifier Oracle itself returned, is ever bound.
    binds: tuple[str, ...] = ()


CATALOG: dict[str, tuple[FixedQuery, ...]] = {
    "datafiles": (
        FixedQuery("dba_data_files", DATAFILES_SQL, "SYS.DBA_DATA_FILES"),
        FixedQuery("dba_temp_files", TEMPFILES_SQL, "SYS.DBA_TEMP_FILES", required=False),
    ),
    "memory": (FixedQuery("v$sgainfo", MEMORY_SQL, "SYS.V_$SGAINFO"),),
    "top_sql": (FixedQuery("v$sql", TOP_SQL, "SYS.V_$SQL"),),
    "sessions": (FixedQuery("v$session", SESSIONS_SQL, "SYS.V_$SESSION"),),
    "backups": (
        FixedQuery("v$session_longops", BACKUP_LONGOPS_SQL, "SYS.V_$SESSION_LONGOPS"),
        FixedQuery("v$rman_backup_job_details", BACKUP_JOBS_SQL, "SYS.V_$RMAN_BACKUP_JOB_DETAILS", required=False),
    ),
    "jobs": (
        FixedQuery("dba_scheduler_running_jobs", SCHEDULER_SQL, "SYS.DBA_SCHEDULER_RUNNING_JOBS"),
        FixedQuery("dba_jobs_running", DBMS_JOBS_SQL, "SYS.DBA_JOBS_RUNNING", required=False),
    ),
}


def _merge_readings() -> None:
    from sentinel.adapters.oracle.readings import reading_queries

    CATALOG.update(reading_queries())


_merge_readings()


def oracle_code(exc: BaseException) -> int | None:
    error = exc.args[0] if exc.args else None
    code = getattr(error, "code", None)
    if isinstance(code, int):
        return code
    match = _ORA.search(str(exc))
    return int(match.group(1)) if match else None


def collect_rows(connection: oracledb.Connection, kind: str) -> tuple[list[dict[str, str]], str]:
    """Run the fixed statements for one question. User text is never bound into SQL."""
    notes: list[str] = []
    rows: list[dict[str, str]] = []
    for query in CATALOG[kind]:
        if query.binds:
            raise ValueError(f"{kind} takes bind values; use collect_bound_rows")
        cursor = connection.cursor()
        cursor.prefetchrows = ROWS_PER_TRIP
        cursor.arraysize = ROWS_PER_TRIP
        try:
            cursor.execute(query.sql)
            columns = [str(column[0]).lower() for column in cursor.description or ()]
            for raw in cursor.fetchall():
                item = {column: _cell(value) for column, value in zip(columns, raw, strict=True)}
                item["source"] = query.source
                rows.append(item)
        except oracledb.Error as exc:
            code = oracle_code(exc)
            if code in ACCESS_CODES:
                if query.required:
                    raise ActivityAccessError(query.object_name) from None
                notes.append(f"{query.object_name} is not granted to the monitoring account.")
                continue
            raise ActivityUnavailable(code) from None
        finally:
            cursor.close()
    logger.info("activity kind=%s rows=%s", kind, len(rows))
    return rows, " ".join(notes)


async def read_rows(settings: Settings, alias: str, kind: str) -> tuple[list[dict[str, str]], str]:
    from sentinel.adapters.oracle.connection import OracleConnectionManager

    manager = OracleConnectionManager(settings)
    try:
        async with manager.connection_context(alias) as connection:
            return collect_rows(connection, kind)
    except (ActivityAccessError, ActivityUnavailable):
        raise
    except oracledb.Error as exc:
        raise ActivityUnavailable(oracle_code(exc)) from None
    except Exception:  # noqa: BLE001 -- driver and path errors must not reach the operator
        logger.warning("activity read failed kind=%s", kind)
        raise ActivityUnavailable(None) from None


Reader = Callable[[Settings, str, str], Awaitable[tuple[list[dict[str, str]], str]]]


@asynccontextmanager
async def shared_reader(settings: Settings, alias: str) -> AsyncIterator[Reader]:
    """Open one Oracle session and read several fixed questions on it, one after another.

    A page that draws many cards would otherwise log on once per card. A failed logon is
    reported by every reading as unavailable, so one card does not turn into an HTTP error.
    The connection is shared by every reading, so they must not run at the same time: use it
    sequentially. The portal's readings use ``pooled_reader`` instead (Phase 32).
    """
    from sentinel.adapters.oracle.connection import OracleConnectionManager

    manager = OracleConnectionManager(settings)
    connection: oracledb.Connection | None = None
    failure: ActivityUnavailable | None = None
    try:
        connection = await manager.connect(alias)
    except oracledb.Error as exc:
        failure = ActivityUnavailable(oracle_code(exc))
    except Exception:  # noqa: BLE001 -- driver and path errors must not reach the operator
        logger.warning("activity logon failed")
        failure = ActivityUnavailable(None)

    async def reader(_settings: Settings, _alias: str, kind: str) -> tuple[list[dict[str, str]], str]:
        if connection is None or failure is not None:
            raise failure or ActivityUnavailable(None)
        try:
            return collect_rows(connection, kind)
        except (ActivityAccessError, ActivityUnavailable):
            raise
        except oracledb.Error as exc:
            raise ActivityUnavailable(oracle_code(exc)) from None
        except Exception:  # noqa: BLE001
            logger.warning("activity read failed kind=%s", kind)
            raise ActivityUnavailable(None) from None

    try:
        yield reader
    finally:
        if connection is not None:
            await manager.close_connection(connection)



@asynccontextmanager
async def pooled_reader(settings: Settings, alias: str) -> AsyncIterator[Reader]:
    """Phase 32: read several fixed questions at the same time, each on its own pooled connection.

    The logon is proved once first, so a database that is down fails once and every reading reports it
    as unavailable, as with ``shared_reader``. Each reading then takes a connection from the database's
    pool, runs in a worker thread, and hands the connection back. Loaders may ``asyncio.gather`` readings.
    """
    import asyncio

    from sentinel.adapters.oracle.pool import pooled_connection

    if not settings.oracle_pool_enabled:
        # As before Phase 32: one logon per request. Its reader runs in the event loop, so gathered
        # readings still use the one connection one at a time.
        async with shared_reader(settings, alias) as shared:
            yield shared
        return

    failure: ActivityUnavailable | None = None

    def prove() -> None:
        with pooled_connection(settings, alias):
            pass

    try:
        await asyncio.to_thread(prove)
    except oracledb.Error as exc:
        failure = ActivityUnavailable(oracle_code(exc))
    except Exception:  # noqa: BLE001 -- driver and path errors must not reach the operator
        logger.warning("activity logon failed")
        failure = ActivityUnavailable(None)

    def read(kind: str) -> tuple[list[dict[str, str]], str]:
        with pooled_connection(settings, alias) as connection:
            return collect_rows(connection, kind)

    async def reader(_settings: Settings, _alias: str, kind: str) -> tuple[list[dict[str, str]], str]:
        if failure is not None:
            raise failure
        try:
            return await asyncio.to_thread(read, kind)
        except (ActivityAccessError, ActivityUnavailable):
            raise
        except oracledb.Error as exc:
            raise ActivityUnavailable(oracle_code(exc)) from None
        except Exception:  # noqa: BLE001
            logger.warning("activity read failed kind=%s", kind)
            raise ActivityUnavailable(None) from None

    yield reader

def _cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.2f}"
    text = str(value).replace("\n", " ").strip()
    return text[:200]


# ------------------------------------------------------------------ bound readings

# What may be bound: a whole number such as a SID, or a SQL_ID exactly as Oracle writes it.
_SQL_ID = re.compile(r"^[0-9a-z]{13}$")
BOUND_TEXT_LIMIT = 20000
_BOUND_CELL_LIMIT = 400


def bind_value_allowed(value: object) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return 0 <= value < 2**32
    return isinstance(value, str) and _SQL_ID.fullmatch(value) is not None


def _bound_cell(value: object) -> str:
    """Like the plain readings, but a statement keeps its line breaks and is not cut at 200 characters."""
    if value is None:
        return ""
    reader = getattr(value, "read", None)
    if callable(reader):
        return str(reader(1, BOUND_TEXT_LIMIT) or "")
    if isinstance(value, float):
        return f"{value:.2f}" if not value.is_integer() else str(int(value))
    return str(value).strip()[:_BOUND_CELL_LIMIT]


def collect_bound_rows(connection: oracledb.Connection, kind: str, binds: dict[str, object]) -> tuple[list[dict[str, str]], str]:
    """Run the fixed statements of one bound question. Each value is checked before it is bound, never joined into SQL."""
    notes: list[str] = []
    rows: list[dict[str, str]] = []
    for query in CATALOG[kind]:
        if set(query.binds) != set(binds):
            raise ValueError(f"{kind} binds exactly {sorted(query.binds)}")
        if not all(bind_value_allowed(value) for value in binds.values()):
            raise ValueError("Only a whole number or an Oracle SQL_ID can be bound")
        cursor = connection.cursor()
        cursor.prefetchrows = ROWS_PER_TRIP
        cursor.arraysize = ROWS_PER_TRIP
        try:
            cursor.execute(query.sql, {name: binds[name] for name in query.binds})
            columns = [str(column[0]).lower() for column in cursor.description or ()]
            for raw in cursor.fetchall():
                item = {column: _bound_cell(value) for column, value in zip(columns, raw, strict=True)}
                item["source"] = query.source
                rows.append(item)
        except oracledb.Error as exc:
            code = oracle_code(exc)
            if code in ACCESS_CODES:
                if query.required:
                    raise ActivityAccessError(query.object_name) from None
                notes.append(f"{query.object_name} is not granted to the monitoring account.")
                continue
            raise ActivityUnavailable(code) from None
        finally:
            cursor.close()
    logger.info("bound activity kind=%s rows=%s", kind, len(rows))
    return rows, " ".join(notes)
