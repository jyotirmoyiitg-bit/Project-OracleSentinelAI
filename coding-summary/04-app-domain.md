# 04 — Application domain

## Purpose and users

Oracle Sentinel AI gives DBAs and operations staff one browser portal to watch a fleet of Oracle databases (CDB, PDB and non-CDB, 19c) on Windows Server. Nothing is installed on the database hosts.

The owner's intention: **live monitoring through one common read-only user, presented visually, with a copilot chat**, so operators get a friendly view of each database's status.

The site runs ACBS, a banking product on LANSA. The ACBS end-of-day (EOD) batch runs are monitored as a database tab.

## Core concepts

| Concept | Meaning | Where |
|---|---|---|
| **Target / database** | A registered Oracle database, identified by **TNS alias** (from `tns/tnsnames.ora`), with display name, environment (production, test, development…), owner, poll profile and enabled flag | `DatabaseTarget`, `api/v1/databases.py`, the Register page |
| **GSYSTEM** | The common read-only Oracle account used for everything (`ORACLE_USERNAME`). Grants are in `scripts/oracle/02_grant_readonly_monitoring.sql` (and `05_grant_acbs_gsystem.sql` for the ACBS tables) | `docs/oracle-permissions.md` |
| **Reading** | One named, fixed, read-only statement group from the catalog (`adapters/oracle/activity.py` `CATALOG`, for example `memory`, `sessions`, `top_sql`, `get_pga_status`). Tabs, the copilot, agents and MCP all run readings by name | `FixedQuery` |
| **Probe** | A collection statement run on a schedule. Probe groups: `connectivity` 60 s, `instance` 300 s, `storage` 300 s, `fra_archive` 180 s, `resources` 180 s, `configuration` 1800 s. Each group has a stale-after time | `adapters/oracle/probes.py`, `collectors/` |
| **Observation** | A stored metric value with labels and a quality (measured, estimated, stale, unknown). `current_observations` holds the latest value per metric, so the dashboard never scans history. Example: `storage.tablespace.used_pct` with label `tablespace=USERS` | `Observation`, `CurrentObservation` |
| **Health status** | `healthy`, `warning`, `critical`, `unknown`, `offline`, `permission_denied`, worked out from current observations and rules. Fleet rule: a database that cannot be reached is shown as down, and is disabled after 7 days | `collectors/health_status.py` |
| **Rule → incident** | YAML rules (`rules/default.yaml`) are evaluated against observations and alert-log lines. An incident has a fingerprint, so a repeat updates it. Lifecycle: `new` → `acknowledged` → `resolved`. Portal notifications, optional SMTP email | `rules/`, `incidents/`, `notifications/` |
| **Alert log** | Read through `V$DIAG_ALERT_EXT`; there is no file agent | `adapters/oracle/alert_log.py` |
| **Compliance** | Policy checks per database (`policies/compliance.yaml`): pass, fail, unknown, not_applicable | `rules/compliance.py` |
| **Forecast** | Tablespace growth by regression on stored samples (no AWR) | `forecasting/` |
| **Graph history** | Counter samples stored every 300 s for 24 h as `activity.sample` rows. GraphDB and WaitDB replay them, so they open with data | `graph/history.py`, `graph/sampler.py` |
| **Synthetic mode** | `SYNTHETIC_MODE=true` serves generated data instead of connecting to Oracle. It is used by tests and the preview environment. Aliases such as `SYNTHETIC_PDB`, `SYNTHETIC_CRITICAL`, `SYNTHETIC_HEALTHY` | `adapters/oracle/synthetic.py`, `acbs/synthetic.py` |

## The database workspace (tabs)

Opening a database shows a sidebar of databases and these tabs. Every tab is read-only, and none uses a model.

| Tab | Shows | Main readings or data |
|---|---|---|
| Overview | Health, tablespace card (fullest tablespace), compliance, incidents, metric timeline, forecast, snapshot and investigation panels | Stored observations |
| GraphDB | A "performance home" picture: service, host CPU, server-process gears, rate meters, SGA meters, background processes, disk-storage cylinders, recovery area, archive, backups | `graph/memory.py`, `storage.py`, `activity.py`, plus graph history |
| WaitDB | Event waits, blocking locks, lock activity, buffer busy waits, with charts | `graph/waits.py`, `wait_activity.py` |
| SessionDB | User sessions grouped by program. For an admin, the selected session's statement and **cached** plan | `V$SESSION`, `V$SQL`, `V$SQL_PLAN` (the only bound readings) |
| ACBS EOD | Shown only for databases with the `BSDTADLS` schema (version in `J_SYSPF`). Has an Overview, then 1. Batch Job History, 2. Run Date History, 3. EOD Run History (step grid with green, red and amber rows), 4. Current EOD, plus the LANSA `x_Err.log` read over a UNC share | `acbs/queries.py` (Query01–03 on `J_SYRB`, `J_SYRL`, `J_SYRS`, `J_CTDE`) |
| MemoryDB | SGA by pool, shared pool, buffer cache, PGA | `graph/sections.py` |
| StorageDB | Tablespaces, online redo, recovery area, archive destinations | `graph/sections.py` |
| ParameterDB | Initialization parameters in effect, with changed ones marked | `graph/sections.py` |
| AlertDB | The 300 most recent alert-log lines from the last 7 days | `graph/sections.py` |
| Events | Diagnostic events and logs for the database | `api/v1/events.py` |
| Copilot | Chat about this database | `ai/` |

**Speed (Phase 32):**

- The portal keeps each tab's last reading for 30 s.
- The API keeps up to 4 pooled GSYSTEM sessions per database (module "Oracle Sentinel", action "Portal reading"), closed after 300 s idle.
- A tab's readings run in parallel.

## Copilot and agents

- **Copilots:** a fleet copilot (`#/copilot`), a database copilot and an incident copilot.
- **Database chat routing:**
  - A fixed router of catalog questions comes first (`ai/catalog.py`: 50 operator questions, each naming one approved tool).
  - Otherwise a **supervisor** (one model call) picks a specialist: this database, Oracle knowledge (manuals), SQL draft, company policy, change request, or general. Two fixed rules sit behind it.
  - With no match, the model may nominate up to 3 allowlisted readings.
- **Fleet chat** mostly uses stored data. Two questions (connected programs and datafile sizes) fan out one fixed aggregate reading to every enabled database, a few at a time, with a deadline.
- **Knowledge:** Oracle manuals and policy documents are chunked and embedded with local `nomic-embed-text` (768 numbers, pgvector). Hybrid search returns cited passages. Indexing runs once, from the launcher.
- **Models:**
  - Local: Ollama, verified with `qwen2.5-coder:14b`.
  - Hosted OpenAI or Anthropic: only with approval, a `secret://` key reference and a privacy disclosure. In `APP_ENV=dev`, the admin `sentinel` can pick a model per answer.
  - With AI off, chat still returns guided commands and evidence.
- **Agents (Phase 22, off by default):**
  - The **Collector** (no model) stores reading packs as `evidence_snapshots`.
  - The **Investigator** follows a fixed playbook and calls only the local model, for the plan and the conclusion.
  - The **Verifier** (plain code) rejects any conclusion not supported by the evidence.
  - Retention is 14 days. Settings have a system default and a per-database override.
- **Tool audit:** every allowed or denied tool call is stored in `tool_executions`.

## Roles and permissions (`auth/rbac.py`)

| Role (aliases) | Permissions |
|---|---|
| `viewer` | `dashboard.read` |
| `operator` | + `incident.acknowledge`, `proposal.read`, `privileged.read`, `agent.run` |
| `dba` | operator + `proposal.create`, `proposal.decide`, `database.manage` |
| `platform_admin` (`admin`) | Everything: + `audit.read`, `provider.read`, `role.manage`, `credential.rotate`, `platform.read`, `config.write`, `privileged.execute` |
| `security_auditor` (`auditor`) | `dashboard.read`, `audit.read`, `proposal.read`, `privileged.read` |

**What the permissions gate:**

- `platform.read` gates admin-only details (paths, names, statements).
- `config.write` gates Admin settings.
- `database.manage` gates registering and testing databases.

**Sign-in:**

- Methods: a local account (bootstrap admin from `.env`, operators created in Admin), Active Directory (LDAP groups map to roles), or optional OIDC.
- The session cookie is `sentinel_session`. It is revocable and the sign-in is throttled.
- With `AUTH_REQUIRED=false`, every caller is an `operator`, and tests use the `X-Sentinel-Role` header.

## Licences

- One offline Ed25519-signed key covers both products. It holds features per product and an end date, and is not tied to a machine.
- **Oracle Sentinel features:** `graphdb`, `incidents`, `compliance`, `knowledge`, `copilot`, `agents`, `operations`.
- **ACBS Sentinel features:** `eod_batches`, `exports`, `error_log`.
- The ACBS EOD tab needs both products: an Oracle-only key keeps it off.
- **Expired or missing key:** the portal locks. Sign-in, health and the License page stay open, and background jobs stop.
- Keys are issued with `licensing/issue_license.py`.

## Without Docker, Ollama or internet (Phases 34 and 35)

- **Application database:** `APP_DB_LOC_POSTGRES=local` uses an installed PostgreSQL, prepared by `postgres_local\Setup-LocalPostgres.ps1`. Admin → Application database shows it, and tests and saves new credentials to `.env` (used after a restart). Without pgvector, knowledge search uses keywords only.
- **Copilot:** `LOCAL_LLM=code` answers in code from the evidence (label "Code answer").
  - An optional CPU model (llama.cpp `llama-server.exe` + Qwen2.5-Coder 3B GGUF, on 127.0.0.1) may replace an answer that it returns within 25 s; "Ask the CPU model again (slow)" waits up to 180 s.
  - The files come from `llm_local\Prepare-CpuModel.ps1` on a computer with internet and are imported in Admin → Local CPU model.
  - `CODE_LLM_RUNTIME=none` forbids the program, for sites that do not allow llama.cpp.

## Settings

- About 140 settings live in `config/settings.py`.
- Non-secret ones are copied into `app_config` at start-up and are **edited in Admin → Configuration**. A stored value wins over `.env`, so changing `.env` has no effect once a row exists.
- Sections: Application, Portal, Database, Oracle, Local CPU model, Collection, Alerts, Graph history, ACBS EOD, Language model, Agents, Knowledge, Mail, Sign-in, Operations, Logging.
- Secrets stay in `.env` or `secret://` references.

## Portal looks (Phase 33)

- There are two looks: **Sentinel light** (the default, white with an indigo accent) and **Operator console** (dark, monospace, green and amber).
- Admin → Portal look sets the default (`portal_look`).
- Each user can override it from the top bar; the choice is kept in that browser.

## External systems

| System | Use |
|---|---|
| Oracle 19c databases | Read through GSYSTEM by TNS alias. Known aliases include `MY19C` (near the dev machine, hosts ACBS) and `PDBORCL` (local). The user's remote databases are about 300 ms away over VPN |
| PostgreSQL 16 + pgvector | The application database (Docker) |
| Ollama | Local LLM and embeddings, at `http://localhost:11434` |
| SMTP | Optional email notifications |
| Windows file share | The LANSA `x_Err.log`, read only under the `acbs_error_log_roots` folders |
| AD / OIDC | Optional sign-in |
