# Local PostgreSQL for Oracle Sentinel (Phase 34)

Use this folder when the application database runs on a PostgreSQL installed on Windows (or another server) instead of the Docker container in `docker-compose.yml`. The spec is [Phase_34_Local_PostgreSQL.md](../Phase_34_Local_PostgreSQL.md).

## What you need

| Item | Notes |
|---|---|
| PostgreSQL 13 or later | 16 is tested. The EnterpriseDB Windows installer puts `psql.exe` in `C:\Program Files\PostgreSQL\16\bin` |
| The superuser password | Usually the `postgres` account set at install time. Only the script uses it, and only for the role, the database and the extension |
| The project's Python | `.venv` at the repository root, with the backend installed (`.\.venv\Scripts\python.exe -m pip install -e ".\backend[dev]"`) |
| `SECRET_KEY` in `.env` | Must be an encryption key, so the database password can be stored encrypted. If it is not, create one with `.\.venv\Scripts\python.exe scripts\encrypt-secret.py key`. Values already encrypted with the old key must then be encrypted again |
| pgvector (optional) | Without it, knowledge search uses keywords only. Everything else works the same. With it, search by meaning works as with Docker. Install it later and run `-EnableVectors` |

## Set up

Check first. It changes nothing:

```powershell
.\postgres_local\Setup-LocalPostgres.ps1 -CheckOnly
```

Create the role, the database and every table, and write the settings to `.env`:

```powershell
.\postgres_local\Setup-LocalPostgres.ps1 -GeneratePassword
```

Then restart the API. Admin → **Application database (PostgreSQL)** shows the result.

**What the script does:**

1. Finds `psql.exe` and asks for the superuser password (hidden).
2. Checks the server version and pgvector.
3. Creates the role `sentinel_app` (login only, no superuser rights) and the database `sentinel` owned by it, each only when missing.
4. Creates the `vector` extension when pgvector is available.
5. Runs the app's own migrations (`alembic upgrade head`) as `sentinel_app`.
6. Writes to `.env`, keeping a timestamped copy of the old file:
   - `APP_DB_LOC_POSTGRES=local`;
   - `APP_DB_HOST`, `APP_DB_PORT`, `APP_DB_NAME`, `APP_DB_USER`;
   - `APP_DB_PASSWORD`, encrypted;
   - `APP_DB_VECTORS`.
7. Verifies the result.

It never drops or empties anything, and it can be run again safely.

## Switches

| Switch | Use |
|---|---|
| `-CheckOnly` | Report what is there; change nothing |
| `-GeneratePassword` | Make a random password for a new role. It is written to `.env` encrypted and never shown |
| `-ResetPassword` | Give an existing role a new password |
| `-NoVectors` | Do not use pgvector even if it is available (`APP_DB_VECTORS=off`) |
| `-EnableVectors` | Later, after pgvector has been installed: create the extension, switch the knowledge column to vectors, and mark documents for embedding again |
| `-ExportSql <file>` | Write the complete DDL for a DBA to review and run. No connection is made |
| `-DbHost`, `-Port`, `-Database`, `-AppUser`, `-SuperUser`, `-PsqlPath` | Override the defaults |
| `-EnvFile <file>`, `-NoEnv` | Use another file: settings are read from it and written to it. `-NoEnv` skips writing |
| `-AllowPlainPassword` | Store the password unencrypted when `SECRET_KEY` is not an encryption key. Not recommended |

**Unattended runs:** set `SENTINEL_PG_SUPERUSER_PASSWORD` and `SENTINEL_APP_DB_PASSWORD` in the session instead of answering the prompts, and remove them afterwards.

## Changing the credentials later

- **In the portal:** Admin → **Application database (PostgreSQL)** → **Change credentials**. Test, then save. The values go to `.env`, and the API uses them after a restart.
- **By hand:** edit the `APP_DB_*` keys in `.env`. To encrypt a password, run `.\.venv\Scripts\python.exe scripts\encrypt-secret.py encrypt "<password>"`.

**Order of precedence:**

- When `APP_DB_HOST` is set, the `APP_DB_*` keys win over `DATABASE_URL`.
- An empty `APP_DB_HOST` uses `DATABASE_URL` as before.
- `docker` remains the default value of `APP_DB_LOC_POSTGRES`.

## Moving existing data from Docker

The script creates an empty schema. To bring the data across from the Docker container, dump it, set up the local database, then restore it as the application user.

1. Dump the Docker database:

   ```powershell
   docker exec sentinel-postgres pg_dump -U postgres -d sentinel -Fc -f /tmp/sentinel.dump
   ```

   ```powershell
   docker cp sentinel-postgres:/tmp/sentinel.dump .\sentinel.dump
   ```

2. Run the setup script (above) to create the role and database.
3. Restore the data:

   ```powershell
   & "C:\Program Files\PostgreSQL\16\bin\pg_restore.exe" -h localhost -U sentinel_app -d sentinel --clean --if-exists --no-owner .\sentinel.dump
   ```

**Without pgvector locally:** a dump from Docker contains the `vector` column. Restore it into a server that has pgvector, or restore the data only (`--data-only`) after a keyword-only setup, leaving out the `document_chunks.embedding` values.

## Troubleshooting

| Message | Meaning |
|---|---|
| `psql.exe was not found` | Pass `-PsqlPath` |
| `password authentication failed` | Wrong superuser or application password |
| `PostgreSQL ... is too old` | Version 13 or later is needed |
| `SECRET_KEY in .env is not an encryption key` | See "What you need" above |
| Admin shows "Saved settings differ from the running connection" | Restart the API |
