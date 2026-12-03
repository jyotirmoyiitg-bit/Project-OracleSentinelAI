# Phase 34 Implementation Summary — Local PostgreSQL

**Status:** The application database can be an installed PostgreSQL instead of Docker. It is chosen with `APP_DB_LOC_POSTGRES`, set up with one PowerShell script, and its credentials can be changed in Admin. Knowledge search works without pgvector, using keywords only. Automated checks pass. The setup script and keyword-only search were verified against a scratch database.<br>
**Phase specification:** [Phase 34 — Local PostgreSQL](../Phase_34_Local_PostgreSQL.md), written before the code changes.<br>
**Previous summary:** [Phase 33 — Portal looks](./Progress_Summary_Phase33.md)<br>
**Architecture:** [docs/architecture.md](../docs/architecture.md)

The migration head stays `0013`; `0005` and `0012` changed only for databases that have not yet run them. There are no Oracle changes. Privileged execution stays disabled.

## What was asked

1. The app must work with a local PostgreSQL instead of Docker, chosen by a `.env` or config parameter `app_db_loc_postgres=local|docker`.
2. A PowerShell script in `/postgres_local` must configure the app's schema and tables in the local PostgreSQL.
3. The PostgreSQL credentials live in `.env` or a config file, and can be changed in the Admin portal.
4. Asked before building, the user chose **Support both**: pgvector when present, otherwise keyword-only knowledge search, shown in Admin. The target has no internet.

## What changed

| Area | Change |
|---|---|
| Settings | `APP_DB_LOC_POSTGRES` (docker by default), `APP_DB_HOST`, `APP_DB_PORT`, `APP_DB_NAME`, `APP_DB_USER`, `APP_DB_PASSWORD` (plain or encrypted with `SECRET_KEY`), `APP_DB_VECTORS` (auto or off). When `APP_DB_HOST` is set, the parts build `database_url` (escaped); otherwise `DATABASE_URL` is used. None is stored in `app_config` |
| Setup script | `postgres_local\Setup-LocalPostgres.ps1` with `app_db_tool.py` and a README:<br>- finds psql, checks the version and pgvector;<br>- creates the role `sentinel_app` and the database `sentinel` when missing;<br>- creates the extension when available;<br>- runs the migrations as the application role;<br>- writes the `APP_DB_*` keys to `.env`, encrypted and with a backup;<br>- verifies.<br>Switches: `-CheckOnly`, `-GeneratePassword`, `-ResetPassword`, `-NoVectors`, `-EnableVectors`, `-ExportSql`, `-EnvFile`, `-NoEnv`, `-AllowPlainPassword`. It never drops anything |
| Admin | **Application database (PostgreSQL)** panel:<br>- shows the location, server, user (password set or not), settings source, version, pgvector, knowledge search mode and schema;<br>- Change credentials: Test connection, then Save to `.env` (encrypted, with a backup, audited), used after a restart.<br>A test failure blocks the save unless "Save anyway" is ticked |
| Knowledge without pgvector | Migrations `0005` and `0012` create a vector column only when pgvector is available and allowed. Indexing stores no embedding (provider `none`), and search uses PostgreSQL full text and ORA codes (`knowledge/vectors.py`) |
| Launchers | `test_real_phase33` and the new `test_real_phase34` skip Docker when `APP_DB_LOC_POSTGRES=local` and check the server (`dbcheck`). Phase 34's step 7 checks the Admin summary and Test connection |

## Found while building

- **psql notices:** a NOTICE from psql on stderr ("extension already exists") stopped the script under PowerShell 5.1 on a second run. psql's messages are now limited to warnings, and its exit code decides.
- **Browser check:** the Admin form offered the preview's SQLite file path as the database name, and showed a raw 422. Both are fixed.

## Files

- **Backend (new):** `config/env_file.py`, `persistence/app_database.py`, `knowledge/vectors.py`
- **Backend (changed):** `config/settings.py`, `config/store.py`, `api/v1/admin.py`, `knowledge/embeddings.py`, `knowledge/store.py`, `knowledge/service.py`, `knowledge/retrieval.py`, `alembic/versions/0005_knowledge_rag.py`, `0012_embedding_dimensions.py`
- **Tests:** `backend/tests/api/test_phase34_app_database.py` (new), `frontend/src/Phase34.test.tsx` (new), `frontend/src/AdminPage.test.tsx` (stub)
- **Frontend:** `AdminAppDatabase.tsx` (new), `AdminPage.tsx`, `api.ts`, `styles.css`
- **Setup:** `postgres_local\Setup-LocalPostgres.ps1`, `app_db_tool.py`, `README.md`
- **Launchers:** `test_real_phase33\Verify_Phase33_Real.ps1` and `real_runtime.py` (local mode); `test_real_phase34\` (new; `.env` copied, not committed)
- **Docs:** `Phase_34_Local_PostgreSQL.md`, `docs/architecture.md`, `docs/operations-runbook.md`, `.env.example`

## Verification

| Check | Result |
|---|---|
| Backend | 680 passed, 1 skipped (11 new) |
| Frontend | 120 passed (2 new); TypeScript and colour tokens clean |
| Ruff, mypy | Clean on new and changed files |
| Setup script | End to end against PostgreSQL 16 with a scratch database, role and `.env`: create, keyword-only, `-EnableVectors`, rerun, `-ExportSql`. The scratch objects were dropped afterwards |
| Keyword-only search | Indexed without embeddings and found the policy passage with its citation |
| Browser | The Admin panel, the form and Test connection, in both looks |
| Launcher | Parses; prerequisites pass; `dbcheck` passes against the real configuration. Not run in full (it stops 8000/5173) |

## Found later (2026-12-03)

- **`-EnvFile` was only half used.** `Setup-LocalPostgres.ps1` wrote the settings to the chosen file but read the server, database and user back from the root `.env`. A rerun or `-CheckOnly` with `-EnvFile` therefore checked the root `.env`'s database. It now reads and writes the same file (the root `.env` when `-EnvFile` is not given), so default runs are unchanged. Re-tested end to end on a scratch database: create, `-CheckOnly`, `-ResetPassword -GeneratePassword`, `-ExportSql`.
- A rerun on an existing role asks for that role's password (or takes `SENTINEL_APP_DB_PASSWORD`). This is by design: the script does not decrypt the stored password.

## Open decisions

- Only the launchers for phases 33 and 34 skip Docker in local mode.
- PostgreSQL 13 or later; application role `sentinel_app`.
- `.env` is written by the API. A read-only `.env` means using the script instead.
- Moving data from Docker to a local server is a manual `pg_dump` and `pg_restore`; the README shows the commands.
