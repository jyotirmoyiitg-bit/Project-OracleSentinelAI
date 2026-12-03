# Oracle Sentinel AI — Architecture

Two illustrated pages go with this file. [docs/architecture_v3.html](architecture_v3.html) lists every component, its default state, and where in the portal it is turned on or off. [docs/architecture_v2.html](architecture_v2.html) has the architecture, data flow, and implementation diagrams. Both are current through Phase 25. [docs/architecture.html](architecture.html) is version 1 and stops at GraphDB.

## Overview

Oracle Sentinel AI is a central, browser-based platform for monitoring registered Oracle databases on Windows Server without installing a custom agent on each database server.

## Technology Stack

| Layer | Choice |
|---|---|
| Backend | Python 3.14, FastAPI, Pydantic v2 |
| Oracle Driver | python-oracledb (thin mode) |
| Frontend | TypeScript + React, Vite |
| Application DB | PostgreSQL + pgvector |
| Scheduler | APScheduler (early) → Celery + Redis |
| Local LLM | Ollama (dev), vLLM (production) |
| Embeddings | `nomic-embed-text` through Ollama, 768 numbers. Word hashing when no model is set |
| Auth | OIDC/OAuth2 with enterprise IdP |
| Notifications | SMTP initially |

## Architecture Diagram

```mermaid
flowchart TB
    ORA[(Oracle Instance / PDB)]
    REG[Database Registry / TNS Alias Resolver]
    COL[Python Collection Workers]
    RULE[Rules + Compliance + Forecast Engine]
    INC[Incident + Notification Engine]
    APP[(PostgreSQL + pgvector)]
    DOC[Folder Ingestion: ora-19c-manual / Policy]
    RAG[Hybrid RAG Retrieval]
    TOOLS[Named Read-only Diagnostic Tools]
    AGENT[AI Orchestrator with Strict Tool Policy]
    MODEL[Configurable Model Gateway]
    API[FastAPI + Auth + RBAC]
    UI[React + TypeScript Web Console + Chat]

    REG --> COL
    COL <-->|read-only Oracle SQL| ORA
    COL --> APP
    APP --> RULE --> INC
    DOC --> RAG --> APP
    UI <-->|HTTPS| API
    API --> AGENT
    AGENT --> RAG
    AGENT --> TOOLS --> COL
    AGENT --> MODEL
```

## Knowledge ingestion

Approved files in `knowledge-intake/ora-19c-manual` and `knowledge-intake/Policy` are parsed, chunked, embedded locally, and stored in PostgreSQL. Manual files keep the Knowledge category. Search combines pgvector similarity with full-text ranking and returns a document, version, page, and section citation. Callers only receive passages their ACL allows. Collection, rules, incidents, and alerts do not call this pipeline and do not require a language model. Since Phase 24 the passages are embedded by a model on this computer served by Ollama, as vectors of 768 numbers. Indexing runs once from the launcher: a file whose content and embedding model are unchanged is skipped, a file whose model changed is embedded again from its stored passages, and each file is committed on its own. Search compares only passages of the current model and falls back to keywords when the model does not answer. Remote embeddings are used only when explicitly approved with a privacy disclosure.

## Copilot

The copilot answers from collected application data, approved documents, and a fixed set of read-only database readings. A fixed router chooses the tools. When it has no match on a database chat, the model may nominate up to three readings from the allowlist; the server validates each name against the allowlist and the caller's role and fixes the database. The model is offered no tool to call, and it never receives a SQL execution tool. Database questions about availability, errors, space, growth, performance, blocking, SQL, memory, backups, Data Guard, accounts, and jobs are sent to the local readings MCP server (`python -m sentinel.mcp`). That server accepts a TNS alias and runs one named reading; it does not accept SQL. The model only explains the rows. Fleet chat does not run a single-database reading. A fleet question about connected programs or datafile sizes runs one fixed aggregate reading on every enabled database, a few at a time and up to a limit; fleet questions about incidents, compliance, tablespace percent, and health use stored data. Local Ollama and an approved hosted provider are separate clients. A local failure does not call the hosted provider. Hosted use requires explicit approval, a model name, a `secret://` key reference, and a privacy disclosure. `AI_HOSTED_VENDOR` selects the OpenAI chat API or the Anthropic messages API. An empty base URL uses the vendor's public endpoint. With AI disabled, the same chat still returns guided commands and cited evidence from metrics, incidents, compliance results, and document search. Every allowed or denied tool call is stored in `tool_executions`. In `APP_ENV=dev` or `test`, the local admin principal `sentinel` can choose the local model, Claude, or OpenAI for one answer. Each choice has its own model, base URL, key reference, privacy sentence, timeout, and output limit. Production and every other operator keep the configured provider. A local failure does not call a hosted model. The portal keeps the answer list in a scrolling pane, and New chat opens a fresh thread.

On a database chat a supervisor, one model call, first chooses which specialist answers: this database, Oracle knowledge, SQL draft, company policy, change request, or general. The server checks every name it returns, and two fixed rules sit behind it: an explicit change phrase is always a change request, and a question the fixed patterns recognise as being about this database keeps its reading. A database reading is taken from an agent snapshot no older than fifteen minutes when there is one, and the answer says so. A company requirement is stated only from a policy document. The portal shows which specialist answered.

Since Phase 26 three checks in plain code follow the model. The user reading marks each schema as an application schema or as maintained by Oracle, and a question about which schemas exist is read from the database for an administrator and refused for anyone else, whichever specialist the supervisor chose. An answer that repeats an earlier answer of the same chat to a different question is asked for again, the second time without the earlier messages. An Oracle-knowledge answer that used no manual passage is shown as low confidence.

## Agents

An agent run is controlled by the server, not by the model. The Collector reads packs of the fixed readings through the readings server on one Oracle logon and stores the rows in `evidence_snapshots`. The Investigator follows a fixed playbook: plan, collect, compare with the previous snapshot and stored metrics, look up runbooks and policy, conclude, verify. Only the plan (when no rule matches) and the conclusion call the model, and only the local model. The model returns JSON; the server checks every name against an allowlist and the caller's role. A Verifier in plain code rejects a conclusion whose codes, figures, or names are not in the evidence, or that contains a statement. Runs, steps, and findings are stored and audited. Agents are off by default, and a database can opt out or override the snapshot settings. No agent changes a database.

## Database sections

A database workspace has seven read-only views besides the Overview: GraphDB, WaitDB, SessionDB, MemoryDB, StorageDB, ParameterDB, and AlertDB. Each is a route with the database id and a tab in the workspace. Each request runs fixed readings from the catalog on pooled Oracle connections in the API process (see Faster tabs on remote links). MemoryDB shows the SGA by pool, the shared pool, the buffer cache, and the PGA. StorageDB shows every tablespace with used and free space, online redo, the recovery area, and the archive destinations. ParameterDB lists the initialization parameters in effect. AlertDB shows the 300 most recent alert log lines. SessionDB lists the user sessions from `V$SESSION`, grouped by program, without the session that reads them; the user, operating system user, and terminal of a session are shown to an administrator only. For an administrator, a chosen session shows its current or last statement from `V$SQL` and the plan Oracle cached for it from `V$SQL_PLAN`; nothing is explained again. These two are the only readings with bind variables: the SID and serial number from the list, then the SQL_ID and child number Oracle returned. Only whole numbers and SQL_IDs in Oracle's own form are bound, each checked first, and text from a person or the model is never bound. A parameter value that holds a path or an address, and a file path in an alert line, are shown to an administrator only. None of these pages changes Oracle, and none uses a model.

## ACBS EOD

A database that hosts ACBS has an eighth view, ACBS EOD (Phase 31). The view lives in its own module (`sentinel.acbs`, `frontend/src/acbs`) and reads everything as the monitoring account, GSYSTEM; no second Oracle account is used. A database hosts ACBS when it has the BSDTADLS schema, with the ACBS version in `BSDTADLS.J_SYSPF`. That check runs on a read-only session and is stored in `acbs_databases`, so opening a database does not read Oracle again until the check is `acbs_detect_hours` old. The four readings are Query01 to Query03 from ACBS Sentinel: batch names from `J_SYRB`, the run dates of one batch, and the steps of one run from `J_SYRL`, `J_SYRS` and `J_CTDE`. A batch name is checked as printable text and bound, never joined into SQL, and a run date is checked as `YYYYMMDD`. The LANSA error log is read over a Windows share, only under the folders in `acbs_error_log_roots`. The router needs the ACBS Sentinel product in the license key as well as Oracle Sentinel, so an Oracle-only key keeps the view off. The standalone ACBS Sentinel in `ACBSEOD/` is a separate tool and shares no code with this module.

## Faster tabs on remote links

The database views are built for slow links (Phase 32). In the portal, each view keeps its last reading in page memory (`frontend/src/readingCache.ts`, at most 40, cleared on sign-out and never written to browser storage). A view opened again draws at once from it, and reads Oracle again only when the reading is older than 30 seconds or the user or the refresh timer asks. In the API, the interactive readings (the database views, the selected statement, and ACBS EOD) take connections from a small python-oracledb pool per database (`adapters/oracle/pool.py`: at most `oracle_pool_max`, 4 by default, closed after `oracle_pool_idle_seconds` idle, checked before use when idle over a minute). A connection is rolled back before it goes back to the pool. A view's readings run at the same time, each on its own pooled connection, and bring back up to 500 rows with the execute itself. The scheduler, collector, agents, copilot tools, registration test and privileged work keep their own logons. `oracle_pool_enabled=false` restores one logon per request.

## Copilot without Ollama

With `LOCAL_LLM=code` (Phase 35), the copilot builds every answer in code (`ai/composer.py`) after the usual routing and evidence collection.

- **Database readings:** the reading's own summary, the lines that carry a warning sign (most severe first), and next steps naming the tab to open.
- **Concepts:** a built-in note (`ai/oracle_notes.yaml`) plus the manual sentences that best match the question.
- **Policy:** only policy passages.
- **SQL:** a read-only draft from `ai/sql_templates.py`, which is shown and never run.
- **Changes:** an explanation of proposals.
- **Routing:** the fixed patterns.

An optional CPU model, llama.cpp's `llama-server.exe` on 127.0.0.1 (`ai/cpu_runtime.py`, provider `ai/providers/cpu.py`, which reports itself as local), may replace the code answer when it replies within `code_llm_answer_seconds`. It starts only from files verified against `manifest.json` (`ai/cpu_files.py`) and never when `code_llm_runtime=none`. The files are prepared on a computer with internet (`llm_local/Prepare-CpuModel.ps1`) and imported in Admin. Embeddings use the CPU nomic model, or word hashing.

## Application database location

PostgreSQL can run in Docker (`docker-compose.yml`, the default) or be installed locally (Phase 34). `APP_DB_LOC_POSTGRES` says which. The connection can be given in parts:

- `APP_DB_HOST`, `APP_DB_PORT`, `APP_DB_NAME`, `APP_DB_USER`;
- `APP_DB_PASSWORD`, encrypted with `SECRET_KEY`.

When `APP_DB_HOST` is set, the parts replace `DATABASE_URL`. These keys live only in `.env`, never in `app_config`, because that table is inside the database they describe.

- **Setup:** `postgres_local/Setup-LocalPostgres.ps1` creates the role, the database, the extension and every table (the app's own migrations), and writes the keys.
- **Admin:** shows the location, version, pgvector and search mode. It tests new credentials and saves them to `.env`, and they are used after a restart.
- **Without pgvector** (or with `APP_DB_VECTORS=off`), migrations `0005` and `0012` keep `document_chunks.embedding` as JSON, passages are stored without embeddings, and knowledge search uses PostgreSQL full text and ORA codes (`knowledge/vectors.py`).

## Portal looks

The portal has two looks (Phase 33): Sentinel light and Operator console (dark, monospace). Every colour in `styles.css` and `acbs/acbs.css` is written `var(--c-<token>, <colour>)`. Sentinel light defines no `--c-*` token, so the fallbacks keep its colours. The console defines every token in `frontend/src/looks.css` under `:root[data-look="operator_console"]`. The look is switched by setting `data-look` on `<html>`; charts take their colours from the same tokens.

- **Choosing the token:** `frontend/scripts/tokenize_colours.py` chooses each token from the colour's family and lightness. It can be rerun, and `--check` reports any colour left without a token.
- **license.css:** it is shared byte for byte with ACBS Sentinel, so it keeps its colours and `looks.css` gives its rules console colours.
- **Who chooses:** the portal default is the `portal_look` setting (Admin, Portal look; stored in `app_config`, audited, and sent with `/api/v1/auth/session`). Each user can override it from the top bar; that choice is kept only in that browser.

## Graph history

A rate is the change of a counter between two readings. While the scheduler runs, a timer in the API process reads five fixed readings from every enabled database every five minutes and stores the counters as one JSON row in `observations` (`activity.sample`), kept 24 hours by default. GraphDB and WaitDB read the last hour of these rows when they open and replay them through the same rate code they use for live readings, so charts and meters are filled at once. Each page also reads again 3 seconds after it opens. The rows are not written to `current_observations`, so health and rules do not see them. No model is involved and no statement was added.

## Labelled metrics

A metric such as `storage.tablespace.used_pct` is stored once per tablespace at each collection, with the tablespace name as a label. `GET /api/v1/databases/{id}/metrics` takes `label=key=value` filters so a chart reads one series, and the Overview timeline never joins rows of different series into one line. Since Phase 27 the storage probe also stores `storage.tablespace.used_pct_of_max`, used space against the autoextend maximum from `DBA_DATA_FILES.MAXBYTES`. Health and the rules still read `storage.tablespace.used_pct`.

## Proposals and privileged operations

A tablespace extension can be stored and approved. The statement is a fixed template. `POST /api/v1/operations/proposals/{id}/execute` returns `Release 1 does not execute proposals.` Privileged operations are a disabled placeholder at revision `0009`. `GET /api/v1/operations/privileged` and `POST /api/v1/operations/privileged/{id}/execute` return HTTP 501 unless the caller lacks permission, in which case the response is HTTP 403. Each attempt is audited and `privileged_operations` is not written. `OPERATIONS_EXECUTION_ENABLED` defaults to false and cannot be turned on unless `OPERATIONS_EXECUTION_APPROVED` is also set. Both flags still do not send a statement to Oracle. The illustrated page is [docs/architecture.html](architecture.html).

## Non-Negotiable Principles

- **Monitoring never depends on an LLM** — collection, rules, incidents continue if AI is disabled
- **No custom agent on target servers** for baseline Oracle monitoring
- **Read-only by default** — GSYSTEM is a local monitoring user, not a superuser
- **Deny by default** — RBAC, per-database entitlements, named tool allowlists, bounded queries
- **Evidence over confidence** — link explanations to query results, event IDs, and document citations
- **Oracle licensing matters** — no AWR/ASH/ADDM unless explicitly licensed
- **Extensibility** — Oracle-specific SQL stays inside `adapters/oracle`
- **Privileged execution stays off** — proposals are stored, and Release 1 does not run them
