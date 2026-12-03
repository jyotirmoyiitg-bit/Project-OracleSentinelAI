# 05 — How to

All commands are PowerShell (Windows 11), run from the repository root unless a block starts with `cd`. The Python environment is `.\.venv` at the root (Python 3.14).

## Run the app

```powershell
docker compose up -d postgres redis
```

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".\backend[dev]"
```

```powershell
.\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini upgrade head
```

```powershell
.\.venv\Scripts\python.exe -m uvicorn sentinel.main:app --host 127.0.0.1 --port 8000
```

```powershell
cd frontend; npm ci; npm run dev
```

- The portal is at `http://localhost:5173` and the API docs at `http://localhost:8000/docs`.
- Settings come from the root `.env`. **Stored values in `app_config` win over `.env`**: change them in Admin → Configuration.
- Collection needs `SCHEDULER_ENABLED=true`.
- Without Oracle, set `SYNTHETIC_MODE=true`.

## Test, lint, type-check

```powershell
cd backend; ..\.venv\Scripts\python.exe -m pytest -q -p no:warnings
```

```powershell
cd backend; ..\.venv\Scripts\python.exe -m ruff check src tests; ..\.venv\Scripts\python.exe -m mypy src
```

```powershell
cd frontend; npx vitest run; npx tsc --noEmit
```

```powershell
python frontend\scripts\tokenize_colours.py --check
```

- Run one backend file with `-k name` or the file path: `..\.venv\Scripts\python.exe -m pytest -q tests\api\test_phase33_look.py`.
- The backend tests use a migrated test database from `conftest.py`. They need no Oracle, and no Docker unless an integration test asks for it.
- `ruff` and `mypy` have known pre-existing findings in some untouched files. Keep new and changed files clean, and compare with `git stash` if unsure.

## Local PostgreSQL and the CPU model (Phases 34 and 35)

```powershell
.\postgres_local\Setup-LocalPostgres.ps1 -CheckOnly
```

```powershell
.\postgres_local\Setup-LocalPostgres.ps1 -GeneratePassword
```

```powershell
.\llm_local\Prepare-CpuModel.ps1 -ListOnly
```

```powershell
.\llm_local\Test-LocalStack.ps1 -NoDownload
```

- **Running with no model at all:** `.\llm_local\Start-NoLlmRun.ps1 -Interactive` stops a running instance (8000/5173), prepares `.env`, the local PostgreSQL and `app_config`, then starts the API and portal and opens the browser. `-StopOnly` stops them. See `llm_local\README.md` §5.

- **Testing the whole offline stack:** `Test-LocalStack.ps1` checks the database, the model files and the copilot, then puts the settings back (see `llm_local\README.md` §4). `-EnvFile <file>` points it at a scratch `.env` and database.

- **Local PostgreSQL:** set `APP_DB_LOC_POSTGRES=local` (the script does it) and restart the API.
- **CPU model:** run `Prepare-CpuModel.ps1` without `-ListOnly` on a computer with internet. It downloads about 2.1 GB, so **ask the user first**. Then use Admin → Local CPU model → Import from folder → Start.
- **Testing the setup script without a local server:** a `psql.cmd` stand-in that runs `docker exec -i -e PGPASSWORD sentinel-postgres psql %*`, a scratch database and `-EnvFile <scratch>`. Drop the scratch objects afterwards.

## Live checks against real Oracle (`test_real_phaseNN`)

Each phase has a launcher. Typical switches:

```powershell
.\test_real_phase33\Verify_Phase33_Real.ps1 -CheckPrerequisites
```

```powershell
.\test_real_phase33\Verify_Phase33_Real.ps1 -TnsAlias MY19C -Interactive
```

```powershell
.\test_real_phase32\Verify_Phase32_Real.ps1 -TnsAlias MY19C -Quick
```

**What the full launcher does:**

1. Starts Docker PostgreSQL and upgrades the schema.
2. Signs in with the bootstrap admin, then registers and tests the alias.
3. Runs the phase's checks.
4. `-Interactive` opens the portal.

**Cautions:**

- **The full launcher stops whatever listens on ports 8000 and 5173.** An agent must not run it without the user's say-so.
- `-Quick` (where it exists) runs in process and stops nothing.
- Each folder has its own gitignored `.env` (live overrides). The root `.env` supplies credentials.
- **Never print credentials or row data.** Print counts and names only.

## Browser check without disturbing the user

1. Back up `.claude\launch.json` to the scratchpad.
2. Use `backend-preview-alt` (8010) and `frontend-alt` (5180).
   - If the preview password is needed, use a temporary entry instead: uvicorn on 8010 with `AUTH_REQUIRED=false`, `SYNTHETIC_MODE=true`, `SCHEDULER_ENABLED=false`, `AI_ENABLED=false`, and `DATABASE_URL=sqlite:///<scratchpad>\p31_check.db` (migrated and seeded with `DatabaseTarget` rows), with `--app-dir backend/src`.
3. Check the pages, then stop the servers and **restore `launch.json`**.
4. With sign-in off, the caller is an `operator`, so the Admin API answers 403. That is expected.

## Recipes

### Start a new phase (the user's workflow)

1. **Write `Phase_NN_<Title>.md` first:**
   - what was asked (quote the user);
   - the root cause or current state, with file references;
   - the changes, with a decision table (decision, why);
   - files per change;
   - what does not change;
   - risks;
   - how to verify;
   - what is not included;
   - section 11, "What changed while building it, and results", filled in at the end.
2. Implement it, with tests: a backend `tests/.../test_phaseNN_*.py` and a portal `src/PhaseNN.test.tsx`.
3. Run all tests, lint and types, and a browser check for anything visible.
4. Build `test_real_phaseNN` from the previous phase's launcher. Earlier phases used scratchpad builder scripts that copy, replace text and assert no leftovers.
5. Write `Project_Progress/Progress_Summary_PhaseNN.md`. Add a section to `docs/operations-runbook.md` (newest first) and to `docs/architecture.md`.
6. Update `coding-summary/01-state.md` and `06-decisions.md`.
7. Do not commit unless asked. Phase numbers 29 and 30 are unused on purpose. Continue from the latest phase number.

### Add a read-only Oracle reading

1. Add the SQL as a constant and a `FixedQuery(source, sql, object_name, required=..., binds=())` entry under a new name in `adapters/oracle/activity.py` `CATALOG`.
   - Collection probes go in `readings.py` and `probes.py` instead.
   - ACBS statements go in `acbs/queries.py`.
2. Use fixed SQL only. Binds are allowed only for whole numbers or Oracle-returned identifiers (`bind_value_allowed`), and must be bounded with `FETCH FIRST n ROWS ONLY` or an equivalent.
3. Add synthetic rows so tests and preview work. Each loader in `graph/` has its own `_synthetic_reader(settings, alias, kind)` (for example `graph/memory.py`, `graph/storage.py`). Collection probes use `adapters/oracle/synthetic.py`.
4. Grant any new object in `scripts/oracle/02_grant_readonly_monitoring.sql` (and the verify and revoke scripts). `tests/test_oracle_permission_scripts.py` checks this.
5. Decide which columns are admin-only (`platform.read`) and mask them for others.
6. Run it once against a real database, printing counts only, before trusting it.

### Add a database tab

1. **Backend:**
   - Write a loader in `graph/` that takes `(settings, alias, reader)`, reads with `asyncio.gather`, and returns a Pydantic model.
   - Add a route on the per-database router in `api/v1/graph.py` using `_picture(...)`, which uses `pooled_reader`.
   - Use permission `dashboard.read`, and gate details behind `platform.read`.
2. **Portal:**
   - Add a route in `App.tsx` `parseRoute` and navigation.
   - Add the tab in `components/DatabaseTabs.tsx`.
   - Build the page on `components/DatabaseView.tsx`, which gives you the kept reading and refresh behaviour.
   - Add an API call in `api.ts`.
3. **Licence:** the router dependency is `licensed("graphdb")` (or a new feature, which must be added to `license_keys.py` **in both apps**; ask first).
4. **CSS:** every colour is `var(--c-<token>, #hex)`; run the tokenizer.

### Add a setting

1. Add a field with `Field(default=..., description=...)` in `config/settings.py`. Use `Literal[...]` for a choice, and `ge`/`le` for numbers.
2. Add the key to a section in `config/store.py` `CONFIG_SECTIONS`. Add it to `LOCKED_KEYS` if Admin must not change it.
3. Add it to `.env.example`. If the portal needs it before sign-in, expose it in the `/api/v1/auth/session` payload (see `portal_look`).

### Add a changing endpoint

`rbac.require(caller, "<permission>")` → do the work in one transaction → `record_action(session, principal, action, target, outcome, detail)`. Add a 403 test and an audit-row test.

### Add a migration

1. Create `backend/alembic/versions/00NN_<name>.py` with `down_revision` set to the current head (`0013`).
2. Update the head that `test_real_phase*/real_runtime.py` accept (`HEAD = "00NN"` in the newest launcher; older ones accept "0013 or later").
3. Update `tests/test_migrations.py`, which asserts the head (`0013` today).

### Add a portal look

1. Add a block in `frontend/src/looks.css` under `:root[data-look="<id>"]` that defines every `--c-*` token.
2. Add the id to `LOOKS` in `look.ts` and to `portal_look`'s `Literal` in `settings.py`.
3. The guard tests cover the rest. See `Phase_33_Portal_Looks.md` §4.5.

### Add a code answer (Phase 35)

- `ai/composer.py` handles each route.
- To add a reading's next steps, add them to `NEXT_STEPS`.
- To add a term, add an entry to `ai/oracle_notes.yaml` (key, terms, text, manual).
- To add a draft, add a `SqlTemplate` to `ai/sql_templates.py`. It must be read-only and must not use AWR or ASH; a test checks this.
- Check with `tests/ai/test_phase35_code_copilot.py` and a sample run on synthetic data.

### Change a copilot route

- Fixed questions: `ai/catalog.py`. Fleet questions: `ai/fleet.py` plus `ai/tools/fleet.py`.
- Supervisor: `ai/supervisor.py` (`SUPERVISOR_PROMPT`); its fixed rules are in `ai/orchestrator.py` `merge_decision`.
- After a prompt change, re-check routing with the real local model, not only unit tests.
- When the user reports a wrong answer, read the stored thread in `chat_messages` first.

## Useful facts

| Fact | Value |
|---|---|
| Ports | API 8000, portal 5173. Spare 8010/5180. ACBSEOD 8020/5190. PostgreSQL 5432, Ollama 11434, CPU model 8091 (chat) and 8092 (embeddings) |
| Bootstrap admin | `AUTH_BOOTSTRAP_USERNAME`/`PASSWORD` in `.env`. On the sign-in page, tick **Local** |
| Preview database | `sentinel_graph_preview` (synthetic targets; accounts `previewadmin` and `previewoperator`) |
| Synthetic aliases | `SYNTHETIC_PDB`, `SYNTHETIC_CRITICAL`, `SYNTHETIC_HEALTHY`, ACBS-like targets |
| Real aliases | `MY19C` (hosts ACBS V8.00.00), `PDBORCL` |
