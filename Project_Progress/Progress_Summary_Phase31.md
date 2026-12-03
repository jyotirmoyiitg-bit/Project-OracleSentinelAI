# Phase 31 Implementation Summary — ACBS EOD database tab

**Status:** Each database that hosts ACBS has an ACBS EOD tab after SessionDB, read as GSYSTEM. It has an Overview and the four EOD Batches options of ACBS Sentinel: batch list, run dates, EOD run history, and Current EOD, with downloads and the LANSA error log. Automated checks pass. The live check passed on MY19C. The tab was checked in a browser against synthetic data for three cases: a database with ACBS, one with the schema but no grant, and one without ACBS.<br>
**Phase specification:** [Phase 31 — ACBS EOD database tab](../Phase_31_ACBS_EOD.md)<br>
**Previous summary:** [Phase 28 — SessionDB](./Progress_Summary_Phase28.md). Phases 29 and 30 are left unused on purpose, for intermediate testing and anything it finds in the ACBS integration.<br>
**Architecture:** [docs/architecture.md](../docs/architecture.md)

Migration head is `0013`: one new table, `acbs_databases`. Four settings were added (Admin, ACBS EOD). New Oracle grants for GSYSTEM: READ on five BSDTADLS tables, only in ACBS databases. Privileged execution stays disabled.

## What was asked

1. Bring ACBS EOD into Oracle Sentinel as an option at the database level, while ACBS Sentinel can still run on its own.
2. A database hosts ACBS when it has the BSDTADLS schema, with the ACBS version in `BSDTADLS.J_SYSPF` (`J_EAFI`, `J_EAGI`, `DSBLXI`, `DSBLYI`; for example V8 00 00).
3. Use GSYSTEM for everything in the integrated version, with no second account.
4. Build a new module for Oracle Sentinel. The existing `ACBSEOD/` stays independent, to be removed and spun off as a separate tool.
5. Number the phase 31, leaving 29 and 30 for intermediate testing.

## What changed

| Area | Change |
|---|---|
| ACBS check | Three fixed statements on one read-only session: BSDTADLS in `DBA_USERS`, the version from `J_SYSPF`, and which of the five ACBS tables GSYSTEM can read. Result `acbs`, `no_access` or `not_acbs`, stored per database and checked again after `ACBS_DETECT_HOURS` (24) or on Check again |
| Readings | Query01, Query02 and Query03 from ACBS Sentinel unchanged: ordered and capped, with the batch name and run date checked and bound (as CHAR for Query03). Current EOD takes today from the database clock. Every session runs `SET TRANSACTION READ ONLY` |
| API | `/api/v1/databases/{id}/acbs` (check), `/acbs/check`, `/batches`, `/run-dates`, `/eod-run-history`, `/eod-run-history/export` (CSV, Excel, PDF), `/current-eod`, `/error-log` (PUT, `config.write`), `/error-log/test` (`config.write`), `/step-error-log` |
| Roles | Every role reads the tab and downloads. Error log entries for roles other than administrator have no OS User, no Job Number, no raw entry, and no path. Check again, downloads and error log actions are audited |
| License | The router needs ACBS Sentinel in the key as well as Oracle Sentinel (`acbs_licensed()`). An Oracle-only key keeps the tab off. `exports` and `error_log` are checked per endpoint |
| Portal | ACBS EOD tab after SessionDB, shown only when the key has ACBS Sentinel and the database has the schema. Overview: status, version and its parts, readable tables, Check again, and the error log path. Views 1 to 4 ported from ACBS Sentinel |
| Settings | `acbs_detect_hours`, `acbs_error_log_roots` (allowed share folders, editable by an administrator), `acbs_error_log_read_mb`, `acbs_error_log_date_order` |
| Oracle scripts | `05_grant_acbs_gsystem.sql`: READ on `J_SYSPF`, `J_SYRB`, `J_SYRL`, `J_SYRS`, `J_CTDE`. It refuses to run without BSDTADLS. `06_revoke_acbs_gsystem.sql` removes the grants |
| Live check | `test_real_phase31\Verify_Phase31_Real.ps1`, built like the Phase 28 launcher: Docker PostgreSQL, migrations, sign-in, the alias registered, ACBS checks through the API (including a temporary operator), then the portal. `-Interactive` opens the ACBS EOD tab; `-Quick` runs the readings only |
| ACBS Sentinel | Not changed. Nothing in Oracle Sentinel imports from `ACBSEOD/` |

## Files

- Backend (new): `backend/src/sentinel/acbs/` (`queries.py`, `reader.py`, `service.py`, `synthetic.py`, `errorlog.py`, `exports.py`), `api/v1/acbs.py`, `alembic/versions/0013_acbs.py`
- Backend (changed): `main.py`, `licensing.py`, `config/settings.py`, `config/store.py`, `persistence/models.py`
- Frontend (new): `frontend/src/acbs/` (`AcbsPage.tsx`, `AcbsOverview.tsx`, `AcbsOptions.tsx`, `EodRunGrid.tsx`, `StepLogDialog.tsx`, `useAcbsTab.ts`, `acbsLicense.ts`, `useReading.ts`, `types.ts`, `acbs.css`)
- Frontend (changed): `App.tsx`, `api.ts`, `components/DatabaseTabs.tsx`, `test-setup.ts`
- Scripts: `scripts/oracle/05_grant_acbs_gsystem.sql`, `06_revoke_acbs_gsystem.sql`, `scripts/oracle/README.md`
- Tests: `backend/tests/acbs/test_phase31_acbs.py` (new), `backend/tests/test_oracle_permission_scripts.py`, `backend/tests/test_migrations.py`, `frontend/src/Phase31.test.tsx` (new)
- Live check: `test_real_phase31/Verify_Phase31_Real.ps1`, `real_runtime.py`, `real_check.py`, `.env` (copied from Phase 28, not committed)
- Docs: `Phase_31_ACBS_EOD.md`, `docs/architecture.md`, `docs/operations-runbook.md`, `licensing/README.md`

## Verification

| Check | Result |
|---|---|
| Backend | 653 passed, 1 skipped (23 new ACBS tests, plus grant script checks) |
| Frontend | 101 passed (7 new); TypeScript clean |
| Ruff, mypy | Clean on new and changed backend files |
| Launcher | Parses; `-CheckPrerequisites` passes. The full run was not done here, because it stops the services on ports 8000 and 5173 |
| Live, MY19C | Passed: ACBS V8.00.00, all five tables readable; 158 batch names; 42 run dates for the first batch holding EOD; Query03 103 steps, all COMPLETED NORMALLY; Current EOD run date 20261126 from the database clock. `-Quick -Batch ACBSSTDEOD`: latest run 20261124, 28 steps, 1 ABNORMAL COMPLETION |
| Browser (synthetic) | ACBS database: tab, Overview, batch list, run dates, EOD run grid, PDF download. Schema without grant: Overview only, naming the grant. No ACBS: no tab |

## Also in the working tree

The license keys work, before Phase 31, has no phase number. One signed key decides what runs in Oracle Sentinel and ACBS Sentinel: full, Oracle only, ACBS only, trials, and custom feature lists. See `licensing/README.md`. Nothing is committed.

## Open decisions

- The tab shows on a database that has the schema but no grant, so it can name the grant to run.
- Non-administrators see error log entries without OS User, Job Number, or the raw entry.
- The four views read when opened and on Read again, not on the portal refresh.
- Error log paths saved in ACBS Sentinel were not carried over. They are entered again on each database's Overview.
