"""Phase 35: read-only SQL drafts for code answers (LOCAL_LLM=code).

The copilot only shows these. Nothing here is executed, and no AWR, ASH or ADDM view is used (they need the
Diagnostics Pack licence). Each draft is chosen by keywords in the question; the most specific match wins.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class SqlTemplate:
    key: str
    title: str
    keywords: tuple[str, ...]
    sql: str
    note: str = ""


TEMPLATES: tuple[SqlTemplate, ...] = (
    SqlTemplate("tablespace_usage", "Tablespace usage against the autoextend maximum", ("tablespace", "space", "full", "free"), """
SELECT df.tablespace_name,
       ROUND(SUM(df.bytes) / 1048576) AS allocated_mb,
       ROUND(SUM(GREATEST(df.maxbytes, df.bytes)) / 1048576) AS max_mb,
       ROUND((SUM(df.bytes) - NVL(MAX(fs.free_bytes), 0)) / 1048576) AS used_mb,
       ROUND(100 * (SUM(df.bytes) - NVL(MAX(fs.free_bytes), 0)) / SUM(GREATEST(df.maxbytes, df.bytes)), 1) AS pct_of_max
FROM dba_data_files df
LEFT JOIN (SELECT tablespace_name, SUM(bytes) AS free_bytes FROM dba_free_space GROUP BY tablespace_name) fs
  ON fs.tablespace_name = df.tablespace_name
GROUP BY df.tablespace_name
ORDER BY pct_of_max DESC""", "Percent of the maximum, because AUTOEXTEND files can still grow."),
    SqlTemplate("temp_usage", "Temporary tablespace use by session", ("temp", "temporary", "sort"), """
SELECT s.sid, s.serial#, s.username, s.program, u.tablespace,
       ROUND(u.blocks * p.value / 1048576) AS used_mb
FROM v$tempseg_usage u
JOIN v$session s ON s.saddr = u.session_addr
CROSS JOIN (SELECT TO_NUMBER(value) AS value FROM v$parameter WHERE name = 'db_block_size') p
ORDER BY used_mb DESC
FETCH FIRST 20 ROWS ONLY"""),
    SqlTemplate("top_sql_cpu", "Top SQL by CPU time in the shared pool", ("top sql", "cpu", "expensive", "slow sql", "heaviest"), """
SELECT sql_id, child_number, executions,
       ROUND(cpu_time / 1e6, 1) AS cpu_seconds,
       ROUND(elapsed_time / 1e6, 1) AS elapsed_seconds,
       buffer_gets, disk_reads,
       SUBSTR(sql_text, 1, 120) AS sql_text
FROM v$sql
ORDER BY cpu_time DESC
FETCH FIRST 15 ROWS ONLY"""),
    SqlTemplate("sessions_by_program", "Sessions grouped by program and status", ("session", "sessions", "program", "connected", "connections"), """
SELECT program, status, COUNT(*) AS sessions
FROM v$session
WHERE type = 'USER'
GROUP BY program, status
ORDER BY sessions DESC"""),
    SqlTemplate("active_sessions", "Active user sessions and what they wait for", ("active", "running now", "wait", "waiting"), """
SELECT sid, serial#, username, program, sql_id, event, wait_class, seconds_in_wait, blocking_session
FROM v$session
WHERE type = 'USER' AND status = 'ACTIVE' AND wait_class <> 'Idle'
ORDER BY seconds_in_wait DESC"""),
    SqlTemplate("blocking", "Blocking sessions and the sessions they block", ("block", "blocking", "lock", "locks", "blocked", "blocking session", "blocking sessions", "who is blocking"), """
SELECT w.sid AS waiting_sid, w.username AS waiting_user, w.event, w.seconds_in_wait,
       b.sid AS blocking_sid, b.username AS blocking_user, b.status AS blocking_status, b.program AS blocking_program
FROM v$session w
JOIN v$session b ON b.sid = w.blocking_session
WHERE w.blocking_session IS NOT NULL
ORDER BY w.seconds_in_wait DESC"""),
    SqlTemplate("wait_events", "Top wait events since instance start (excluding idle)", ("wait event", "waits", "events"), """
SELECT event, wait_class, total_waits, ROUND(time_waited_micro / 1e6) AS seconds_waited
FROM v$system_event
WHERE wait_class <> 'Idle'
ORDER BY time_waited_micro DESC
FETCH FIRST 15 ROWS ONLY"""),
    SqlTemplate("fra_usage", "Fast recovery area use", ("fra", "recovery area", "archive", "archivelog"), """
SELECT name, ROUND(space_limit / 1048576) AS limit_mb, ROUND(space_used / 1048576) AS used_mb,
       ROUND(space_reclaimable / 1048576) AS reclaimable_mb, number_of_files
FROM v$recovery_file_dest"""),
    SqlTemplate("archive_rate", "Archived redo generated per hour, last 24 hours", ("redo per hour", "archive rate", "log switch", "redo generation"), """
SELECT TRUNC(first_time, 'HH24') AS hour, COUNT(*) AS logs, ROUND(SUM(blocks * block_size) / 1048576) AS mb
FROM v$archived_log
WHERE first_time > SYSDATE - 1 AND dest_id = 1
GROUP BY TRUNC(first_time, 'HH24')
ORDER BY hour"""),
    SqlTemplate("last_backups", "Latest RMAN backup jobs", ("backup", "backups", "rman"), """
SELECT session_key, input_type, status, start_time, end_time,
       ROUND(output_bytes / 1048576) AS output_mb
FROM v$rman_backup_job_details
ORDER BY start_time DESC
FETCH FIRST 10 ROWS ONLY"""),
    SqlTemplate("invalid_objects", "Invalid objects by owner and type", ("invalid", "compile", "recompile"), """
SELECT owner, object_type, COUNT(*) AS invalid_objects
FROM dba_objects
WHERE status = 'INVALID'
GROUP BY owner, object_type
ORDER BY invalid_objects DESC"""),
    SqlTemplate("largest_segments", "Largest segments", ("largest", "biggest", "segment", "segments", "table size"), """
SELECT owner, segment_name, segment_type, tablespace_name, ROUND(bytes / 1048576) AS size_mb
FROM dba_segments
ORDER BY bytes DESC
FETCH FIRST 20 ROWS ONLY"""),
    SqlTemplate("table_growth_stats", "Tables with stale optimizer statistics", ("statistics", "stats", "stale"), """
SELECT owner, table_name, last_analyzed, stale_stats, num_rows
FROM dba_tab_statistics
WHERE stale_stats = 'YES' AND owner NOT IN (SELECT username FROM dba_users WHERE oracle_maintained = 'Y')
ORDER BY last_analyzed NULLS FIRST"""),
    SqlTemplate("locked_accounts", "Locked or expired accounts", ("locked", "expired", "account", "accounts", "user", "users"), """
SELECT username, account_status, lock_date, expiry_date, profile
FROM dba_users
WHERE account_status <> 'OPEN' AND oracle_maintained = 'N'
ORDER BY username"""),
    SqlTemplate("failed_jobs", "Scheduler job runs that failed in the last 7 days", ("job", "jobs", "scheduler", "failed"), """
SELECT owner, job_name, status, actual_start_date, run_duration, error#, SUBSTR(additional_info, 1, 200) AS info
FROM dba_scheduler_job_run_details
WHERE status <> 'SUCCEEDED' AND actual_start_date > SYSTIMESTAMP - INTERVAL '7' DAY
ORDER BY actual_start_date DESC"""),
    SqlTemplate("memory_pools", "SGA components and PGA use", ("sga", "pga", "memory", "shared pool", "buffer cache"), """
SELECT component, ROUND(current_size / 1048576) AS current_mb, ROUND(min_size / 1048576) AS min_mb
FROM v$sga_dynamic_components
WHERE current_size > 0
UNION ALL
SELECT name, ROUND(value / 1048576), NULL
FROM v$pgastat
WHERE name IN ('total PGA allocated', 'aggregate PGA target parameter')"""),
    SqlTemplate("parameters_changed", "Parameters changed from their default", ("parameter", "parameters", "init", "spfile"), """
SELECT name, value, isdefault, ismodified
FROM v$parameter
WHERE isdefault = 'FALSE'
ORDER BY name"""),
    SqlTemplate("redo_logs", "Redo log groups, sizes and status", ("redo log", "redo logs", "log group"), """
SELECT l.group#, l.thread#, l.members, ROUND(l.bytes / 1048576) AS size_mb, l.status, l.archived
FROM v$log l
ORDER BY l.group#"""),
    SqlTemplate("dataguard_lag", "Data Guard transport and apply lag (standby)", ("data guard", "standby", "lag", "dataguard"), """
SELECT name, value, time_computed
FROM v$dataguard_stats
WHERE name IN ('transport lag', 'apply lag')"""),
    SqlTemplate("ora_errors_alert", "ORA- errors in the alert log, last 24 hours", ("ora-", "error", "errors", "alert log"), """
SELECT originating_timestamp, message_text
FROM v$diag_alert_ext
WHERE originating_timestamp > SYSTIMESTAMP - INTERVAL '1' DAY
  AND message_text LIKE '%ORA-%'
ORDER BY originating_timestamp DESC
FETCH FIRST 50 ROWS ONLY"""),
    SqlTemplate("undo_usage", "Undo use by active transactions", ("undo", "transaction", "transactions", "rollback"), """
SELECT s.sid, s.username, t.start_time, t.used_ublk, t.used_urec
FROM v$transaction t
JOIN v$session s ON s.taddr = t.addr
ORDER BY t.used_ublk DESC"""),
)


def _score(template: SqlTemplate, question: str) -> int:
    return sum(len(word) for word in template.keywords if re.search(r"(?<![a-z])" + re.escape(word) + r"(?![a-z])", question))


def choose(question: str) -> SqlTemplate | None:
    """The best matching draft, or None."""
    text = question.lower()
    scored = sorted(((_score(item, text), index, item) for index, item in enumerate(TEMPLATES)), key=lambda x: (-x[0], x[1]))
    best_score, _index, best = scored[0]
    return best if best_score > 0 else None
