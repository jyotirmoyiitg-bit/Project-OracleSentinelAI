# 01 — Current state

As of **2026-12-03**. Verify with `git log --oneline -5` and `git status --short` before relying on it.

## At a glance

| Item | Value |
|---|---|
| Latest phase built | **35**: Copilot without Ollama (code answers and an optional CPU model) |
| Latest commit | `a4a8a15` "Phase 31 implemented" (2026-11-26), on branch `master` |
| Uncommitted | Phase 31 follow-ups (EOD grid display) and **all of Phases 32, 33, 34 and 35**. The user commits; an agent commits only when asked |
| Alembic schema head | `0013` (`backend/alembic/versions/0013_acbs.py`). Phases 32–35 added none. Phase 34 changed `0005` and `0012` only for databases without pgvector |
| Backend tests | 713 passed, 1 skipped (`backend/tests`, about 62 files) |
| Portal tests | 123 passed in 22 files; `tsc --noEmit` clean |
| Lint and types | `ruff` and `mypy --strict` are clean on new and changed files. Some pre-existing findings remain in untouched files (`adapters/oracle/*`, `graph/wait_activity.py`, `graph/history.py`) |
| Licence on this machine | `sentinel.license` at the repository root: full, development, valid to 2027-11-24 |

## Phases

Phase numbers are not continuous on purpose. Each phase has a spec at the root (`Phase_NN_*.md`) and a summary in `Project_Progress/Progress_Summary_PhaseNN.md`.

| Phases | Delivered |
|---|---|
| 0–9 | Bootstrap and principles; Oracle connection and registry; central collection; alert log, rules and incidents; compliance and forecasting; knowledge and RAG; AI copilot; proposals, auth and audit; privileged operations (a disabled placeholder); assistant policy |
| (10) | No Phase 10 document. The "Configuration" step that moved settings into PostgreSQL (migration `0010`) sits here; see `Project_Progress/Progress_Summary_Configuration.md` |
| 11–17 | GraphDB, built panel by panel: memory, physical storage, logical storage, management, live rates, then open to every role |
| 18 | Structured copilot answers and fleet health rules |
| 19 | WaitDB |
| 20 | Security hardening, the database workspace with tabs, model-assisted routing |
| 21 | Fleet copilot |
| 22 | Agents: Collector, Investigator, Verifier (migration `0011`) |
| 23 | Graph history: stored counter samples |
| 24 | Copilot supervisor, local embeddings (migration `0012`) |
| 25 | MemoryDB, StorageDB, ParameterDB, AlertDB |
| 26 | Copilot fixes |
| 27 | Tablespace timeline, labelled metrics |
| 28 | SessionDB: sessions, the selected statement and its cached plan |
| 29–30 | **Deliberately unused** (a gap for ACBS integration testing) |
| 31 | ACBS EOD tab inside Oracle Sentinel (migration `0013`) |
| 32 | Faster tabs on remote links: kept readings in the portal, an Oracle connection pool, readings gathered in parallel |
| 33 | Portal looks: Sentinel light and Operator console, switched from the portal |
| 34 | Local PostgreSQL: `APP_DB_LOC_POSTGRES`, `APP_DB_*` settings, `postgres_local\Setup-LocalPostgres.ps1`, Admin credentials panel, keyword-only knowledge without pgvector |
| 35 | Copilot without Ollama: `LOCAL_LLM=code` answers in code (`ai/composer.py`); optional llama.cpp CPU model, files prepared by `llm_local\Prepare-CpuModel.ps1` and imported in Admin |

**Quarter summaries:** `Project_Progress/Project_Quarter1_Summary.md` covers phases 0–25. **The user writes the Quarter 2 summary (phases 25–50) themselves**; do not write it unless asked.

## What is on by default on a fresh installation

**Off:**

- the scheduler (`SCHEDULER_ENABLED`)
- agents
- the language model (`AI_ENABLED`)
- the knowledge scan
- privileged execution, which also cannot be turned on

**On:**

- sign-in (`AUTH_REQUIRED`)
- graph history, once the scheduler runs
- the Oracle pool for interactive reads
- the Sentinel light look
- `APP_DB_LOC_POSTGRES=docker` and `LOCAL_LLM=ollama`, so a fresh `.env` behaves as before Phases 34 and 35

## Verification status

- **Unit and integration tests:** all pass (counts above).
- **Live Oracle runs (by the user):**
  - Phase 31 on MY19C, 2026-11-26.
  - Phase 32 `-Quick` on MY19C. MY19C is nearby, so the gain on the 300 ms remote link has not been measured yet.
- **Live runs not done end to end:** the full launchers for phases 32–35, because they stop the services on ports 8000 and 5173 and need the user.
- **Phase 34 setup script:** run end to end against a scratch database on this machine's PostgreSQL 16 (through a `psql` stand-in), and dropped afterwards.
- **Phase 35:** code answers checked on synthetic data and in the browser. The **real CPU model** (llama.cpp b12540, Qwen2.5-Coder 3B, in `models\`, downloaded by the user) was run with `llm_local\Test-LocalStack.ps1` against a scratch local database: 13–16 tokens per second, 3.3 GB RAM. Its wrong answers led to `model_may_refine` and `check_model_answer`.
- **Browser checks:** phases 23–33 were checked against synthetic data on the spare ports 8010/5180.
- **PowerShell, 2026-12-03:** every `.ps1` outside `ACBSEOD/` parses; launchers 31–35 pass `-CheckPrerequisites`; `Setup-LocalPostgres.ps1` (after the `-EnvFile` fix), `Test-LocalStack.ps1 -NoDownload` and `Prepare-CpuModel.ps1 -ListOnly` pass on a scratch database. Details in `Progress_Summary_Phase35.md`, "Documents and PowerShell checks".
- **Documents:** `Project_Artifacts/` holds three illustrated HTML pages and the deck `Oracle_Sentinel_ACBS_EOD.pptx` (see `07-docs.md`).

## Open items waiting on the user

| From | Item |
|---|---|
| 27 | Health and rules use the percent of allocated space (`used_pct`), not the percent of the autoextend maximum (`used_pct_of_max`). Switching changes alerting, so the user decides |
| 28 | The grant `SELECT ON SYS.V_$SQL_PLAN` (in `scripts/oracle/02_grant_readonly_monitoring.sql`) may not be applied on MY19C or PDBORCL yet |
| 26 | Should operators see schema counts without names? Asked; no answer yet |
| 32 | Run `test_real_phase32\Verify_Phase32_Real.ps1 -TnsAlias <remote alias> -Quick` against the remote database |
| 33 | Store a user's portal look with their account instead of the browser? Check the sign-in page in the console look |
| 34 | Only the launchers for phases 33–35 skip Docker when `APP_DB_LOC_POSTGRES=local` |
| 35 | Done on this machine with the user's download. Still open: a run on the 16 GB target CPU. The budgets (25 s, 180 s), the notes and drafts, and the rule that the model never replaces a vetted answer were the agent's choices |
| ACBSEOD | `ACBSEOD/` is an independent app that the user plans to remove from this repository and spin off. Until then, leave it alone |
| Later | Not built yet: the Fleet analyst and daily brief, the Advisor (a draft proposal from a finding), looks B and C, drift detection, Teams or webhook alerts, a worker process or second node |
