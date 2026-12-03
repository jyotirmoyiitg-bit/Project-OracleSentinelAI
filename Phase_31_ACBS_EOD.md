# Phase 31 — ACBS EOD database tab

**Phase:** 31
**Status:** Implemented
**Prerequisites:** [Phase 28 — SessionDB](Phase_28_SessionDB.md), the license keys (`licensing/README.md`)

Phases 29 and 30 are left unused on purpose. They are kept for intermediate testing between Phase 28 and this phase, and for anything that testing finds in the ACBS integration.

## 1. Overview

ACBS EOD is a new database tab in Oracle Sentinel. It shows the ACBS batch and end-of-day runs of one database: the batch list, the dates each batch ran, every step of one run, and today's EOD. The tab sits after SessionDB: Overview, GraphDB, WaitDB, SessionDB, **ACBS EOD**, MemoryDB, StorageDB, ParameterDB, AlertDB, Events, Copilot. Its address is `#/acbs/databases/{id}`.

What the user asked for:

| Ask | How it is built |
|---|---|
| ACBS appears as an option at the database level | A database tab, shown only on databases that host ACBS |
| A database hosts ACBS when it has the BSDTADLS schema, with the ACBS version in `BSDTADLS.J_SYSPF` | GSYSTEM checks both (section 2) |
| GSYSTEM for everything; no second account | Every statement runs as Oracle Sentinel's monitoring account. ACBSUSER is not used |
| A new module inside Oracle Sentinel | `backend/src/sentinel/acbs/` and `frontend/src/acbs/`. Nothing is imported from `ACBSEOD/` |
| ACBS Sentinel (`ACBSEOD/`) stays a separate tool, to be removed and spun off | `ACBSEOD/` is not changed and does not depend on this phase. It can be deleted from the repository; the shared-file test skips when it is gone |

## 2. Which databases show the tab

One read-only GSYSTEM session runs three statements:

| Statement | What it tells |
|---|---|
| `SELECT COUNT(*) FROM dba_users WHERE username = 'BSDTADLS'` | Is there an ACBS schema (GSYSTEM already reads `DBA_USERS`) |
| `SELECT J_EAFI, J_EAGI, DSBLXI, DSBLYI FROM BSDTADLS.J_SYSPF FETCH FIRST 1 ROWS ONLY` | The ACBS version, as the user gave it: major, minor, service pack, build |
| `SELECT table_name FROM all_tables WHERE owner = 'BSDTADLS' AND table_name IN (...)` | Which of the five ACBS tables GSYSTEM can read, without reading them |

| Result | Status | Tab |
|---|---|---|
| Schema and a version, such as V8, 00, 00 | `acbs` (ACBS V8.00.00) | Shown with all views |
| Schema, but `J_SYSPF` not readable | `no_access` | Shown with the Overview only, which names the grant to run |
| No schema, or no version in `J_SYSPF` | `not_acbs` | Not shown |

The check is stored per database (new table `acbs_databases`, migration `0013`) and used until it is `ACBS_DETECT_HOURS` old (default 24). It is then read again when someone opens the database. **Check again** on the Overview reads it at once, for example after the grants were run. If the database cannot be reached, the stored check is kept and the Oracle message is shown.

## 3. The views

| View | What it shows | Statement (GSYSTEM) |
|---|---|---|
| Overview | Status, ACBS version and its four parts, when it was checked, which of the five tables GSYSTEM can read, Check again, the LANSA error log path | Section 2 |
| 1. Batch Job History | Every batch name, a filter, a Run dates button per row | Query01 on `J_SYRB` |
| 2. Run Date History | Batch drop-down; the dates it ran, newest first, weekday, days since the previous run, an EOD run button per date | Query02 on `J_SYRB`, batch bound as a LIKE prefix |
| 3. EOD Run History | Batch and run date drop-downs; every step of the run with figures, status counts, filters, sortable Seq and Duration, duration bars, failed steps in red, CSV/Excel/PDF downloads | Query03 on `J_SYRL`, `J_SYRS`, `J_CTDE`, `J_SYRB` |
| 4. Current EOD | EOD jobs listed first; today's run, with today from the database clock; In progress / Finished at / No run today yet; reads again every 15, 30 or 60 seconds, or off | Query03 with `TO_CHAR(SYSDATE, 'YYYYMMDD')` |

Query01 to Query03 are the statements ACBS Sentinel used, unchanged: ordered and capped (2,000 names, 5,000 dates, 5,000 steps), the batch name checked (1 to 40 printable characters) and bound, the run date checked (`YYYYMMDD`) and bound, both bound as CHAR for Query03 because `J_RRGI` is CHAR(10) and `J_DYA8` is CHAR(8). Every session runs `SET TRANSACTION READ ONLY` first and is tagged module "Oracle Sentinel", action "ACBS EOD reading".

Each view reads when it is opened and when **Read again** is chosen. The portal's refresh setting re-reads only the stored check, not the ACBS tables. Current EOD has its own timer.

**LANSA error log.** As in ACBS Sentinel: the Error log button on a step that did not complete normally reads `x_Err.log` on the app server over a share, read only, and shows the entries of the step's time window (its start to its end, or to the next step's start, or to midnight, with 0 to 60 minutes either side, or the whole day). The allowed folders are the setting `acbs_error_log_roots` (Admin, ACBS EOD section; separate several with `;`). The path itself is saved per database on the Overview.

## 4. Who sees what

| | Administrator | DBA, operator, viewer |
|---|---|---|
| Tab, Overview, the four views, downloads | Yes | Yes |
| Check again | Yes | Yes |
| Error log entries | Every field and the whole entry as written | Without OS User, Job Number, and the whole entry; the share path is not shown |
| Save the error log path, Test read | Yes (`config.write`) | No (HTTP 403) |

Audited: Check again (`acbs.check`), every download (`acbs.export`), saving the path (`acbs.error_log.set`), Test read (`acbs.error_log.test`), and each error log read (`acbs.error_log.read`). The views themselves are not audited, like GraphDB.

## 5. License

The tab needs ACBS Sentinel in the key as well as Oracle Sentinel. This is the "Oracle-only key keeps ACBS off even once integrated" rule from the license work.

| Key | Tab |
|---|---|
| Full, or a trial | On, every feature |
| Oracle only | Off: hidden, and the API answers 403 "does not include ACBS Sentinel" |
| ACBS only | Oracle Sentinel itself is locked, so the tab is too. ACBS Sentinel still runs on its own |
| Custom ACBS features | `eod_batches` (the four views), `exports` (downloads), `error_log` (error log). A feature that is not in the key is hidden and refused |

## 6. Oracle grants

Only in a PDB that hosts ACBS, as SYSDBA:

```sql
@scripts/oracle/05_grant_acbs_gsystem.sql
```

It grants `READ` (not `SELECT`, so rows cannot be locked) on five tables and nothing else in BSDTADLS: `J_SYSPF`, `J_SYRB`, `J_SYRL`, `J_SYRS`, `J_CTDE`. It refuses to run in a container without BSDTADLS or without those tables. `06_revoke_acbs_gsystem.sql` removes every BSDTADLS privilege GSYSTEM holds. `LX_DTA` is not needed: none of the statements read it.

## 7. Files

| Part | Files |
|---|---|
| Backend module | `backend/src/sentinel/acbs/`: `queries.py` (every statement), `reader.py` (GSYSTEM read-only sessions), `service.py` (check and readings), `errorlog.py`, `exports.py`, `synthetic.py` |
| API | `backend/src/sentinel/api/v1/acbs.py`, mounted in `main.py` with `licensed()` and `acbs_licensed()` |
| Store | `AcbsDatabase` in `persistence/models.py`, `alembic/versions/0013_acbs.py` |
| Settings | `acbs_detect_hours`, `acbs_error_log_roots`, `acbs_error_log_read_mb`, `acbs_error_log_date_order` (Admin, ACBS EOD section) |
| License | `acbs_licensed()` in `licensing.py` |
| Portal | `frontend/src/acbs/`: `AcbsPage.tsx`, `AcbsOverview.tsx`, `AcbsOptions.tsx`, `EodRunGrid.tsx`, `StepLogDialog.tsx`, `useAcbsTab.ts`, `acbsLicense.ts`, `useReading.ts`, `types.ts`, `acbs.css`; the tab in `components/DatabaseTabs.tsx`; the route in `App.tsx`; calls in `api.ts` |
| Oracle | `scripts/oracle/05_grant_acbs_gsystem.sql`, `06_revoke_acbs_gsystem.sql` |
| Live check | `test_real_phase31/Verify_Phase31_Real.ps1`, `real_runtime.py`, `real_check.py`, `.env` (copied from Phase 28, not committed) |

## 8. Live check

`test_real_phase31\Verify_Phase31_Real.ps1` works like the Phase 28 launcher. It starts Docker PostgreSQL, upgrades the schema to `0013`, signs in with the local bootstrap account, registers or reuses the TNS alias, and confirms the Oracle connection. It stops whatever listens on port 8000 and on the portal port first. Then, through the running API and as GSYSTEM, it runs:

1. Check again: the database must host ACBS, and all five tables must be readable.
2. Query01, then Query02 and Query03 for one batch (`-Batch`, or the first name holding EOD).
3. A CSV download of that run, which must match its steps.
4. Current EOD.
5. A temporary operator must read the tab without the error log path, and must be refused saving one. The operator is then removed.

The portal is launched last. `-Interactive` opens it on the ACBS EOD tab of that database and keeps it running until Enter is pressed.

```powershell
.\test_real_phase31\Verify_Phase31_Real.ps1 -TnsAlias MY19C -Batch ACBSSTDEOD -Interactive
```

`-Quick` runs only the readings in process. It needs no Docker, sign-in or portal, and stops nothing:

```powershell
.\test_real_phase31\Verify_Phase31_Real.ps1 -TnsAlias MY19C -Batch ACBSSTDEOD -Quick
```

Only states, the version, counts and step statuses are printed. Nothing in Oracle is changed.

## 9. Not included

- ACBSUSER and `LX_DTA`.
- A fleet-wide ACBS column or badge; the check runs when a database is opened.
- Moving ACBS Sentinel's registered databases or saved error log paths. The paths are entered again on each database's Overview.
- The copilot and the agents do not read ACBS.

## 10. Verification

| Check | Result |
|---|---|
| Backend | 653 passed, 1 skipped. New: `backend/tests/acbs/test_phase31_acbs.py` (23 tests) and the grant script checks |
| Frontend | 101 passed, including `frontend/src/Phase31.test.tsx` (7 tests); TypeScript clean |
| Ruff, mypy | Clean on every new and changed backend file |
| Browser (synthetic, spare ports) | ACBS-PRD (ACBS V8.00.00): tab after SessionDB, Overview, batch list, run dates, EOD run grid, PDF download. ACBS-UAT (schema, no grant): Overview only, with the grant to run. WAREHOUSE-DEV: no tab |
| Live Oracle | Passed on MY19C (2026-11-26, run by the user): status `acbs`, ACBS V8.00.00, all five tables readable; Query01 158 batch names; Query02 42 run dates for the first batch holding EOD (latest 20081204); Query03 103 steps, all COMPLETED NORMALLY; Current EOD run date 20261126 from the database clock, no steps yet for that batch. `-Quick -Batch ACBSSTDEOD`: 89 run dates, latest 20261124, 28 steps (27 COMPLETED NORMALLY, 1 ABNORMAL COMPLETION). The full launcher (`-Interactive`) parses and passes `-CheckPrerequisites`; it was not run here because it stops the services on ports 8000 and 5173 |
