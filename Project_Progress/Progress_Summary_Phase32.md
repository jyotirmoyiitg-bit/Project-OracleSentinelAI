# Phase 32 Implementation Summary — Faster database tabs on remote links

**Status:** Database tabs open again at once, and Oracle readings cost far fewer round trips. Three changes were made together:
- The portal keeps each tab's last reading.
- The API keeps a small pool of Oracle connections per database.
- A tab's readings run at the same time.

Automated checks pass. The live quick check passed on MY19C, and the browser check passed on synthetic data.<br>
**Phase specification:** [Phase 32 — Faster database tabs on remote links](../Phase_32_Faster_Tabs.md), written before the code changes.<br>
**Previous summary:** [Phase 31 — ACBS EOD database tab](./Progress_Summary_Phase31.md)<br>
**Architecture:** [docs/architecture.md](../docs/architecture.md)

Migration head stays `0013`. Three settings were added (Admin, Oracle section). There are no new Oracle grants and no SQL changes. Privileged execution stays disabled.

## What was asked

1. Against a remote database (about 300 ms per round trip, 21 hops through a VPN), GraphDB, MemoryDB and the other tabs were slow to open. They were just as slow when switching back to a tab loaded a moment earlier.
2. Make changes 1, 2 and 3 of the recommendation together as Phase 32:
   - keep each tab's last reading in the portal;
   - keep Oracle connections open in the backend;
   - use fewer round trips per tab.
3. Write the phase document first, with the issue and the choices explained, so any coding agent can follow it.
4. Running the tool close to the databases is left for the user to explore. This phase should at least make the portal feel fast.

## Root cause

| Cause | Effect at 300 ms |
|---|---|
| Every tab is unmounted on switch and keeps nothing | Every opening read Oracle again |
| A new Oracle logon for every request (no pool) | About 2–2.5 s per request |
| A tab's statements ran one after another, with two round trips each | About 4 s for MemoryDB's 7 readings |

## What changed

| Area | Change |
|---|---|
| Portal | `readingCache.ts` keeps the last reading per database and view, in page memory only:<br>- at most 40 entries, cleared on sign-out and when a database is removed<br>- a view opened again draws at once<br>- Oracle is read again only after 30 s, or on refresh<br>Applies to `DatabaseView` (MemoryDB, StorageDB, ParameterDB, AlertDB, SessionDB, ACBS status), GraphDB, WaitDB and the ACBS views 1–3 |
| Pool | `adapters/oracle/pool.py`: one python-oracledb pool per database and account.<br>- Size: min 0, at most `oracle_pool_max` (4)<br>- Unused connections close after `oracle_pool_idle_seconds` (300)<br>- A connection idle over 60 s is checked before use; TCP keepalive is on<br>- Statement cache: 20<br>- Every connection is rolled back on release and tagged on acquire<br>- All pools close when the API stops |
| Who uses the pool | GraphDB, WaitDB and the database section endpoints (through `pooled_reader`), the selected statement, and ACBS EOD. The scheduler, collector, agents, copilot tools, registration test and privileged work keep their own logons |
| Round trips | A tab's readings run at the same time (`asyncio.gather`), each on its own pooled connection. Up to 500 rows (ACBS: 1,000) come back with the execute itself |
| Switch | `oracle_pool_enabled=false` restores one logon per request |
| Live check | `test_real_phase32\Verify_Phase32_Real.ps1`:<br>- `-Quick` times every tab reading before, first and warm, in process<br>- the full run times each endpoint twice through the API, and `-Interactive` then opens GraphDB |

## Found during the live check

The first live run failed: about half the pooled readings ended with DPY-4011, meaning the server closed the connection.

The cause was setting `client_identifier` to an empty string on release. On MY19C, that makes the server drop the session.

The fix: the pool now only rolls back on release. On every acquire it tags the session with non-empty values (module "Oracle Sentinel", action "Portal reading"). A test guards this.

## Files

- **Backend (new):** `backend/src/sentinel/adapters/oracle/pool.py`
- **Backend (changed):**
  - `adapters/oracle/activity.py`: `pooled_reader`, rows per round trip
  - `api/v1/graph.py`
  - `graph/memory.py`, `storage.py`, `activity.py`, `waits.py`, `wait_activity.py`: readings gathered
  - `graph/session_sql.py`
  - `acbs/reader.py`
  - `config/settings.py`, `config/store.py`
  - `main.py`: pools closed at shutdown
- **Frontend (new):** `frontend/src/readingCache.ts`
- **Frontend (changed):** `components/DatabaseView.tsx`, `GraphPage.tsx`, `WaitPage.tsx`, `acbs/useReading.ts`, `acbs/AcbsOptions.tsx`, `App.tsx`, `test-setup.ts`
- **Tests:**
  - new: `backend/tests/test_phase32_pool.py`, `frontend/src/Phase32.test.tsx`
  - changed: `backend/tests/api/test_graph.py`, `backend/tests/acbs/test_phase31_acbs.py`, `backend/tests/graph/test_phase25_sections.py`, `frontend/src/Phase25.test.tsx`
- **Live check:** `test_real_phase32/Verify_Phase32_Real.ps1`, `real_runtime.py`, `real_check.py`, `.env` (copied from Phase 31; not committed)
- **Docs:** `Phase_32_Faster_Tabs.md`, `docs/architecture.md`, `docs/operations-runbook.md`

## Verification

| Check | Result |
|---|---|
| Backend | 665 passed, 1 skipped (11 new pool and parallel-reading tests) |
| Frontend | 108 passed (7 new); TypeScript clean |
| Ruff, mypy | Clean on new and changed files |
| Browser (synthetic, spare ports) | Going back within 30 s sent no new requests and drew at once. After 30 s a tab drew at once from its kept reading and read again in the background. Checked on MemoryDB, GraphDB, WaitDB and ACBS Batch Job History |
| Live `-Quick`, MY19C | Nine tab readings: 0.34 s before, 0.14 s warm (59% less), with 4 pooled connections. MY19C is close to this machine. On the 300 ms link the logon alone is about 2 s, so the saving there should be much larger |
| Full launcher | Parses; `-CheckPrerequisites` passes. Not run here, because it stops the services on ports 8000 and 5173 |

## Open decisions

- The 30 s fresh window is fixed, matching the default refresh. It does not follow the portal's refresh setting.
- The pool holds at most 4 GSYSTEM sessions per database while someone uses the portal, and they close after 5 minutes idle. A site that objects can switch the pool off.
- The scheduler and agents still log on for each run. Pooling them would keep sessions open on every database in the fleet.
- Running the backend or a collector inside the remote network is the long-term fix; it was not part of this phase.
