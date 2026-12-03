# Phase 34 — Local PostgreSQL for the application database

**Phase:** 34
**Status:** Implemented. This document was written before the code changes; section 13 records what changed while building it.
**Prerequisites:** [Phase 33 — Portal looks](Phase_33_Portal_Looks.md)

## 1. What was asked

The user's words:

> "i need to the app to work with local postgres database instead of docker and i need that to be configurable via a .env or config parameter app_db_loc_postgres=local or docker and create a power shell script in /postgres_local folder to configure the app related schema and table for easy configuration within the local postgres database, please note the default postgres database credentials could be in the .env or config file, which could also be configurable via the Admin Web Portal (Database Credentials for Postgres database)"

**Asked before writing this document:** a plain Windows PostgreSQL install has no pgvector, which the knowledge search uses. The user chose **"Support both"**:

- with pgvector, search by meaning as today;
- without it, the app runs with keyword-only knowledge search and says so in Admin.

The target environment has no internet.

## 2. How it works today

| Part | Today |
|---|---|
| The app's connection | One setting, `DATABASE_URL` (default `postgresql+psycopg2://postgres:postgres@localhost:5432/sentinel`). The app itself does not care where PostgreSQL runs |
| Where PostgreSQL runs | `docker-compose.yml` service `postgres` (image `pgvector/pgvector:pg16`, container `sentinel-postgres`, user and password `postgres`, database `sentinel`, port 5432) |
| Launchers | Every `test_real_phase*\Verify_*_Real.ps1` starts Docker Desktop and `docker compose up postgres`. Without Docker they stop |
| Schema | Alembic migrations `0001`–`0013` create every table. `0005` runs `CREATE EXTENSION vector` and gives `document_chunks.embedding` the type `vector`; `0012` resizes it to 768. Without pgvector, `0005` fails |
| Settings in the portal | Non-secret settings live in `app_config`, *inside* the application database. `database_url` is excluded (it is needed to reach that database, and it holds a password) |
| Knowledge search | On PostgreSQL: pgvector cosine plus full-text (`tsvector`) plus ORA-code match (`knowledge/retrieval.py`). On SQLite (tests): Python ranking |

## 3. The changes

| # | Change | Effect |
|---|---|---|
| 1 | New settings: `APP_DB_LOC_POSTGRES` (`docker` or `local`), `APP_DB_HOST`, `APP_DB_PORT`, `APP_DB_NAME`, `APP_DB_USER`, `APP_DB_PASSWORD` (encrypted), `APP_DB_VECTORS` (`auto` or `off`) | The connection is described in parts. When `APP_DB_HOST` is set, the app builds its connection from the parts; otherwise `DATABASE_URL` is used as before |
| 2 | `postgres_local\Setup-LocalPostgres.ps1` | One script that prepares a local PostgreSQL: it checks the server, creates the application role and database, enables pgvector when available, creates every table with the app's own migrations, and writes the `APP_DB_*` values to `.env` |
| 3 | Admin → **Application database (PostgreSQL)** panel | Shows where the database is and what it supports. An administrator can test and save new credentials. They are written to `.env` (password encrypted) and used after the API restarts |
| 4 | Knowledge search without pgvector | Migrations and search work on a PostgreSQL that has no pgvector (or with `APP_DB_VECTORS=off`). Passages are found by full-text and ORA-code search |
| 5 | Launchers honour `APP_DB_LOC_POSTGRES` | With `local`, the newest launchers skip Docker and check the local server instead |

## 4. Change 1 — settings

### 4.1 Decisions

| # | Decision | Why |
|---|---|---|
| 1 | `app_db_loc_postgres: Literal["docker", "local"] = "docker"` | The user's name and values. `docker` keeps every existing installation as it is |
| 2 | The connection may be given in parts (`app_db_host`, `app_db_port` 5432, `app_db_name` `sentinel`, `app_db_user` `postgres`, `app_db_password`). **When `app_db_host` is not empty, the parts win over `DATABASE_URL`**; when it is empty, `DATABASE_URL` is used unchanged | Parts are what a person edits. Existing `.env` files and the preview `launch.json` entries, which set `DATABASE_URL`, keep working until someone saves parts |
| 3 | `app_db_password` may be plain or Fernet-encrypted (`gAAAA…`, with `SECRET_KEY`), like `ORACLE_PASSWORD` today. The Admin page and the setup script always write it encrypted | No plain password in `.env` |
| 4 | User, password and database name are URL-escaped when the URL is built | Passwords with `@`, `:` or `/` must work |
| 5 | **None of the `app_db_*` keys is stored in `app_config`** (they are added to `EXCLUDED_KEYS`) | `app_config` lives inside the database these keys point to, so it cannot hold them. A stored copy would also override `.env` after a restart |
| 6 | `app_db_vectors: Literal["auto", "off"] = "auto"`. `auto` uses pgvector when the server has it; `off` never uses it | For sites whose DBAs forbid extensions. It also makes the keyword-only path testable on a server that has pgvector |

### 4.2 Files

| File | Change |
|---|---|
| `backend/src/sentinel/config/settings.py` | The six fields; `effective_database_url()`; a validator that builds `database_url` from the parts when `app_db_host` is set (so every existing reader of `settings.database_url` gets the right value) |
| `backend/src/sentinel/config/store.py` | `EXCLUDED_KEYS` gains every `app_db_*` key |
| `.env.example` | The new keys, documented |

## 5. Change 2 — `postgres_local\Setup-LocalPostgres.ps1`

### 5.1 What it does, in order

1. **Finds `psql.exe`:** `-PsqlPath`, else `PATH`, else the newest `C:\Program Files\PostgreSQL\<n>\bin`.
2. **Reads the values:** from parameters, else the root `.env` (`APP_DB_*`), else the defaults (`localhost`, 5432, `sentinel`, user `sentinel_app`).
3. **Asks for the PostgreSQL superuser password** (default superuser `postgres`) with a hidden prompt. It is passed to `psql` through the `PGPASSWORD` variable of the child process only, and never printed or saved.
4. **Checks the server:**
   - the version must be 13 or later (pgvector needs 13 or later, and the app has been tested on 16);
   - it reports whether pgvector is *available* (`pg_available_extensions`).
5. **Creates the application role** (`sentinel_app` by default) when it is missing, with `LOGIN`, `NOSUPERUSER`, `NOCREATEDB` and `NOCREATEROLE`.
   - The password is asked for, or `-GeneratePassword` makes a random 24-character one.
   - An existing role keeps its password unless `-ResetPassword` is given.
6. **Creates the database** (`sentinel` by default), owned by the application role, with UTF8 encoding, when it is missing. An existing database is left as it is.
7. **Enables pgvector** in that database as the superuser (`CREATE EXTENSION IF NOT EXISTS vector`), when pgvector is available and `-NoVectors` was not given. Otherwise it writes `APP_DB_VECTORS=off`.
8. **Creates every table** by running the app's own migrations (`alembic upgrade head`) as the application role. The tables therefore always match the code; there is no second copy of the schema to keep in step.
9. **Writes to `.env`:**
   - the keys: `APP_DB_LOC_POSTGRES=local`, `APP_DB_HOST`, `APP_DB_PORT`, `APP_DB_NAME`, `APP_DB_USER`, `APP_DB_PASSWORD` (encrypted with `SECRET_KEY`), `APP_DB_VECTORS`;
   - other lines and comments are kept;
   - a copy of the old file is saved first as `.env.bak-<yyyyMMdd-HHmmss>`;
   - `-EnvFile` chooses another file; `-NoEnv` skips this step.
10. **Verifies:** it connects with the new values, prints the server version, the pgvector state, the schema version (must be the head) and the number of tables.

### 5.2 Other switches

| Switch | Use |
|---|---|
| `-CheckOnly` | Steps 1, 2 and 4 only: what is there and what would be done. It changes nothing |
| `-ExportSql <file>` | Writes the full DDL (`alembic upgrade head --sql`, offline mode) to a file, for a DBA who must run DDL personally. It does not connect |
| `-EnableVectors` | For a database first set up without pgvector, once pgvector has been installed: creates the extension, changes `document_chunks.embedding` to `vector(768)`, builds the index, marks every document for embedding again, and sets `APP_DB_VECTORS=auto` |
| `-SuperUser`, `-Host`, `-Port`, `-Database`, `-AppUser` | Override the defaults |

### 5.3 Decisions

| # | Decision | Why |
|---|---|---|
| 1 | The app connects as its own role, not as `postgres` | Least privilege. The superuser is used only by the script, and only for the role, the database and the extension |
| 2 | Tables come from Alembic, not a hand-written SQL file | One source of truth. `-ExportSql` still gives a DBA a file to review |
| 3 | The script never drops or empties anything | Re-running it is safe |
| 4 | PowerShell 5.1 compatible, like the launchers | The target is Windows |
| 5 | The encryption of the password is done by the project's Python (`config.secrets`), so the key never leaves `SECRET_KEY` | The same scheme as `ORACLE_PASSWORD` |

### 5.4 Files

| File | Change |
|---|---|
| `postgres_local\Setup-LocalPostgres.ps1` (new) | The script |
| `postgres_local\app_db_tool.py` (new) | A small Python helper the script calls: encrypt a password, update `.env`, run the migrations, verify, and the `-EnableVectors` conversion. It prints no secrets |
| `postgres_local\README.md` (new) | What to install (PostgreSQL 16 for Windows; optionally pgvector), the order of steps, troubleshooting |

## 6. Change 3 — Admin panel "Application database (PostgreSQL)"

### 6.1 Decisions

| # | Decision | Why |
|---|---|---|
| 1 | The panel shows:<br>- location (Docker or local)<br>- host, port, database, user<br>- whether a password is set (never the password)<br>- where the settings come from (`APP_DB_*` parts or `DATABASE_URL`)<br>- server version<br>- pgvector: in use, available but not in use, or not available<br>- the knowledge search mode<br>- the schema version against the head | What an administrator needs to know at a glance |
| 2 | **Test connection** tries the entered values (a blank password means "keep the saved one") and reports the server version, pgvector and the schema version. It changes nothing | Check before saving |
| 3 | **Save** writes the values to the root `.env` (password encrypted; a timestamped backup first) and is audited (`app_database.update`, key names only) | The values cannot live in the database they describe. `.env` is the user's own file for them |
| 4 | The panel says that the API must be restarted to use new values. The running API keeps its current connection | Swapping the database under a running scheduler and sessions is unsafe |
| 5 | Viewing needs `platform.read`; test and save need `config.write` (administrators) | Credentials |
| 6 | Saving is refused when the test fails, unless **Save anyway** is ticked | Avoids locking the portal out by a typing error. The `.env` backup restores it |

### 6.2 Files

| File | Change |
|---|---|
| `backend/src/sentinel/persistence/app_database.py` (new) | `describe(settings, engine)` and `test(values)`: version, pgvector, schema version, table count |
| `backend/src/sentinel/config/env_file.py` (new) | Updates keys in a `.env` file in place, keeping comments and other keys, after a timestamped backup. Shared by Admin and the setup helper |
| `backend/src/sentinel/api/v1/admin.py` | `GET /api/v1/admin/app-database`, `POST /api/v1/admin/app-database/test`, `PUT /api/v1/admin/app-database` |
| `frontend/src/AdminPage.tsx`, `frontend/src/api.ts`, `frontend/src/styles.css` | The panel (tokenised colours, as Phase 33 requires) |

## 7. Change 4 — knowledge search without pgvector

### 7.1 Decisions

| # | Decision | Why |
|---|---|---|
| 1 | Migration `0005` creates the extension and the `vector` column only when pgvector is available and `APP_DB_VECTORS` is not `off`. Otherwise `embedding` is a JSON column (as on SQLite), and the HNSW index is skipped. `0012` resizes only a `vector` column | A fresh local install without pgvector can migrate. **Databases that already ran these migrations are not affected:** Alembic does not re-run them |
| 2 | At start-up the app decides `vectors_in_use` once: PostgreSQL, the `vector` extension installed in the database, the `embedding` column of type `vector`, and `app_db_vectors != off` | One switch read everywhere |
| 3 | Without vectors, indexing stores passages and their full-text search data but **no embedding**, and does not call an embedding model. Search uses full-text ranking plus ORA codes in PostgreSQL | Fast, no model needed. Passages are still cited |
| 4 | Admin shows "Knowledge search: keywords only (pgvector not in use)" | The user asked to be told |
| 5 | `-EnableVectors` (5.2) moves a keyword-only database to vectors later | No reinstall |

### 7.2 Files

| File | Change |
|---|---|
| `backend/alembic/versions/0005_knowledge_rag.py`, `0012_embedding_dimensions.py` | The checks in decision 1 |
| `backend/src/sentinel/knowledge/vectors.py` (new) | `vectors_in_use(session)`, cached per engine |
| `backend/src/sentinel/knowledge/retrieval.py`, `knowledge/service.py` (or the embedding step) | Skip vectors when they are not in use |

## 8. Change 5 — launchers

| File | Change |
|---|---|
| `test_real_phase33\Verify_Phase33_Real.ps1` and the new `test_real_phase34\Verify_Phase34_Real.ps1` | With `APP_DB_LOC_POSTGRES=local` in the root `.env`: skip Docker and check that the configured PostgreSQL answers (through the Python helper). Older launchers keep Docker; they still work when `local` is used, provided Docker is installed |
| `test_real_phase34\` | Step 7 prints the application database summary (location, version, pgvector, search mode, schema version) and runs Test connection through the Admin API |

## 9. What does not change

- `docker` stays the default; an untouched `.env` behaves exactly as before.
- No new migration: the schema version stays `0013`.
- Oracle, the collector, the copilot and the portal pages are unchanged, except the Admin panel.
- Redis is not needed (APScheduler runs in process). The Docker `redis` service stays optional.

## 10. Risks

| Risk | Handling |
|---|---|
| Admin saves wrong values | Test before save; "Save anyway" must be ticked; `.env` backup; the running API is not affected until restart |
| The API cannot write `.env` (file permissions) | Save reports the error. The script remains the other route |
| A changed migration breaks existing databases | Alembic never re-runs `0005` or `0012` on an existing database. The tests run every migration on SQLite, and a check runs them on a scratch PostgreSQL database with vectors off |
| A plain password left in `.env` | Both writers encrypt; the README says to remove any plain `DATABASE_URL` password once the parts are in use |

## 11. How to verify

**Automated tests (backend):**

- URL built from parts, with escaping;
- `DATABASE_URL` used when no host is set;
- `app_db_*` excluded from `app_config`;
- `.env` writer keeps other lines, backs up and encrypts;
- Admin endpoints: 403 for non-admins, no password in any response, audit row, test before save;
- the migrations and search with vectors off.

**Automated tests (frontend):** the panel.

**Live check, against a scratch database** (`sentinel_p34_check`) on this machine's PostgreSQL, with `APP_DB_VECTORS=off`:

- migrate to head;
- index a policy file;
- keyword search returns cited passages;
- Admin summary shows "keywords only";
- drop the scratch database afterwards.

**The setup script, end to end,** run against the same server through a `psql` stand-in, writing to a scratch `.env` (`-EnvFile`), never the real one.

## 12. Not included

- Moving existing data from Docker PostgreSQL to a local one. Use `pg_dump` and `pg_restore`; the README shows the commands.
- Installing PostgreSQL or pgvector themselves.
- Restarting the API from the portal.
- Redis.

## 13. What changed while building it, and results

### 13.1 What changed while building it

| # | Change | Why |
|---|---|---|
| 1 | The script accepts the passwords in `SENTINEL_PG_SUPERUSER_PASSWORD` and `SENTINEL_APP_DB_PASSWORD` instead of the hidden prompts | Unattended installs, and so it could be tested end to end |
| 2 | `Invoke-Psql` sends `SET client_min_messages = warning` and judges psql by its exit code | PowerShell 5.1 turned a harmless NOTICE ("extension already exists") on stderr into a stopping error on the second run |
| 3 | `SECRET_KEY` must be an encryption key to store the password encrypted. Otherwise the script stops with instructions, unless `-AllowPlainPassword` is given; Admin refuses to save | No silent plain-text password |
| 4 | Admin pre-fills sensible values when the running database is SQLite (preview), and explains a 422 in words | Found in the browser check: the SQLite file path was offered as the database name |
| 5 | The helper is `postgres_local/app_db_tool.py`. Passwords reach it only through its environment, never its command line | Process lists show command lines |
| 6 | The Phase 33 launcher was also taught `APP_DB_LOC_POSTGRES=local` (it skips Docker and runs a `dbcheck`). The older launchers still use Docker | As planned in section 8 |

### 13.2 Results

| Check | Result |
|---|---|
| Backend | 680 passed, 1 skipped (11 new in `tests/api/test_phase34_app_database.py`) |
| Frontend | 120 passed (2 new in `Phase34.test.tsx`; the Admin test stub answers the new endpoint); `tsc` clean; colour tokens clean |
| Ruff, mypy | Clean on new and changed files. `config/secrets.py` keeps its earlier findings |
| Setup script, end to end | Run against this machine's PostgreSQL 16 through a `psql` stand-in, with a scratch database `sentinel_p34_check`, a scratch role and a scratch `.env`:<br>- **First run with `-NoVectors`:** created the role and the database, ran migrations 0001–0013 (32 tables), wrote 7 `APP_DB_*` keys with the password encrypted and a backup, verified "keywords only"<br>- **`-EnableVectors`:** switched the column to `vector(768)`<br>- **Plain rerun:** changed nothing and verified "by meaning (pgvector)"<br>- **`-ExportSql`:** 672 lines of DDL<br>The scratch database and role were dropped afterwards |
| Keyword-only knowledge, live | On the scratch database: the policy file was indexed with no embedding (provider `none`, `content_tsv` filled), and a search returned it with its citation. The Admin summary showed `local`, `APP_DB_* settings`, keywords |
| Browser (ports 8010/5180) | The Admin panel shows the facts. Change credentials opens the form; Test connection shows the failure reason; the panel was also checked in the Operator console look |
| Launcher | `Verify_Phase34_Real.ps1` parses and passes `-CheckPrerequisites`. Its `dbcheck` against the real configuration reported Docker, PostgreSQL 16.15, pgvector in use, schema 0013, 32 tables. The full run was not done here (it stops ports 8000 and 5173) |

### 13.3 Open choices

- The newest launchers (33 and 34) honour `local`. The older ones still start Docker.
- The minimum PostgreSQL version is 13, and the application role is named `sentinel_app` by default.
- `.env` is written by the API process. A site that makes `.env` read-only uses the script instead.

