# Phase 32 — Faster database tabs on remote links

**Phase:** 32
**Status:** Implemented (this document was written before the code changes; section 11 records what changed while building it)
**Prerequisites:** [Phase 31 — ACBS EOD database tab](Phase_31_ACBS_EOD.md)

## 1. What was reported

The user runs Oracle Sentinel on their own machine against a remote database. On that link the database tabs are slow:

- GraphDB takes a long time to load and draw the first time it is opened.
- Switching to MemoryDB takes a long time again.
- **Switching back to GraphDB still takes a long time**, although it was loaded a moment earlier. The same happens on every tab.

The user expects the first opening to take some time, but not the second. The slowness is seen only against the remote database.

**The network.** The user's trace route to the remote database host has 21 hops. The first hop (a VPN gateway) already answers in about 189 ms, and the last hops in about 300 ms. So every request and its reply between the backend and Oracle costs about **300 ms**.

**What the user asked for in this phase:** the three application changes below, done together. Running the backend or a collector close to the databases is the long-term fix; the user will look at it separately. This phase must at least make the portal *feel* fast.

## 2. Why it is slow (root cause)

Nothing is kept between tabs, and every Oracle reading pays the 300 ms many times over.

### 2.1 The portal forgets every tab

Each tab is a React page that is **unmounted** when another tab is chosen (`App.tsx` renders one page per route). On mount it loads everything again:

| Page | File | What it does on every mount |
|---|---|---|
| MemoryDB, StorageDB, ParameterDB, AlertDB, SessionDB, ACBS EOD | `frontend/src/components/DatabaseView.tsx` | Calls `getTarget(id)`, then the section's `load` function. Its state lives in `useState` only |
| GraphDB | `frontend/src/GraphPage.tsx` | `getGraphShell` → `getFleet` → `getTarget`, then `getGraphMemory`, `getGraphStorage`, `getGraphActivity` (+ `getGraphHistory` and a quick second activity reading for rates) |
| WaitDB | `frontend/src/WaitPage.tsx` | `getFleet` → `getTarget`, then `getGraphWaits`, `getWaitActivity`, `getGraphHistory` |
| ACBS EOD views 1–4 | `frontend/src/acbs/useReading.ts` | Each view reads when it is shown |

The calls to the backend itself are cheap (the backend runs locally and reads PostgreSQL). The expensive ones are those that read Oracle: `/graph/memory`, `/graph/storage`, `/graph/activity`, `/graph/waits`, `/wait/activity`, `/memory/sga`, `/storage/tablespaces`, `/parameters`, `/alert-log`, `/sessions`, and the ACBS endpoints.

### 2.2 The backend logs on to Oracle for every request

`backend/src/sentinel/adapters/oracle/connection.py`, `OracleConnectionManager.connect()`, calls `oracledb.connect()` each time (python-oracledb **thin** mode, no pool), and sets `stmtcachesize = 0`.

- `api/v1/graph.py` `_picture()` opens a `shared_reader` (`adapters/oracle/activity.py`) per request: **one new logon per endpoint call**.
- GraphDB calls three Oracle endpoints at once, so it logs on three times.
- `acbs/reader.py` `OracleReader.read()` logs on once per ACBS reading.
- `graph/session_sql.py` logs on once per statement reading.

A thin-mode logon (TCP connect, TNS connect, authentication, session set-up) takes roughly **6–8 round trips: about 2–2.5 s at 300 ms**.

### 2.3 Each tab runs its statements one after another

Inside one request the loaders read their questions ("kinds") in a `for` loop, one statement after the other:

- `graph/memory.py` `load_memory()`: 7 kinds.
- `graph/storage.py`, `graph/activity.py`, `graph/wait_activity.py`, `graph/waits.py`: also loops.

`collect_rows()` in `adapters/oracle/activity.py` runs `cursor.execute()` and then `cursor.fetchall()`. With the driver defaults (`prefetchrows = 2`, `arraysize = 100`), that is **about 2 round trips per statement**: the execute brings 2 rows, and the fetch brings the rest.

### 2.4 Estimated cost of one MemoryDB opening

| Step | Round trips | At ~300 ms |
|---|---|---|
| Logon | ~6–8 | ~2–2.5 s |
| 7 statements, one after another, ~2 round trips each | ~14 | ~4 s |
| **Total** | | **~6–7 s, every time the tab opens** |

These figures are estimates from the trace route and the code, not measurements. Section 9 says how to measure them.

## 3. The three changes

| # | Change | What the user notices | Where |
|---|---|---|---|
| 1 | **Portal keeps each tab's last reading** and shows it at once when the tab is opened again, then reads again in the background if it is older than 30 s | Switching back is instant | Frontend |
| 2 | **Backend keeps Oracle connections open** in a small pool per database for the portal's readings | Every reading after the first saves the ~2–2.5 s logon | Backend |
| 3 | **Fewer round trips per tab**: a tab's statements run at the same time on pooled connections, and the first reply carries all the rows | A tab costs about one statement's time instead of the sum | Backend |

Expected effect (estimates):

| Case | Today | After Phase 32 |
|---|---|---|
| First opening of a tab, first tab of the session | ~6–7 s | ~3 s (logon + one round of statements) |
| First opening of another tab, connections already open | ~6–7 s | ~0.6–1.5 s |
| Opening a tab again within 30 s | ~6–7 s | Instant, no Oracle reading |
| Opening a tab again after 30 s | ~6–7 s | Instant (last reading shown), fresh reading arrives ~0.6–1.5 s later |

## 4. Change 1 — the portal keeps the last reading of each tab

### 4.1 Decisions

| Question | Decision | Why |
|---|---|---|
| Where is it kept? | In memory, in a module-level store (`frontend/src/readingCache.ts`). Not `localStorage` | Readings can hold SQL text and session details that only an administrator may see. They must not outlive the page or the sign-in |
| What is the key? | `section:databaseId[:extra]`, for example `MemoryDB:3f2c…`, `graph-memory:3f2c…`, `acbs-eod-run:3f2c…:ACBSSTDEOD:20261124` | One entry per database, tab and choice |
| When is it cleared? | On sign-out, on a page reload (memory only), and when a database is removed. At most **40 entries**; the least recently used entry goes first | Bounded memory; nothing survives a change of user |
| When is Oracle read again on opening? | If the kept reading is **younger than 30 s**: not at all. Otherwise the kept reading is shown at once and a fresh reading starts in the background | 30 s matches the portal's default refresh ("Every 30 sec") |
| What does Refresh do? | The refresh button and the portal's refresh timer **always** read Oracle, as today | The user stays in control of freshness |
| How does the user know it is a kept reading? | The heading's existing "Collected HH:MM:SS" time shows when it was read. While the background reading runs, the top bar's refresh indicator turns as it does today (`onRefreshStatus(true, …)`) | No new wording needed; the time is already on every tab |
| What if the background reading fails? | The kept reading stays on the page and the error is shown as today (`pictureError` in `DatabaseView`) | A failed refresh already keeps the picture in `DatabaseView` |

### 4.2 Files

**New: `frontend/src/readingCache.ts`.** A small store with no React dependency:

```ts
export const FRESH_MS = 30_000
export const MAX_ENTRIES = 40
export type Kept<T> = { value: T; at: number }            // at = Date.now() when it was read
export function keptReading<T>(key: string): Kept<T> | null       // marks the entry as recently used
export function keepReading<T>(key: string, value: T): void
export function isFresh(kept: Kept<unknown> | null, now = Date.now()): boolean   // now - at < FRESH_MS
export function forgetReadings(prefixOrDatabaseId?: string): void  // no argument = everything
```

A `Map` keeps insertion order. On `keptReading`, delete and re-set the key to mark it recent. On `keepReading`, evict the first keys while `size > MAX_ENTRIES`.

**`frontend/src/components/DatabaseView.tsx`** (MemoryDB, StorageDB, ParameterDB, AlertDB, SessionDB, the ACBS status):
- Key: `` `${eyebrow}:${databaseId}` ``.
- Initial state: if a kept reading exists, start with `picture` set to it and `loading` set to false.
- The target details (`getTarget`) are kept too, under `target:${databaseId}`, so the heading draws at once.
- In the load effect:
  - On the first run (`reloadKey === 0`) with a fresh kept reading, skip the Oracle call. Still call `onRefreshStatus(false, refresh)`.
  - With a stale kept reading, keep it on screen, set `pending`, and load.
  - On a refresh (`reloadKey > 0`), always load.
  - After every successful load, call `keepReading`.
- A 403 or 404 must still replace the kept picture with the error state (forget the entry).

**`frontend/src/GraphPage.tsx`:**
- Keep `graph-memory:${id}`, `graph-storage:${id}` and `graph-activity:${id}`.
- Keep the rate sample (`rateSample.current`) under `graph-rate:${id}`, so rates still show at once on return.
- On mount with a target, show the kept pictures. Read again only when they are stale, or when the user or the timer refreshes. When all three are fresh, skip the readings and the quick second sample.
- `graph-memory:${id}` is the same `/graph/memory` reading that MemoryDB's `loadMemory` asks for. MemoryDB keeps its own combined entry; sharing the two is not needed.
- Keep the fleet list (`fleet`) and the target (`target:${id}`) so the selector and heading draw at once. They still reload in the background, because they come from PostgreSQL and are cheap.

**`frontend/src/WaitPage.tsx`:** the same for `wait-events:${id}`, `wait-activity:${id}` and its rate sample, if it has one.

**`frontend/src/acbs/useReading.ts`:** an optional `cacheKey` argument. When it is given, the hook works like `DatabaseView`: kept value at once, Oracle read again only when stale or when `keys` change because of a new choice. The ACBS panels pass keys built from their database, batch and run date. Current EOD's own timer always reads.

**`frontend/src/App.tsx`:**
- `signOut` calls `forgetReadings()`.
- Deleting a database calls `forgetReadings(id)`. The match is on any key that contains `:${id}`.

**Tests (new `frontend/src/Phase32.test.tsx`):**
- Opening MemoryDB, switching away and back within 30 s calls the loader once.
- After 30 s (fake timers), it shows the kept reading at once and calls the loader again.
- Refresh always calls the loader.
- Sign-out clears the store.
- The 41st entry evicts the oldest.
- A 403 on the background reading replaces the kept picture with the error state.

## 5. Change 2 — the backend keeps Oracle connections open

### 5.1 Decisions

| Question | Decision | Why |
|---|---|---|
| Which readings use the pool? | **Only the portal's interactive readings:** the endpoints in `api/v1/graph.py` (through `_picture`), `graph/session_sql.py` (selected statement), and `acbs/reader.py` | These are what the user waits for |
| Which keep their own connection, as today? | The collector and alert runner (`adapters/oracle/adapter.py`), the graph history sampler (`graph/history.py`), agents, the MCP server, the registration connection test (it passes a username and password), and privileged execution | Otherwise every database in the fleet would hold sessions open all the time; the scheduler is not waited on by a person; and privileged work must stay separate |
| Pool key | `(tns_alias, username, sha256(password)[:16], tns directory)` | A changed password or `TNS_ADMIN` gets a new pool. The password itself is never stored in the key |
| Size | `min = 0`, `max = ORACLE_POOL_MAX` (default **4**), `increment = 1` | No sessions on a database nobody is looking at. Four in parallel is enough for one page and keeps the load on a production database small |
| Idle connections | Closed after `ORACLE_POOL_IDLE_SECONDS` (default **300**, the pool's `timeout`). A pool with no connections for 30 minutes is dropped from the registry | A tab left open with a 30 s refresh keeps its connections. A closed tab releases them within 5 minutes |
| Dead connections (VPN drop, firewall idle cut) | `ping_interval = 60`: the pool checks a connection idle for over 60 s before handing it out (one round trip) and replaces it if it is dead. Also `expire_time = 2` (minutes) on the DSN parameters, so TCP keepalive probes stop firewalls cutting idle sessions | A dead pooled connection must not turn into an error on the page |
| Waiting for a free connection | `getmode = POOL_GETMODE_TIMEDWAIT`, `wait_timeout = ORACLE_CONNECTION_TIMEOUT × 1000` ms | No endless wait; the error is "unavailable" as today |
| Session state between uses | Before release, always `rollback()`. On every acquire, set `call_timeout` and tag the session again: module "Oracle Sentinel", action "Portal reading" (ACBS then sets its own action). Tags are **overwritten, never set to an empty string** | ACBS uses `SET TRANSACTION READ ONLY`, which the rollback ends. On the live MY19C (19c), setting `client_identifier = ""` made the server close the connection (DPY-4011), so tags must not be emptied (section 11) |
| Statement cache | `stmtcachesize = 20` on pooled connections (it is 0 today) | Repeated statements re-use their cursor. The old "disable for read-only" comment gave no reason |
| Switch | `ORACLE_POOL_ENABLED` (default **true**). When false, everything behaves as before Phase 32 | A safe way back if a site's DBA objects to idle sessions |
| Shutdown | All pools are closed in the FastAPI lifespan `finally` | No sessions left behind |
| Synthetic mode | No pool; synthetic readers are used as today | Tests and previews do not need Oracle |

### 5.2 Files

**`backend/src/sentinel/adapters/oracle/pool.py` (new):**

```python
class PoolRegistry:
    """One python-oracledb pool per (alias, user, password fingerprint, TNS directory). Thread-safe."""
    def acquire(self, settings: Settings, alias: str) -> oracledb.Connection: ...   # pool.acquire(); call_timeout; module/action
    def release(self, connection: oracledb.Connection) -> None: ...                 # rollback, pool.release()
    def close_all(self) -> None: ...
    def stats(self) -> list[dict[str, object]]: ...   # alias, opened, busy (for logs/tests; no secrets)

REGISTRY = PoolRegistry()

@contextmanager
def pooled_connection(settings: Settings, alias: str) -> Iterator[oracledb.Connection]:
    """A connection from the pool, or a new one when ORACLE_POOL_ENABLED is false."""
```

- Build each pool with `oracledb.create_pool(...)`, using the same user, password resolution (`OracleConnectionManager._resolve_password`), `dsn=alias`, `config_dir` and `tcp_connect_timeout` as `connect()`.
- Use a `threading.Lock` around the registry dict.
- Endpoints are sync `def` and run in FastAPI's thread pool, so use the **sync** pool API.

**`backend/src/sentinel/adapters/oracle/activity.py`:**
- New `pooled_reader(settings, alias)` async context manager, used by `api/v1/graph.py` `_picture()` instead of `shared_reader`. `shared_reader` stays for the history sampler and the MCP server.
- When `ORACLE_POOL_ENABLED` is false, `pooled_reader` simply delegates to `shared_reader` (one logon per request; its reader runs in the event loop, so gathered readings use that one connection in turn).
- `pooled_reader` first proves the logon with one acquire and release, so a database that is down fails once, not once per reading. That failure becomes `ActivityUnavailable` for every reading, as in `shared_reader` today.
- Each reading then acquires its own connection, runs `collect_rows` in `asyncio.to_thread`, and releases. This is what lets change 3 run readings in parallel.

**`backend/src/sentinel/graph/session_sql.py`:** use `pooled_connection` instead of `manager.connection_context`.

**`backend/src/sentinel/acbs/reader.py`:** use `pooled_connection`. Keep `SET TRANSACTION READ ONLY`, set its action ("ACBS EOD reading"), and `rollback()` before release (the registry also does it).

**`backend/src/sentinel/config/settings.py`** and **`config/store.py`** (Admin, "Oracle" section): `oracle_pool_enabled: bool = True`, `oracle_pool_max: int = 4` (1–16), `oracle_pool_idle_seconds: int = 300` (30–3600).

**`backend/src/sentinel/main.py`:** call `REGISTRY.close_all()` in the lifespan `finally`.

**Tests (new `backend/tests/test_phase32_pool.py`):** monkeypatch `oracledb.create_pool` with a fake pool.
- Two acquires for the same alias create one pool.
- A changed password creates a second pool.
- `release` rolls back; `acquire` tags module and action; the client identifier is never emptied.
- `ORACLE_POOL_ENABLED=false` calls `oracledb.connect` instead.
- `close_all` closes every pool.
- A failed logon in `pooled_reader` makes every reading unavailable and tries to log on once.
- The scheduler path (`shared_reader`, `adapter.py`) does not touch the registry.

## 6. Change 3 — fewer round trips per tab

### 6.1 Decisions

| Question | Decision | Why |
|---|---|---|
| Rows in the first reply | In `collect_rows` and `collect_bound_rows`: `cursor.prefetchrows = 500` and `cursor.arraysize = 500` before `execute` | Every fixed reading is capped well under 500 rows, or is fine with one more round trip. Execute + fetch becomes one round trip |
| ACBS readings | `cursor.prefetchrows = cursor.arraysize = 1000` in `OracleReader._run` | Query03 can return up to 5,000 steps; most runs have under 1,000 |
| Statements of one tab | Run concurrently with `asyncio.gather`. Each kind is a separate reading on its own pooled connection (section 5). Concurrency is capped by the pool size | One round of round trips instead of the sum |
| Order of results | `asyncio.gather` keeps the order of its arguments, so the `assemble(...)` calls are unchanged | No change to what is shown |
| One failed reading | Each `_read` already turns access and unavailable errors into a note. `gather` is called with those wrapped calls, so one failure does not cancel the others | Same behaviour as today: one failed card does not clear the page |
| Synthetic mode | `gather` over the synthetic reader too | Same code path in tests |
| ACBS | Its statements are already few per request (detection: 3). They stay sequential on one connection, because they share one read-only transaction | Not worth splitting |

### 6.2 Files

Replace the sequential `for kind in (...)` loops with `asyncio.gather` in:
- `graph/memory.py` `load_memory`
- `graph/storage.py` (the loop near line 551)
- `graph/activity.py` (near line 235)
- `graph/waits.py` (near line 119)
- `graph/wait_activity.py` (near line 421)

The pattern:

```python
kinds = ("get_sga_components", "get_pga_status", ...)
results = await asyncio.gather(*(_read(settings, alias, kind, source) for kind in kinds))
groups = [rows for rows, _ in results]
notes = [note for _, note in results]
```

`graph/history.py` `_read_all` (the scheduler) stays sequential on its single `shared_reader` connection, because that connection must not be used from two threads.

**Thread safety:** a python-oracledb connection must not be used by two threads at once. `pooled_reader` gives each reading its own connection. The old `shared_reader` hands one connection to all readings, so it must only be used sequentially. Write this rule in its docstring.

**Tests (add to `backend/tests/test_phase32_pool.py`):**
- With a fake reader that sleeps 0.2 s per kind, `load_memory` over 7 kinds finishes in under 0.5 s.
- The result equals the sequential result.
- One kind raising `ActivityUnavailable` still returns the others.
- `collect_rows` sets `prefetchrows` and `arraysize` before `execute` (fake cursor records the order).

## 7. What does not change

- No SQL text changes. All readings remain the same fixed, read-only statements.
- Roles, audit, licence checks and what each role sees are unchanged.
- The scheduler, collector, agents, copilot, MCP server, registration test and privileged execution keep their own connections.
- No migration. Alembic head stays `0013`.
- `ACBSEOD/` is not changed.

## 8. Risks and how they are handled

| Risk | Handling |
|---|---|
| Idle GSYSTEM sessions on production databases | At most `ORACLE_POOL_MAX` per database, only while someone uses the portal, and closed after 5 minutes idle. Off with `ORACLE_POOL_ENABLED=false` |
| A pooled connection dies on the VPN | `ping_interval` replaces it before use; `expire_time` keeps it alive through firewalls |
| Session state leaking between readings | `rollback()` and tag reset on every release |
| Up to four parallel readings on one database | Each is the same light dictionary-view query as today; they just run at the same time. Capped by the pool |
| Showing a kept reading after the role changed | The store is cleared on sign-out and lives only in the page's memory |
| A kept reading looks current | The "Collected HH:MM:SS" time is on every tab, and a stale reading is refreshed at once in the background |

## 9. How to verify

**Automated:**
- `backend`: `pytest` (full suite plus `tests/test_phase32_pool.py`); ruff and mypy clean.
- `frontend`: `npx vitest run` (plus `src/Phase32.test.tsx`); `npx tsc --noEmit` clean.

**Live:** `test_real_phase32\Verify_Phase32_Real.ps1`, built like the Phase 31 launcher.

- `-Quick` (in process; no Docker, PostgreSQL, sign-in or portal; stops nothing) times every tab reading three ways: **before** (pool off: one logon per call, as before Phase 32), **first** (pool on, opening connections) and **warm** (pool on, connections open). It passes when the warm total is below the before total and the pool never holds more than `ORACLE_POOL_MAX` connections.
- The full run (Docker PostgreSQL, migrations, sign-in, alias, then the API) calls each Oracle endpoint twice: `/graph/memory`, `/graph/storage`, `/graph/activity`, `/graph/waits`, `/wait/activity`, `/memory/sga`, `/storage/tablespaces`, `/parameters`, `/sessions`, `/acbs`. Every call must answer HTTP 200 and the second round must be faster in total. `-Interactive` then opens the portal on GraphDB so the user can switch tabs and see that switching back is instant. Like Phase 31, it stops whatever listens on ports 8000 and 5173.

```powershell
.	est_real_phase32\Verify_Phase32_Real.ps1 -TnsAlias MY19C -Quick
```

```powershell
.	est_real_phase32\Verify_Phase32_Real.ps1 -TnsAlias MY19C -Interactive
```

**Browser:** open MemoryDB, then GraphDB, then MemoryDB again within 30 s. The network panel shows no second `/memory/sga` request.

## 10. Not included

- Running the backend or a collector inside the remote network (the long-term fix; the user will look at it separately).
- A shared backend cache across users (one more layer; change 1 already removes repeated readings for one user).
- Pre-reading other tabs before they are opened.
- Changing the SQL of any reading to combine several into one statement.

## 11. What changed while building it, and results

| Item | Note |
|---|---|
| Empty session tags | The first live run failed: about half the pooled readings ended with DPY-4011 ("the database or network closed the connection"). Isolated on MY19C: setting `client_identifier = ""` on a pooled connection makes the server drop it. The registry now only rolls back on release, and tags every acquire with non-empty values |
| Kept-reading keys | GraphDB keeps one bundle per database (`graph:{id}`: memory, storage, activity, rates and the rate sample) and WaitDB one (`wait:{id}`), instead of one key per reading. The target is `target:{id}`, shared by every tab; the database lists are `graph-databases` and `wait-databases` |
| First opening vs refresh | `DatabaseView` treats `reloadKey === 0` as the opening, so React StrictMode's second effect run does not count as a refresh. `useReading` remembers the keys of its last run for the same reason. Current EOD (its own timer) and the error-log dialog are not kept |
| Tests that reopen a tab | `test-setup.ts` clears the kept readings before every test. One Phase 25 test that opens MemoryDB twice now clears them between its two openings |
| Older backend tests | `test_pictures_share_one_oracle_session_per_request` runs with the pool off (the old one-logon path). `test_failed_logon_reports_every_card_and_does_not_error` runs both with and without the pool. The ACBS account test checks the pool is created for GSYSTEM |

**Results (2026-11-26):**

| Check | Result |
|---|---|
| Backend | 665 passed, 1 skipped. New: `backend/tests/test_phase32_pool.py` (11 tests) |
| Frontend | 108 passed, including `frontend/src/Phase32.test.tsx` (7 tests); TypeScript clean |
| Ruff, mypy | Clean on every new and changed file (older warnings in untouched files remain) |
| Browser (synthetic data, spare ports 8010/5180) | MemoryDB → GraphDB → MemoryDB → GraphDB within 30 s: one `/memory/sga` and one `/graph/storage` request in total; going back drew at once. After 32 s: MemoryDB drew at once and read again in the background (one more request). WaitDB and ACBS Batch Job History: no second request within 30 s |
| Live `-Quick` on MY19C (a nearby database, not the 300 ms one) | Total of nine tab readings: before 0.34 s, first 0.19 s, warm 0.14 s (59% less). Four pooled connections at the end (max 4). On the 300 ms link the logon alone is about 2 s, so the saving there should be far larger; run `-Quick` against that alias to measure it |
| Full launcher (`-Interactive`) | Parses and passes `-CheckPrerequisites`. Not run here, because it stops the services on ports 8000 and 5173 |
