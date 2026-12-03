# 02 — Rules

Hard rules come first: breaking one is a defect even if the tests pass. Working rules (how the user wants work done) follow.

## A. Product rules (hard)

1. **Oracle is read-only.**
   - `GSYSTEM` has `CREATE SESSION` and `SELECT` or `READ` on named views and tables only.
   - Never create, alter or drop anything in Oracle. Never run DML, PL/SQL that changes state, `ALTER SESSION/SYSTEM`, `KILL SESSION` or `EXPLAIN PLAN`. SessionDB shows the plan Oracle already cached.
2. **No SQL from a person or a model, ever.**
   - Every statement is a fixed entry in code: `adapters/oracle/activity.py` `CATALOG`, `adapters/oracle/readings.py` and `probes.py`, `acbs/queries.py`.
   - Question text, program names and other user text only filter rows in Python. They are never joined into SQL.
3. **Binding is restricted.** Only whole numbers, Oracle-format SQL_IDs and identifiers Oracle itself returned may be bound (`bind_value_allowed`), plus the ACBS batch name (checked as 1–40 printable characters) and run date (`YYYYMMDD`).
4. **Monitoring never depends on a language model.** Collection, rules, incidents, alerts and every database tab work with AI off. Catalog answers never call the model (a test enforces this).
5. **The model gets no tool to call.**
   - The model may *nominate* reading names from an allowlist (up to three). The server validates every name against the allowlist and the caller's role, and fixes the database.
   - The readings MCP server (`python -m sentinel.mcp`) takes a TNS alias and a reading name, never SQL.
6. **Privileged execution stays off.**
   - Proposals are stored and approved, never run. `/execute` answers "Release 1 does not execute proposals."
   - Privileged routes return 501 (403 without permission).
   - `OPERATIONS_EXECUTION_*` flags still send nothing to Oracle.
7. **No AWR, ASH or ADDM:** they need an Oracle licence. Forecasts use the application's own samples.
8. **Oracle-specific SQL stays inside `adapters/oracle`** (and `acbs/queries.py` for ACBS).
9. **Deny by default.**
   - Every changing route needs a permission check (`rbac.require`) and an audit row (`observability/audit.record_action`).
   - New routers need a licence dependency: `licensed("<feature>")`, or `acbs_licensed()` for ACBS.
10. **Admin-only details.** File paths, network addresses, control-file and redo member names, segment names, session user, OS user and terminal, and statement text and plans are shown to `platform.read` (administrators) only. Keep that split in any new reading.
11. **A company requirement comes only from a policy document** (`knowledge-intake/Policy`), never from the Oracle manuals or the model.
12. **Evidence goes to the local model only.** Agents send evidence to the local model, never to a hosted one. A hosted model needs explicit approval, a `secret://` key reference and a privacy disclosure.
13. **Secrets.**
    - Passwords and API keys live in `.env` or `secret://` references and are never stored in `app_config`, printed or logged. `config/store.py` refuses secret-shaped values.
    - Never read `.claude/preview_admin_password.txt` or session tokens into the conversation.
14. **Shared files stay byte-identical with ACBSEOD:** `backend/src/sentinel/license_keys.py`, `frontend/src/license.tsx` and `frontend/src/license.css` (`backend/tests/test_license.py`). Do not edit them, or the Phase 33 colour tokenizer, in a way that breaks this.
15. **Do not import from or change `ACBSEOD/`** for Oracle Sentinel work. It is a separate app (ports 8020/5190) and will be spun off.
16. **The application database's credentials live only in `.env`** (`DATABASE_URL`, or the `APP_DB_*` parts, which win when `APP_DB_HOST` is set). They are never in `app_config`; the password is encrypted with `SECRET_KEY`.
17. **Code answers never invent a figure** (Phase 35). Every number in a code answer comes from a reading, a stored record or a cited passage. SQL drafts in `ai/sql_templates.py` are shown only, are read-only, and never use AWR or ASH. The CPU model runs only from files verified against `manifest.json`, never when `CODE_LLM_RUNTIME=none`, and only on 127.0.0.1. It never replaces a vetted code answer (`composer.model_may_refine`), and its answers about readings must pass `composer.check_model_answer`. The real 3B model contradicted the evidence without these.

## B. Code rules

- **Every CSS colour** in `styles.css` and `acbs/acbs.css` is written `var(--c-<token>, <colour>)`.
  - A new token must also be defined in `frontend/src/looks.css` for `operator_console`.
  - `python frontend/scripts/tokenize_colours.py` converts new colours, and `--check` reports any that are missing.
  - `Phase33.test.tsx` fails otherwise.
- **Pool only interactive reads.** The Oracle pool (`adapters/oracle/pool.py`) is for interactive reads only: database tabs, the selected statement and ACBS.
  - The scheduler, collector, agents, MCP, registration test and privileged paths keep their own logons. Do not pool them without asking.
  - Never set a pooled connection's `client_identifier`, `module` or `action` to an empty string. It kills the session on 19c (DPY-4011).
- **Readings of one view run in parallel** (`asyncio.gather`), each on its own pooled connection. `shared_reader` is sequential-only.
- **Each new database view is a workspace tab** built on `components/DatabaseView.tsx`, not a top-bar link or chooser page. It should use the Phase 32 kept-reading pattern.
- **Stored counters must replay through the same rate code** as live samples (`graph/history.py`). Do not write a second rate calculation.
- **New settings** go in `config/settings.py` and `config/store.py` `CONFIG_SECTIONS`. Use `LOCKED_KEYS` if they are fixed for the deployment, and keep `.env.example` in step.
- **A new statement should be run once on a real database before it is trusted.** Phase 25 caught ORA-00935 that way. Print counts only, never row data.
- **Knowledge search must work without pgvector** (Phase 34). Use `knowledge/vectors.keyword_only()`; on PostgreSQL without vectors, no embedding is stored and search is full text only.
- **Copilot changes must keep the code path working.** With `LOCAL_LLM=code`, `Orchestrator._compose` calls `ai/composer.compose()` first and the model only replaces its answer in time. A new route needs a composer branch.
- **Grants:** keep `scripts/oracle/02_grant_readonly_monitoring.sql` (and `05_grant_acbs_gsystem.sql` for ACBS) in step with every object the catalog reads. `backend/tests/test_oracle_permission_scripts.py` checks this.
- **Style:**
  - Python: ruff with line length 120, target py314; `mypy --strict`; pytest with `asyncio_mode=auto`.
  - TypeScript: strict, with `noUnusedLocals` and `noUnusedParameters`.
- **Migrations** only when a feature needs a table or column. Several phases avoided one so that older launchers keep working. A new migration means updating the head that the `test_real_phase*` runtimes accept.

## C. How the user wants work done

- **Answer briefly, conclusion first.** Prefer a table to prose, and do not recap or pad. Show PowerShell commands in full, each in its own `powershell` block (Windows 11).
- **Spec first.** For a new phase, write `Phase_NN_<Title>.md` *before* any code: what was asked, the root cause, decisions and why, files, risks, how to verify. Section 11 records what changed while building it, and the results. (The user asked for this from Phase 32 on.)
- **Finish a phase completely:**
  - code and tests;
  - `Project_Progress/Progress_Summary_PhaseNN.md`;
  - a section in `docs/operations-runbook.md` and `docs/architecture.md`;
  - a live launcher `test_real_phaseNN/Verify_PhaseNN_Real.ps1` built from the previous one;
  - an update to this folder.
- **Commit only when asked.** Never commit `.env`, `.claude/launch.json`, the preview password or licence keys.
- **Do not stop the user's servers** on 8000/5173 (or 8020/5190). For browser checks:
  - use the spare ports 8010/5180 (`backend-preview-alt` and `frontend-alt`, or a temporary SQLite and synthetic entry);
  - back up `.claude/launch.json` first and restore it afterwards.
- **Do not change the user's Oracle databases.** Use fixed SQL only.
- **Keep the user's email address and project details out of requests to external services.**
- **Say which choices were yours.** When a decision was the agent's and not the user's, record it as an open choice in the phase summary and in `06-decisions.md`.
- **Report results faithfully.** Name what was not run (for example, a full launcher that would stop the user's services).
