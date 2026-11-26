"""Every statement ACBS Sentinel runs. All are fixed SELECTs; nothing typed in the page is joined into one.

The batch statements run as ACBSUSER, which has read-only grants on BSDTADLS and LX_DTA.
The identity statement runs as the monitoring account (GSYSTEM).
"""

import re
from dataclasses import dataclass
from typing import Literal

Account = Literal["monitor", "acbs"]

BATCH_CAP = 2000
RUN_DATE_CAP = 5000
EOD_STEP_CAP = 5000


@dataclass(frozen=True)
class Statement:
    name: str
    account: Account
    sql: str
    binds: tuple[str, ...] = ()
    # Bound as CHAR, so a CHAR column compares blank-padded, exactly as a quoted literal does.
    char_binds: tuple[str, ...] = ()


def _code(sql: str) -> str:
    """The statement without its comment lines, upper-cased."""
    return " ".join(line for line in sql.splitlines() if not line.strip().startswith("--")).strip().upper()


# Query01 as given, ordered by name. One row more than the cap shows that the list was cut.
LIST_BATCHES = Statement(
    name="query01_list_batches",
    account="acbs",
    sql=f"""-- Query01 LIST ACBS BATCH JOBS
SELECT DISTINCT J_RRGI FROM bsdtadls.J_SYRB
ORDER BY J_RRGI
FETCH FIRST {BATCH_CAP + 1} ROWS ONLY""",
)

# Query02 as given, with the batch name bound instead of written into the statement.
# 'ACBSSTDEOD%' becomes :batch_prefix = 'ACBSSTDEOD%', with % and _ in the name escaped.
LIST_RUN_DATES = Statement(
    name="query02_list_run_dates",
    account="acbs",
    sql=f"""-- Query02 LIST DATE FOR A BATCH RUN FOR A SPECIFIC BATCH NAME
SELECT DISTINCT J_DYA8 FROM bsdtadls.J_SYRB
WHERE J_RRGI LIKE :batch_prefix ESCAPE '\\'
ORDER BY J_DYA8 DESC
FETCH FIRST {RUN_DATE_CAP + 1} ROWS ONLY""",
    binds=("batch_prefix",),
)

# Query03 as given, with the batch name and run date bound in place of 'ACBSEOD' and '20210710'.
# J_RRGI is CHAR(10) and J_DYA8 is CHAR(8), so both are bound as CHAR. One row more than the cap shows a cut.
EOD_RUN_HISTORY = Statement(
    name="query03_eod_run_history",
    account="acbs",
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

# Today's run date for Current EOD, from the database's own clock, written as J_DYA8 holds it (CHAR(8), YYYYMMDD).
DATABASE_TODAY = Statement(
    name="database_today",
    account="acbs",
    sql="SELECT TO_CHAR(SYSDATE, 'YYYYMMDD'), TO_CHAR(SYSDATE, 'YYYY-MM-DD HH24:MI:SS') FROM dual",
)

# Which database the alias reaches, read by the monitoring account.
DATABASE_IDENTITY = Statement(
    name="database_identity",
    account="monitor",
    sql="""SELECT d.name, d.open_mode, i.instance_name, i.version, SYS_CONTEXT('USERENV', 'CON_NAME')
FROM v$database d CROSS JOIN v$instance i""",
)

# What ACBSUSER can read, without reading any ACBS data.
ACBS_CONTAINER = Statement(
    name="acbs_container",
    account="acbs",
    sql="SELECT SYS_CONTEXT('USERENV', 'CON_NAME'), SYS_CONTEXT('USERENV', 'SESSION_USER') FROM dual",
)
ACBS_BATCH_TABLE = Statement(
    name="acbs_batch_table",
    account="acbs",
    sql="SELECT COUNT(*) FROM bsdtadls.J_SYRB WHERE ROWNUM = 1",
)
ACBS_READABLE_TABLES = Statement(
    name="acbs_readable_tables",
    account="acbs",
    sql="""SELECT owner, COUNT(*) FROM all_tables
WHERE owner IN ('BSDTADLS', 'LX_DTA')
GROUP BY owner""",
)
# Any grant beyond reading: direct or through a role, on the two schemas, or a system privilege that changes data.
ACBS_WRITE_GRANTS = Statement(
    name="acbs_write_grants",
    account="acbs",
    sql="""SELECT COUNT(*) FROM (
  SELECT privilege FROM user_tab_privs
  WHERE grantee = SYS_CONTEXT('USERENV', 'SESSION_USER')
    AND owner IN ('BSDTADLS', 'LX_DTA') AND privilege NOT IN ('SELECT', 'READ')
  UNION ALL
  SELECT privilege FROM role_tab_privs
  WHERE owner IN ('BSDTADLS', 'LX_DTA') AND privilege NOT IN ('SELECT', 'READ')
  UNION ALL
  SELECT privilege FROM session_privs
  WHERE privilege LIKE '% ANY %'
    AND privilege NOT IN ('SELECT ANY TABLE', 'READ ANY TABLE', 'SELECT ANY DICTIONARY', 'SELECT ANY SEQUENCE')
)""",
)

ALL_STATEMENTS = (
    LIST_BATCHES, LIST_RUN_DATES, EOD_RUN_HISTORY, DATABASE_TODAY, DATABASE_IDENTITY, ACBS_CONTAINER, ACBS_BATCH_TABLE,
    ACBS_READABLE_TABLES, ACBS_WRITE_GRANTS,
)

_WRITES = re.compile(r"\b(INSERT|UPDATE|DELETE|MERGE|DROP|ALTER|CREATE|TRUNCATE|GRANT|REVOKE|BEGIN|DECLARE|CALL|EXECUTE|LOCK)\b")
for _statement in ALL_STATEMENTS:
    _text = _code(_statement.sql)
    if not _text.startswith("SELECT") or _WRITES.search(_text) or "FOR UPDATE" in _text or ";" in _text:
        raise RuntimeError(f"{_statement.name} is not a single read-only SELECT")


# Batch names are read from Query01 (J_RRGI is CHAR(10)); some hold spaces, dots, or apostrophes, as in JILL'S EOD.
# The name is always bound, never joined into a statement, so any printable character is safe. Control characters are refused.
BATCH_NAME = re.compile(r"^[ -~]{1,40}$")


def clean_batch_name(value: str) -> str:
    """The batch name without CHAR padding. Raises ValueError for a value that cannot be a batch name."""
    name = value.strip()
    if not name or not BATCH_NAME.fullmatch(name):
        raise ValueError("Choose a batch from the list. A batch name has up to 40 printable characters")
    return name


# J_DYA8 is CHAR(8), written YYYYMMDD. Run dates are read from Query02.
RUN_DATE = re.compile(r"^\d{8}$")


def clean_run_date(value: str) -> str:
    """A run date as J_DYA8 holds it. Raises ValueError for anything else."""
    day = value.strip()
    if not RUN_DATE.fullmatch(day):
        raise ValueError("Choose a run date from the list. A run date is written YYYYMMDD")
    return day


def batch_prefix(name: str) -> str:
    """The LIKE pattern for Query02: the name taken literally, then %."""
    escaped = name.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"{escaped}%"
