# 03 — Code map

Paths are relative to the repository root `D:\Projects\Project-OracleSentinelAI`.

## Top level

| Path | What it is |
|---|---|
| `backend/` | FastAPI app, package `sentinel` in `backend/src/sentinel`, tests in `backend/tests`, Alembic in `backend/alembic` (`alembic.ini` beside it), `pyproject.toml` |
| `frontend/` | React 18 + TypeScript + Vite portal. `src/` holds the code; `scripts/tokenize_colours.py` is the Phase 33 colour tool |
| `.venv/` | The Python 3.14 virtual environment for the backend (repository root, not `backend/.venv`) |
| `docker-compose.yml` | `postgres` (pgvector/pgvector:pg16, 5432) and `redis` (7-alpine, 6379, barely used: the scheduler is APScheduler in-process) |
| `.env`, `.env.example` | Settings. `.env` is gitignored and holds secrets; `.env.example` lists every key |
| `tns/tnsnames.ora` | TNS aliases for Oracle targets (`TNS_ADMIN`) |
| `rules/default.yaml`, `policies/*.yaml` | Alert rules; compliance and forecasting policy |
| `knowledge-intake/` | `ora-19c-manual/` (Oracle PDFs), `Policy/` (company policy), `Quarantine/` (rejected files; not committed) |
| `scripts/oracle/` | `01`–`04`: create, grant, verify and revoke `GSYSTEM`. `05`/`06`: grant and revoke the ACBS tables for GSYSTEM |
| `scripts/` | `validate-environment.py`, `test-oracle-connection.py`, `encrypt-secret.py` |
| `licensing/` | `issue_license.py` (signs keys; the private key is in `%USERPROFILE%\.sentinel-licensing`), README |
| `sentinel.license` | The development licence in use |
| `test_real_phaseNN/` | Live launchers per phase: `Verify_PhaseNN_Real.ps1` plus `real_runtime.py` (and `real_check.py` for Phase 32). Each has its own gitignored `.env` |
| `Phase_NN_*.md` | Phase specs. `Project_Progress/` holds the per-phase summaries |
| `docs/` | Architecture, runbook, API contracts, policies (see `07-docs.md`) |
| `postgres_local/` | Phase 34: `Setup-LocalPostgres.ps1` (role, database, pgvector, tables, `.env`), `app_db_tool.py` helper, README |
| `llm_local/` | Phase 35: `Prepare-CpuModel.ps1` (run where there is internet: downloads llama.cpp and the GGUF files, checks the hashes, writes `manifest.json`), README. `Start-NoLlmRun.ps1` + `no_llm_run.py`: prepare and start a run with no model (stops a running instance, `.env`, local PostgreSQL, `app_config` alignment, opens the portal with `-Interactive`) |
| `models/` | Phase 35 CPU model files on the target (gitignored); imported in Admin and verified by `manifest.json` |
| `ACBSEOD/` | **Separate** ACBS Sentinel app (its own backend/frontend, ports 8020/5190). Do not import from or change it |
| `.claude/` | `CLAUDE.md` (session start), `launch.json` (preview servers; gitignored), `preview_admin_password.txt` (gitignored; never read it) |

## Backend: `backend/src/sentinel`

| Package | Key files | Role |
|---|---|---|
| `main.py` | `create_app`, `lifespan` | Builds the app, middleware (sign-in, security headers, metrics), routers with licence dependencies, the scheduler and timers. Closes the Oracle pools on shutdown |
| `config/` | `settings.py`, `store.py`, `secrets.py`, `env_file.py` (Phase 34: updates `.env` in place with a backup) | `Settings` (pydantic-settings, about 140 fields). `store.py` copies non-secret settings into `app_config` and applies the stored values over `.env`; `CONFIG_SECTIONS` groups them for Admin, `LOCKED_KEYS` are read-only. `secret://` references |
| `adapters/oracle/` | `connection.py`, `pool.py`, `activity.py`, `readings.py`, `probes.py`, `alert_log.py`, `capabilities.py`, `synthetic.py`, `adapter.py` | All Oracle access:<br>- `activity.py`: the `CATALOG` of fixed readings, `FixedQuery`, `collect_rows`, `shared_reader`, `pooled_reader`, `bind_value_allowed`<br>- `pool.py`: per-database pools<br>- `readings.py` / `probes.py`: collection SQL<br>- `synthetic.py`: fake data when `SYNTHETIC_MODE=true`<br>`mysql/` and `sqlserver/` are empty stubs |
| `collectors/` | `scheduler.py`, `jobs.py`, `profiles.py`, `alert_flow.py`, `health_status.py`, `checkpoints.py` | Scheduled collection with database leases, polling profiles, the alert-log flow, health status |
| `graph/` | `memory.py`, `storage.py`, `activity.py`, `waits.py`, `wait_activity.py`, `sections.py`, `session_sql.py`, `history.py`, `sampler.py` | Loaders for the database tabs (GraphDB, WaitDB, MemoryDB, StorageDB, ParameterDB, AlertDB, SessionDB). Each assembles a Pydantic picture from catalog readings. `history.py` and `sampler.py` store counter samples (Phase 23) |
| `acbs/` | `queries.py`, `reader.py`, `service.py`, `errorlog.py`, `exports.py`, `synthetic.py` | The ACBS EOD tab (Phase 31). Every ACBS statement lives in `queries.py` |
| `api/v1/` | `databases.py`, `graph.py`, `acbs.py`, `events.py`, `incidents.py`, `compliance.py`, `knowledge.py`, `chat.py`, `agents.py`, `operations.py`, `privileged.py`, `audit.py`, `admin.py`, `auth.py`, `schemas.py` | HTTP routes. `graph.py` has two routers: `/api/v1/graph` and the per-database views under `/api/v1/databases/{id}/...`. `admin.py` handles config, operators and the platform summary. `auth.py` handles session, login, logout, password and OIDC |
| `auth/` | `rbac.py`, `middleware.py`, `sessions.py`, `tokens.py`, `passwords.py`, `directory.py`, `oidc.py`, `throttle.py`, `service.py` | Roles and permissions, session cookie (`sentinel_session`), Active Directory, OIDC, sign-in throttle |
| `ai/` | `orchestrator.py`, `supervisor.py`, `catalog.py`, `fleet.py`, `gateway.py`, `safety.py`, `providers/` (`local`, `hosted`, `cpu`, `disabled`), `tools/`; Phase 35: `composer.py`, `oracle_notes.yaml`, `sql_templates.py`, `cpu_runtime.py`, `cpu_files.py` | The copilot: fixed router plus supervisor, the 50-question catalog, fleet questions, the model gateway (local Ollama, or an approved hosted OpenAI or Anthropic model), read-only tools |
| `mcp/` | `server.py`, `client.py`, `__main__.py` | The readings MCP server (`python -m sentinel.mcp`): a TNS alias and a reading name in, rows out. No SQL accepted |
| `agents/` | `collector.py`, `runner.py`, `playbooks.py`, `verifier.py`, `packs.py`, `compare.py`, `scheduler.py`, `config.py` | Phase 22 agents |
| `knowledge/` | `service.py`, `parsers.py`, `chunker.py`, `embeddings.py` (Ollama, CPU, hashing, keyword-only), `retrieval.py`, `vectors.py` (Phase 34), `acl.py`, `quarantine.py`, `watcher.py` | Document intake, chunks, pgvector plus full-text search, ACLs. `acl.Caller` carries principal and role |
| `rules/`, `incidents/`, `notifications/`, `forecasting/` | `engine.py`, `compliance.py`, `lifecycle.py`, `fingerprinting.py`, `smtp.py`, `regression.py` | Alert rules, compliance checks, incident lifecycle, email, growth forecasts |
| `operations/` | `proposals.py`, `approval.py`, `validation.py`, `privileged/` | Stored proposals (never run); privileged operations is a disabled placeholder |
| `persistence/` | `models.py`, `session.py`, `repositories.py`, `telemetry.py`, `app_database.py` (Phase 34: version, pgvector and schema facts; connection test) | SQLAlchemy models: `DatabaseTarget`, `Observation`, `CurrentObservation`, `Incident`, `AppConfig`, `AuditEvent`, `OperatorAccount`, `ChatThread`, `AgentRun`, `EvidenceSnapshot` and others |
| `observability/` | `audit.py`, `metrics.py`, `retention.py` | `record` and `record_action` audit helpers, Prometheus metrics, retention |
| `licensing.py`, `license_keys.py` | | `licensed(feature)` and `acbs_licensed(feature)` router dependencies. `license_keys.py` is shared byte for byte with ACBSEOD |

**Migrations:** `backend/alembic/versions/0001_registry.py` to `0013_acbs.py`.

## Backend tests: `backend/tests`

The test folders mirror the packages:

- `acbs/`, `adapters/`, `agents/`, `ai/`, `api/`, `auth/`, `collectors/`, `config/`, `forecasting/`, `graph/`, `incidents/`, `integration/`, `knowledge/`, `notifications/`, `operations/`, `rules/`
- top-level tests: `test_license.py`, `test_migrations.py`, `test_oracle_permission_scripts.py`, `test_phase32_pool.py`

**Fixtures:**

- `conftest.py` provides `settings` and `sessions` (a migrated test database).
- `tests/api/test_config.py::_client` builds a `TestClient`.
- `X-Sentinel-Role` and `X-Sentinel-Principal` headers act as the caller when sign-in is off.

## Portal: `frontend/src`

| File | Role |
|---|---|
| `main.tsx` | Entry. Imports `styles.css`, then `looks.css`, and applies the stored look before render |
| `App.tsx` | Hash router (`parseRoute`), the `AppHeader` top bar, and the session, licence and look state. Renders every page |
| `api.ts`, `types.ts` | All HTTP calls (`request`, `ApiError`) and shared types |
| Fleet-level pages | `IncidentCenter.tsx`, `KnowledgePage.tsx`, `CopilotPage.tsx`, `OperationsPage.tsx`, `AdminPage.tsx`, `AdminOperators.tsx`, `AdminAppDatabase.tsx` (Phase 34), `AdminCpuModel.tsx` (Phase 35), `AgentsPage.tsx`, `AuditPage.tsx`, `DatabaseRegistrationPage.tsx`, `LoginPage.tsx`, `EventsPage.tsx` |
| Database tabs | `GraphPage.tsx`, `WaitPage.tsx` (with `WaitCharts.tsx` and `WaitStats.tsx`), `SessionPage.tsx`, `MemoryPage.tsx`, `StoragePage.tsx`, `ParameterPage.tsx`, `AlertPage.tsx`, and `acbs/` (`AcbsPage`, `AcbsOptions`, `AcbsOverview`, `EodRunGrid`, `StepLogDialog`, `useReading`, `useAcbsTab`) |
| `components/` | `DatabaseView.tsx` (base for section tabs), `DatabaseTabs.tsx`, `DatabaseSidebar.tsx`, `TimelineChart.tsx`, `ForecastPanel.tsx`, `StorageCylinder.tsx`, `ReadingTable.tsx`, `Markdown.tsx`, and badges and panels |
| `readingCache.ts` | Phase 32 kept readings: in memory, 40 entries, 30 s fresh |
| `look.ts`, `looks.css` | Phase 33 looks. `looks.css` holds every `--c-*` token for `operator_console` |
| `styles.css`, `acbs/acbs.css`, `license.css` | Styles. Colours are tokenised except in `license.css`, which is shared with ACBSEOD |
| `license.tsx` | Licence provider, banner and page. Shared byte for byte with ACBSEOD |
| `test-setup.ts`, `testLicense.ts` | Vitest setup: mocks `getLicense` and `getAcbsStatus`, and clears the kept readings before each test |
| `*.test.tsx` | Portal tests: one per page area and one per phase (`Phase20`–`Phase33`) |

**Portal routes (hash):**

| Route | Page |
|---|---|
| `#/` | Fleet |
| `#/databases/{id}` | Database overview |
| `#/databases/{id}/events` | Events |
| `#/graph/databases/{id}`, `#/wait/databases/{id}` | GraphDB, WaitDB |
| `#/{memory\|storage\|parameters\|alerts\|sessions}/databases/{id}` | Section tabs |
| `#/acbs/databases/{id}` | ACBS EOD |
| `#/copilot`, `#/copilot/databases/{id}`, `#/copilot/incidents/{id}` | Copilot |
| `#/incidents`, `#/incidents/{id}` | Incidents |
| `#/knowledge`, `#/operations`, `#/agents`, `#/audit`, `#/admin`, `#/license`, `#/register` | Fleet-level pages |

## Launch configurations (`.claude/launch.json`, gitignored)

| Name | Port | Purpose |
|---|---|---|
| `backend-preview` | 8000 | Synthetic API on the `sentinel_graph_preview` database |
| `frontend` | 5173 | Portal |
| `backend-preview-alt` | 8010 | The same API on a spare port, for use while the user's servers hold 8000 and 5173 |
| `frontend-alt` | 5180 | Portal on a spare port; `SENTINEL_API` points it at 8010 |
| `acbs-backend` | 8020 | The separate ACBSEOD app |
| `acbs-frontend` | 5190 | The separate ACBSEOD app |
