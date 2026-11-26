"""Every statement the ACBS EOD tab runs. All are fixed SELECTs run as the monitoring account (GSYSTEM).

Nothing typed in the page is joined into a statement. A batch name and a run date are checked, then bound.
GSYSTEM needs READ on five BSDTADLS tables (scripts/oracle/05_grant_acbs_gsystem.sql), and only in a database
that hosts ACBS.
"""

import re
from dataclasses import dataclass

BATCH_CAP = 2000
RUN_DATE_CAP = 5000
EOD_STEP_CAP = 5000

ACBS_SCHEMA = "BSDTADLS"
# The tables the tab reads. J_SYSPF holds the ACBS version; the other four hold the batch runs.
ACBS_TABLES = ("J_SYSPF", "J_SYRB", "J_SYRL", "J_SYRS", "J_CTDE")
# The tables each reading needs, so a missing grant can be named.
TABLES_FOR = {
    "version": ("J_SYSPF",),
    "batches": ("J_SYRB",),
    "run_dates": ("J_SYRB",),
    "eod_run": ("J_SYRB", "J_SYRL", "J_SYRS", "J_CTDE"),
}


@dataclass(frozen=True)
class Statement:
    name: str
    sql: str
    binds: tuple[str, ...] = ()
    # Bound as CHAR, so a CHAR column compares blank-padded, exactly as a quoted literal does.
    char_binds: tuple[str, ...] = ()
    # A missing grant (ORA-00942, ORA-01031, ORA-00904) gives no rows instead of failing the reading.
    optional: bool = False


def _code(sql: str) -> str:
    """The statement without its comment lines, upper-cased."""
    return " ".join(line for line in sql.splitlines() if not line.strip().startswith("--")).strip().upper()


# Is there an ACBS schema at all? GSYSTEM already reads DBA_USERS for the fleet.
SCHEMA_PRESENT = Statement(
    name="acbs_schema_present",
    sql="SELECT COUNT(*) FROM dba_users WHERE username = 'BSDTADLS'",
    optional=True,
)

# The ACBS version, as the user gave it: major, minor, service pack, build.
ACBS_VERSION = Statement(
    name="acbs_version",
    sql="""-- ACBS version from BSDTADLS.J_SYSPF
SELECT J_EAFI AS MAJOR_VERSION, J_EAGI AS MINOR_VERSION, DSBLXI AS SERVICE_PACK, DSBLYI AS BUILD_NUMBER
FROM BSDTADLS.J_SYSPF
FETCH FIRST 1 ROWS ONLY""",
    optional=True,
)

# Which of the five tables GSYSTEM can read, without reading any of them.
READABLE_TABLES = Statement(
    name="acbs_readable_tables",
    sql="""SELECT table_name FROM all_tables
WHERE owner = 'BSDTADLS' AND table_name IN ('J_SYSPF', 'J_SYRB', 'J_SYRL', 'J_SYRS', 'J_CTDE')""",
    optional=True,
)

# Query01, ordered by name. One row more than the cap shows that the list was cut.
LIST_BATCHES = Statement(
    name="query01_list_batches",
    sql=f"""-- Query01 LIST ACBS BATCH JOBS
SELECT DISTINCT J_RRGI FROM bsdtadls.J_SYRB
ORDER BY J_RRGI
FETCH FIRST {BATCH_CAP + 1} ROWS ONLY""",
)

# Query02, with the batch name bound as a LIKE prefix, its % and _ escaped.
LIST_RUN_DATES = Statement(
    name="query02_list_run_dates",
    sql=f"""-- Query02 LIST DATE FOR A BATCH RUN FOR A SPECIFIC BATCH NAME
SELECT DISTINCT J_DYA8 FROM bsdtadls.J_SYRB
WHERE J_RRGI LIKE :batch_prefix ESCAPE '\\'
ORDER BY J_DYA8 DESC
FETCH FIRST {RUN_DATE_CAP + 1} ROWS ONLY""",
    binds=("batch_prefix",),
)

# Query03, with the batch name and run date bound. J_RRGI is CHAR(10) and J_DYA8 is CHAR(8), so both are bound as CHAR.
EOD_RUN_HISTORY = Statement(
    name="query03_eod_run_history",
    sql=f"""-- Query03 LIST EOD RUN HISTORY FOR A BATCH AND A RUN DATE
SELECT SUBSTR('000' || ROWNUM, -3,3) AS SEQ, STEP, Sequence_number, STEPNAME,RUNPROCESS,RUNFUNCTION, RUNSTAT, STARTED, ENDED, DURATION,TO_CHAR(TRUNC(SYSDATE) + NUMTODSINTERVAL (ELAPSED,'second'),'hh24:mi:ss') ELAPSED
FROM ( SELECT  STEP,  Sequence_number, STEPNAME,RUNPROCESS,RUNFUNCTION,RUNSTAT, STARTED, ENDED, DURATION, SUM(SECONDS) OVER(ORDER BY STEP ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) as ELAPSED
        FROM (SELECT  SUBSTR('00000000' || B.J_RSBN, -9, 9) AS STEP, A.J_DXUN as Sequence_Number,B.J_RSGI as RUNPROCESS,B.J_RSHI as RUNFUNCTION, B.J_RSAT AS STEPNAME, C.J_NAGT AS RUNSTAT,
                        CASE A.J_RRP8 WHEN '00000000' THEN NULL ELSE  TO_CHAR(TO_TIMESTAMP(A.J_RRP8 || SUBSTR('0000000' || A.J_RRQN, -6,6), 'YYYYMMDDHH24MISS'),'YYYY-MM-DD HH24:MI:SS') END AS STARTED,
                        CASE A.J_RRR8 WHEN '00000000' THEN NULL ELSE  TO_CHAR(TO_TIMESTAMP(A.J_RRR8 || SUBSTR('0000000' || A.J_RRSN, -6,6), 'YYYYMMDDHH24MISS'),'YYYY-MM-DD HH24:MI:SS') END AS ENDED,
                        CASE A.J_RRR8 WHEN '00000000' THEN NULL ELSE  SUBSTR(TO_TIMESTAMP(A.J_RRR8 || SUBSTR('0000000' || A.J_RRSN, -6,6), 'YYYYMMDDHH24MISS') - TO_TIMESTAMP(A.J_RRP8 || SUBSTR('0000000' || A.J_RRQN, -6,6), 'YYYYMMDDHH24MISS'),12,8) END AS DURATION,
                        CASE A.J_RRR8 WHEN '00000000' THEN NULL ELSE  TO_CHAR(((EXTRACT(HOUR FROM TO_TIMESTAMP(A.J_RRR8 || SUBSTR('0000000' || A.J_RRSN, -6,6), 'YYYYMMDDHH24MISS')) * 3600) +
                        (EXTRACT(MINUTE FROM TO_TIMESTAMP(A.J_RRR8 || SUBSTR('0000000' || A.J_RRSN, -6,6), 'YYYYMMDDHH24MISS')) * 60) +  EXTRACT(SECOND FROM TO_TIMESTAMP(A.J_RRR8 || SUBSTR('0000000' || A.J_RRSN, -6,6), 'YYYYMMDDHH24MISS'))) -
                        ((EXTRACT(HOUR FROM TO_TIMESTAMP(A.J_RRP8 || SUBSTR('0000000' || A.J_RRQN, -6,6), 'YYYYMMDDHH24MISS')) * 3600) + (EXTRACT(MINUTE FROM TO_TIMESTAMP(A.J_RRP8 || SUBSTR('0000000' || A.J_RRQN, -6,6), 'YYYYMMDDHH24MISS')) * 60) +
                        EXTRACT(SECOND FROM TO_TIMESTAMP(A.J_RRP8 || SUBSTR('0000000' || A.J_RRQN, -6,6), 'YYYYMMDDHH24MISS')))
                        ) END AS SECONDS
From   Bsdtadls.J_Syrl A , Bsdtadls.J_Syrs B, Bsdtadls.J_Ctde C
  WHERE          A.J_DXSI = (SELECT MAX(J_DYII) FROM bsdtadls.J_SYRB WHERE J_RRGI = :batch_name AND j_DYA8 = :run_date)
AND   A.J_RRMI = B.J_RRYI AND    A.J_RRNI = B.J_RRZI
AND    C.J_NADI = 'T0590' AND    A.J_RRUC = C.J_NAEI
ORDER BY  B.J_RSBN, A.J_RRP8, A.J_RRQN)
WHERE STARTED IS NOT NULL
Order By Step)
ORDER BY SEQ
FETCH FIRST {EOD_STEP_CAP + 1} ROWS ONLY""",
    binds=("batch_name", "run_date"),
    char_binds=("batch_name", "run_date"),
)

# The columns of Query03, in order.
EOD_RUN_COLUMNS = (
    "seq", "step", "sequence_number", "stepname", "runprocess", "runfunction", "runstat", "started", "ended", "duration", "elapsed",
)

# Today's run date for Current EOD, from the database's own clock, written as J_DYA8 holds it.
DATABASE_TODAY = Statement(
    name="database_today",
    sql="SELECT TO_CHAR(SYSDATE, 'YYYYMMDD'), TO_CHAR(SYSDATE, 'YYYY-MM-DD HH24:MI:SS') FROM dual",
)

ALL_STATEMENTS = (SCHEMA_PRESENT, ACBS_VERSION, READABLE_TABLES, LIST_BATCHES, LIST_RUN_DATES, EOD_RUN_HISTORY, DATABASE_TODAY)

_WRITES = re.compile(r"\b(INSERT|UPDATE|DELETE|MERGE|DROP|ALTER|CREATE|TRUNCATE|GRANT|REVOKE|BEGIN|DECLARE|CALL|EXECUTE|LOCK)\b")
for _statement in ALL_STATEMENTS:
    _text = _code(_statement.sql)
    if not _text.startswith("SELECT") or _WRITES.search(_text) or "FOR UPDATE" in _text or ";" in _text:
        raise RuntimeError(f"{_statement.name} is not a single read-only SELECT")
    if set(_statement.char_binds) - set(_statement.binds):
        raise RuntimeError(f"{_statement.name} binds as CHAR a name it does not bind")


# Batch names come from Query01 (J_RRGI is CHAR(10)); some hold spaces, dots, or apostrophes, as in JILL'S EOD.
# The name is always bound, never joined into a statement, so any printable character is safe. Control characters are refused.
BATCH_NAME = re.compile(r"^[ -~]{1,40}$")
RUN_DATE = re.compile(r"^\d{8}$")


def clean_batch_name(value: str) -> str:
    """The batch name without CHAR padding. Raises ValueError for a value that cannot be a batch name."""
    name = value.strip()
    if not name or not BATCH_NAME.fullmatch(name):
        raise ValueError("Choose a batch from the list. A batch name has up to 40 printable characters")
    return name


def clean_run_date(value: str) -> str:
    """A run date as J_DYA8 holds it (YYYYMMDD). Raises ValueError for anything else."""
    day = value.strip()
    if not RUN_DATE.fullmatch(day):
        raise ValueError("Choose a run date from the list. A run date is written YYYYMMDD")
    return day


def batch_prefix(name: str) -> str:
    """The LIKE pattern for Query02: the name taken literally, then %."""
    escaped = name.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"{escaped}%"
