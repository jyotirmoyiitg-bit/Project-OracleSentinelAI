# Coding summary — start here

This folder lets a coding agent (Claude Code, Junie, Copilot, or a person new to the code) understand Oracle Sentinel AI and work on it safely without reading the whole repository first.

**Last refreshed:** 2026-12-03, after Phase 35. Check the newest `Phase_NN_*.md` at the repository root (and `git log` if the copy has a `.git` folder). If a phase is newer than the one named here, read its spec and progress summary, then update this folder (see "Keeping this folder current" below).

## Read in this order

| # | File | Read it for | When |
|---|---|---|---|
| 1 | [01-state.md](01-state.md) | What exists now: phases, test counts, schema head, what is uncommitted, open items | Every session |
| 2 | [02-rules.md](02-rules.md) | The hard rules (read-only Oracle, no SQL from people or models, licences, privacy) and how the user wants work done | Every session, before changing anything |
| 3 | [03-code-map.md](03-code-map.md) | Where things live: backend packages, API routers, portal pages, tests, launchers | Before touching code |
| 4 | [04-app-domain.md](04-app-domain.md) | What the product does: databases, readings, collection, incidents, copilot, agents, ACBS EOD, roles, licences | When the task touches a feature |
| 5 | [05-howto.md](05-howto.md) | Commands and step-by-step recipes: run, test, add a reading, a tab, a setting, a migration, a phase | When doing the work |
| 6 | [06-decisions.md](06-decisions.md) | Decisions already taken, phase by phase, and the choices still open for the user | Before proposing a design |
| 7 | [07-docs.md](07-docs.md) | Every other document in the repository and what each one is for | When you need more depth |

## The project in five lines

- **What it is:** a browser portal (React + TypeScript, Vite) and one FastAPI process (Python 3.14) that monitor registered Oracle databases.
- **How it reaches Oracle:** through one read-only account, `GSYSTEM`, by TNS alias, with python-oracledb in thin mode. Nothing is installed on the database hosts.
- **Where data lives:** PostgreSQL in Docker or installed locally (`APP_DB_LOC_POSTGRES`), with pgvector when available, migrations by Alembic. The schema head is `0013`.
- **What it does:** collects metrics on a schedule, reads the alert log, opens incidents, checks compliance, forecasts growth, and shows each database live in tabs (GraphDB, WaitDB, SessionDB, ACBS EOD, MemoryDB, StorageDB, ParameterDB, AlertDB).
- **The AI parts:** a copilot and agents explain fixed read-only readings with a local model (Ollama), or, with `LOCAL_LLM=code`, answers built in code plus an optional llama.cpp CPU model. No statement ever comes from a person or a model, and nothing changes a database.

## Keeping this folder current

At the end of every phase, the agent that built it updates:

- `01-state.md`: phase list, test counts, schema head, open items;
- `06-decisions.md`: a row for the phase and any new open choices;
- `03-code-map.md` and `05-howto.md`, if files or steps changed.

Keep each file factual and short, and link to the phase spec instead of copying it. The per-phase sources of truth stay where they are:

- `Phase_NN_*.md` (spec)
- `Project_Progress/Progress_Summary_PhaseNN.md` (what was built)
- `docs/architecture.md`
- `docs/operations-runbook.md`
