# Phase 35 Implementation Summary — Copilot without Ollama

**Status:** With `LOCAL_LLM=code`, the copilot answers every question from the evidence in code, with no language model. An optional CPU model (llama.cpp with Qwen2.5-Coder 3B) may improve an answer when it replies in time. Its files are prepared on a computer with internet and imported in Admin. Automated checks pass, code answers were checked on synthetic data and in the browser, and **the real CPU model was run on this machine** with the user's download (see "The real CPU model"). Product documents and a presentation followed (see "Documents and PowerShell checks").<br>
**Phase specification:** [Phase 35 — Copilot without Ollama](../Phase_35_Code_Copilot.md), written before the code changes.<br>
**Previous summary:** [Phase 34 — Local PostgreSQL](./Progress_Summary_Phase34.md)<br>
**Architecture:** [docs/architecture.md](../docs/architecture.md)

The migration head stays `0013`, and there are no Oracle changes. Privileged execution stays disabled.

## What was asked

1. The target has no Ollama, no LM Studio and no internet. Can an LLM for a 16 GB CPU computer be fetched through the copilot feature?
2. A `.env` or config choice: `Local_LLM=code` or `Local_LLM=ollama`, with Qwen 2.5 Coder or a smaller model.
3. In code mode, many answers must come from code, because the CPU model will be slow or may not answer at all.
4. Asked before building, the user chose:
   - Qwen2.5-Coder 3B;
   - no internet on the target;
   - "fine with llama.cpp but what if the llama.cpp is not allowed in corporate secure env". The answer: code answers work alone, and `CODE_LLM_RUNTIME=none` forbids the program.

## What changed

| Area | Change |
|---|---|
| Settings (Admin, Local CPU model) | `local_llm` (ollama or code), `code_llm_runtime` (llama_cpp or none), `code_llm_dir`, `code_llm_model_file`, `code_llm_embed_file`, `code_llm_port`, `code_llm_threads`, `code_llm_context`, `code_llm_answer_seconds` (25), `code_llm_agent_seconds` (180), `code_llm_autostart`, `code_llm_supervisor` (false) |
| Code answers | `ai/composer.py` answers every route in the model's shape:<br>- **readings:** the reading's headline, what stands out (most severe first), the main figures, and next steps naming the tab;<br>- **concepts:** a built-in note plus the best manual sentences;<br>- **policy:** policy passages only;<br>- **SQL:** read-only drafts;<br>- **changes:** proposals;<br>- **anything else:** what the copilot can answer.<br>`ai/oracle_notes.yaml` holds 42 topics and `ai/sql_templates.py` 21 drafts. In code mode the fixed patterns route |
| CPU model | `ai/cpu_runtime.py` starts `llama-server.exe` on 127.0.0.1 (chat on 8091, embeddings on 8092), only from verified files. `ai/providers/cpu.py` reports itself as local and is available only while the program answers. The orchestrator waits `code_llm_answer_seconds`, then keeps the code answer and says why |
| Files | `ai/cpu_files.py`: `manifest.json` with SHA-256 per file; import from a folder in the background (a bad copy is removed); checks. `llm_local\Prepare-CpuModel.ps1` downloads on a computer with internet:<br>- llama.cpp: the newest Windows CPU build at least 14 days old;<br>- Qwen Q4_K_M from Qwen's repository;<br>- nomic-embed.<br>It compares each file with the publisher's SHA-256 and writes the manifest |
| Admin | **Local CPU model** panel: mode, program, files with their state, import from folder, Check files, Start, Stop, Test (tokens per second), and the program's last lines |
| Copilot | "Code answer" label; "Local CPU model" in the header; **Ask the CPU model again (slow)**, which sends `slow: true` and waits `code_llm_agent_seconds` |
| Embeddings | In code mode: the CPU nomic model, or word hashing when no file is set |
| Launcher | `test_real_phase35`: sets `local_llm=code`, asks five questions on the registered database, prints each answer's kind and time and the CPU model's state, and restores the setting |

## Found while building

- **llama.cpp releases:** the newest "release" has no Windows build; builds are pre-releases named `bNNNNN`. The prepare script now picks a build at least 14 days old.
- **Sample answers:** "What is the PGA?" answered with the reading only, "Add 10 GB to USERS" was not seen as a change, a heading line was listed as a finding, and "96.0 percent" was not flagged. All are fixed.
- **Browser:** Markdown joined the "What stands out" list into one line; a blank line before each list fixes it.

## Files

- **Backend (new):** `ai/composer.py`, `ai/oracle_notes.yaml`, `ai/sql_templates.py`, `ai/cpu_files.py`, `ai/cpu_runtime.py`, `ai/providers/cpu.py`
- **Backend (changed):** `ai/orchestrator.py`, `ai/gateway.py`, `api/v1/admin.py`, `api/v1/chat.py`, `knowledge/embeddings.py`, `config/settings.py`, `config/store.py`, `main.py`, `pyproject.toml` (package data)
- **Frontend:** `AdminCpuModel.tsx` (new), `AdminPage.tsx`, `CopilotPage.tsx`, `api.ts`, `styles.css`
- **Tests:** `backend/tests/ai/test_phase35_code_copilot.py`, `frontend/src/Phase35.test.tsx` (new), `frontend/src/AdminPage.test.tsx` (stub)
- **Model files:** `llm_local\Prepare-CpuModel.ps1`, `llm_local\README.md`; `models/` is ignored by git
- **Launcher:** `test_real_phase35\` (`.env` copied, not committed)
- **Docs:** `Phase_35_Code_Copilot.md`, `docs/architecture.md`, `docs/operations-runbook.md`, `.env.example`

## Verification

| Check | Result |
|---|---|
| Backend | 705 passed, 1 skipped (25 new) |
| Frontend | 122 passed (2 new); TypeScript and colour tokens clean |
| Ruff, mypy | Clean on new and changed files |
| Code answers | Ten sample questions on a synthetic database without any model, all answered from the evidence |
| Browser | Code answers in the database copilot, with lists and SQL drafts rendered |
| Prepare script | `-ListOnly` resolved real files and hashes (llama.cpp b12535, 3B model 2,007 MB, embeddings 139 MB). Nothing downloaded |
| Real llama.cpp | Run later with the user's download: see "The real CPU model" |
| Launcher | Parses; prerequisites pass. Not run in full (it stops 8000/5173) |

## Added after the build

`llm_local\Test-LocalStack.ps1` tests the offline stack in one run:

- the local PostgreSQL;
- the model files: already verified, then an FTP or USB copy, then a download when online, else code answers only;
- SHA-256 checks, with optional Defender scan;
- the copilot questions, with the settings put back afterwards.

It was checked on a scratch local database for four cases: no files, a damaged copy, a program that cannot run, and online but unattended. The run found two problems, both fixed with tests: a `.env` with a byte-order mark lost its first key, and a fleet change request was read as a size question. Backend 707 passed.

## The real CPU model

Run on this machine with the user's download in `models\`:

| Measure | Result |
|---|---|
| Speed | 13–16 tokens per second |
| RAM | 3.3 GB |
| Answers | 3–10 s each |

**Fixed in the prepare script:**

- **Manifest with a byte-order mark:** `manifest.json` was written with a BOM and could not be read.
- **Wrong runtime names:** a relative `-OutDir` produced wrong file names in the manifest. The user's manifest was repaired with its hashes unchanged, and re-verified.

**What the 3B model got wrong:** it gave a wrong ORA-01555 definition, and wrote answers about readings that contradicted the evidence, or answered with no evidence at all.

**Guards added in code:**

- the model never replaces a vetted answer (a note, a SQL draft, a change, a policy);
- its answers about readings must pass `check_model_answer` (figures, ORA codes and severe findings from the evidence), or the code answer is shown with the reason.

Backend 711 passed.

## Documents and PowerShell checks (2026-12-03)

**Documents in `Project_Artifacts/`** (for readers outside the code):

| File | Content |
|---|---|
| `Product_Architecture_with_APIKey.html` | Architecture, workflow, Docker, PostgreSQL and pgvector, remote refresh, the copilot with a hosted or GPU model. Inline SVG diagrams, works offline |
| `Product_Architecture_with_LLM_in_code.html` | The same for the offline target: code answers and the CPU model from `models\` |
| `HowToRun_with_CodeLLM.html` | Step-by-step run on an offline target, including `Test-LocalStack.ps1 -NoDownload` |
| `Oracle_Sentinel_ACBS_EOD.pptx` | 28 slides with speaker notes, aimed at the problem the product solves: shared privileged passwords, ad-hoc SQL, EOD status buried in the ACBS GUI, failures found late. Demo from logon to the EOD step grid, security, modern UI, before and after, deployment |

The HTML pages are rebuilt with `.\.venv\Scripts\python.exe Project_Artifacts\_sourceuild.py`. The deck was built with pptxgenjs outside the repository; edit it in PowerPoint. Its screenshots come from the portal on synthetic data (ports 8010/5180), and its "typical EOD night" is labelled as an illustrative scenario. No statistics were invented.

**PowerShell checks** (none stops ports 8000/5173 or touches the root `.env`):

| Check | Result |
|---|---|
| All 35 `.ps1` files outside `ACBSEOD/` | Parse with the Windows PowerShell 5.1 parser, no errors |
| Launchers 31–35, `-CheckPrerequisites` | Pass |
| `Setup-LocalPostgres.ps1` on a scratch database through the `psql` stand-in | Create (32 tables, schema `0013`, pgvector), `-CheckOnly`, `-ResetPassword -GeneratePassword`, `-ExportSql` (556 lines): pass after the `-EnvFile` fix (see the Phase 34 summary). Scratch database and role dropped |
| `Test-LocalStack.ps1 -NoDownload` on that database | 54 files verified; CPU model ready in 0.8 s for a short prompt, 13.8 tokens per second, 3,336 MB RAM; 5 questions answered (4 in code at once, 1 by the CPU model in 3.4 s); settings put back |
| `Prepare-CpuModel.ps1 -ListOnly` | Resolved llama.cpp b12541 (24 MB), the 3B model (2,007 MB) and the embeddings (139 MB) with their SHA-256; nothing downloaded |

Not run: the full launchers for phases 32–35, which stop the services on 8000/5173.

## Follow-up: no-LLM run and copilot dropdown (2026-12-03)

- `llm_local\Start-NoLlmRun.ps1` (+ `no_llm_run.py`): stops a running instance (8000/5173, the API, vite, llama-server; never ACBSEOD), checks the tools, `.env`, Oracle files and the local PostgreSQL, brings the schema to head, aligns `app_config` with `.env`, checks the administrator; `-Interactive` starts the API and the portal and opens the browser. Run by the user; its first run stopped on a StrictMode error on an empty object, which was fixed.
- No-LLM mode (`gateway.no_llm_mode`: AI off, or `LOCAL_LLM=code` with `CODE_LLM_RUNTIME=none`):
  - the copilot dropdown selects "No LLM · answers built in code" and lists Local, Hosted Claude and Hosted OpenAI disabled (model names only);
  - `resolve_gateway` ignores a model choice;
  - the disclosure reads "No language model is used…";
  - `llm_enabled` is false, and the badge and answer footer say "No LLM".
- Tests: 713 backend (2 new in `test_model_choice.py`) and 123 portal (1 new). Checked in the browser on 8010/5180 with a scratch SQLite database.
- Found: `.env` written with `APP_DB_VECTORS=off` makes `test_migrations.py::test_postgresql_migration_sql_contains_jsonb_and_indexes` fail. Run the tests with `$env:APP_DB_VECTORS='auto'`.

## Open decisions

- The answer budget (25 s), the agent budget (180 s), and the CPU model not routing questions are my choices.
- The notes and drafts are mine; they can be extended.
- If llama.cpp is refused by security, a vendor runtime (ONNX Runtime GenAI) is a later phase.
