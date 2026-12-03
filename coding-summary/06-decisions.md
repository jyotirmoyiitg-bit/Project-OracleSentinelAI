# 06 — Decisions

These are decisions already taken. Do not reopen one without the user. **User** means the user decided. **Agent** means a coding agent chose it and it is still open for the user to change. The full reasons are in each phase spec and progress summary.

## Principles (Phase 0, still in force)

1. Monitoring never depends on a language model.
2. No custom agent on the database hosts.
3. Read-only by default: `GSYSTEM` with `CREATE SESSION` and `SELECT` on named views.
4. Deny by default: roles, named readings, bounded queries.
5. Evidence over confidence: answers cite rows or passages.
6. No AWR, ASH or ADDM, because they need a licence.
7. Oracle SQL only in the Oracle adapter.
8. Privileged execution stays off: proposals are stored, never run.

## Rules that were relaxed on purpose

| Earlier rule | Phase | New rule | Why |
|---|---|---|---|
| The model never chooses a reading | 20, 24 | The model nominates up to 3 allowlisted names, and a supervisor picks a specialist. The server checks every name | Keyword routing misrouted questions (35 of 53 right before, 51 of 53 after) |
| Fleet chat never reads a database | 21 | Two fleet questions fan out one fixed aggregate reading, capped and with a deadline. Question text never reaches SQL | Operators need "which database runs program X" |
| GraphDB is for administrators | 17 | Every role, with file listings for administrators only | Operators are the audience |
| Rates are never stored | 23 | Counter samples kept 24 h | Pages opened empty |
| Vectors are a 128-number word hash | 24 | Local `nomic-embed-text`, 768 numbers (migration `0012`) | Matching by meaning |

## Decisions by phase

| Phase | Decision | By |
|---|---|---|
| 1 | python-oracledb thin mode (no Oracle client); one common read-only account; registry by TNS alias | User |
| 2 | APScheduler inside the API process with database leases, not Celery and Redis; a `current_observations` table | Agent, accepted |
| 3 | Alert log through `V$DIAG_ALERT_EXT`; incident fingerprints | Agent, accepted |
| 5 | pgvector in PostgreSQL, not a separate vector database; local embeddings | Agent, accepted |
| 6 | The model gets no tool; a short-lived MCP readings process over stdio; every tool call audited | Agent, accepted |
| 7–8 | Proposals stored and approved, never executed; privileged routes are a 501 placeholder | User |
| Config (0010) | Non-secret settings stored in PostgreSQL and edited in Admin; the stored value wins over `.env` | User |
| 17 | GraphDB open to all roles; non-admins see storage summaries only; the reference "performance home" layout, but in the portal palette (not the black and green reference) | User |
| 20 | The sidebar shows only inside a database workspace. New views are workspace tabs. GraphDB and WaitDB removed from the top bar. Operators cannot register databases. Chat threads are owner-only | User |
| 20 | No migration; session revocation by fingerprint in the cookie; throttle in-process | Agent |
| 21 | Fleet and database copilots separate. Question lists differ by scope. Admin-only buttons are hidden | User |
| 22 | The poll is a plain Collector, not an LLM agent. Agents reason over stored snapshots. Retention 14 days (1–30). System and per-database settings, and a database can only opt out. Evidence goes to the local model only | User |
| 22 | Restricted readings (SQL text, user names, the configuration pack) are admin-only as a fixed rule | Agent, user agreed |
| 23 | Graph history from a scheduler sampler, not agent snapshots. Stored as JSON `activity.sample` rows with no migration. On by default, 300 s interval, 24 h retention, quick second reading after 3 s | Agent |
| 24 | Embedding is a one-time step run from the launcher, tracked per file. Sample questions replace most buttons | User |
| 24 | 768 numbers for every model; the supervisor is called for every non-catalog database question; two fixed rules behind it | Agent |
| 25 | MemoryDB, StorageDB, ParameterDB and AlertDB as workspace tabs in the portal palette | User |
| 25 | Parameter values and alert lines that hold paths or addresses are admin-only | Agent (open) |
| 26 | Uncited Oracle-knowledge answers are capped at low confidence; the user list stays admin-only | Agent (open) |
| 27 | Labelled metric series and a series picker. **Health and rules still use `used_pct` of allocated space, not of the autoextend maximum** | Agent (open; the user decides) |
| 28 | SessionDB shows the cached plan only (no EXPLAIN PLAN) and has no kill. User, OS user, terminal, statement and plan are `platform.read` only (DBAs excluded). First bound readings | Agent (open) |
| ACBSEOD | A separate ACBS Sentinel app in `ACBSEOD/` (ACBSUSER, SQLite, no sign-in, ports 8020/5190). The user will spin it off. Do not change it | User |
| Licences | One offline Ed25519 key for both apps; features per product; presets full, oracle, acbs and trial; not tied to a machine; lock on expiry. The shared licence files stay byte-identical | User |
| Licences | Feature names and their boundaries; licence visible to every role; install needs `config.write`; banner for trials and the last 14 days; no passphrase; no clock-rollback check | Agent (open) |
| 31 | The ACBS EOD tab uses **GSYSTEM only**, in a **new module**; ACBS is detected by `BSDTADLS.J_SYSPF`; phases 29 and 30 left unused; the tab needs both licence products | User |
| 31 | Tab shown for `no_access` databases; non-admins see error-log entries without the OS user, job number or raw text; `acbs_error_log_roots` editable in Admin; views read only on open and on Read again | Agent (open) |
| 31 | EOD run display: Consolas 10pt step rows, tight spacing; green for completed, red or amber for abnormal; full page width | User |
| 32 | **Write the phase spec before any code.** Make changes 1, 2 and 3 together. Running near the databases is for the user to explore later | User |
| 32 | 30 s fresh window, fixed; pool only for interactive reads (max 4, 300 s idle); scheduler and agents keep their own logons | Agent (open) |
| 33 | Build looks A (Sentinel light) and D (Operator console), controlled from the portal; B and C not built | User |
| 34 | Local PostgreSQL chosen by `APP_DB_LOC_POSTGRES`; credentials in `.env` and editable in Admin; pgvector when present, otherwise keyword-only search, shown in Admin. The target has no internet | User |
| 34 | `APP_DB_*` parts win over `DATABASE_URL` when `APP_DB_HOST` is set; application role `sentinel_app`; tables from Alembic (`-ExportSql` for DBAs); save refused when the test fails unless forced; restart needed; only launchers 33–35 skip Docker | Agent (open) |
| 35 | `LOCAL_LLM=code` mimics the model in code; Qwen2.5-Coder 3B; llama.cpp acceptable but must be optional; files copied in by hand | User |
| 35 | llama-server as a child process (not a Python library); answer budget 25 s, agent and slow budget 180 s; the CPU model does not route; newest llama.cpp build at least 14 days old; 42 notes and 21 SQL drafts; "ask again" makes a new turn | Agent (open) |
| 33 | Admin sets the default (`portal_look`); each user overrides it in the top bar, kept in that browser (not the account); every colour tokenised with the original as fallback; `license.css` untouched | Agent (open) |
| 35+ | No-LLM mode in the copilot: "No LLM" is the default in the model dropdown, with Local, Hosted Claude and Hosted OpenAI listed greyed out | User |
| 35+ | The dropdown shows for every role and every copilot scope (incident too); the badge, banner and answer footer say "No LLM"; the server ignores any model choice in no-LLM mode; `Start-NoLlmRun.ps1` aligns `app_config` with `.env`, including fixed keys | Agent (open) |
| Docs | Product pages and the deck in `Project_Artifacts/`. The deck leads with the problem (as the user asked); its screenshots use synthetic data; the EOD night is labelled illustrative; ACBS menu levels are described in general terms, not by name. AI copilot section (4 slides, asked by the user): the GPU local LLM is marked "recommended", and the CPU figures are those measured in Phase 35 | Agent (open) |

## Course corrections worth remembering

- **Check against the real thing.**
  - Real-database runs caught ORA-00935 and a wrong severity rule (Phase 25).
  - Pooled sessions died on an empty `client_identifier` (Phase 32).
  - A real-model run caught policy answers that rested on manual passages (Phase 24).
- **Read the stored thread first** when a copilot answer is wrong (Phase 26). The first guess at the cause was partly wrong.
- **No migration unless the feature needs one.** Older launchers check the schema head.
