# Phase 35 — Copilot without Ollama: code answers and an optional CPU model

**Phase:** 35
**Status:** Implemented. This document was written before the code changes; section 12 records what changed while building it. **Not yet run with the real llama.cpp program** (see 12.2).
**Prerequisites:** [Phase 34 — Local PostgreSQL](Phase_34_Local_PostgreSQL.md)

## 1. What was asked

The user's words:

> "I will not have access to Ollama and LM studio on the target environment, would it be possible to download the LLM for a cpu based computer with 16 GB ram via the Application Co-pilot feature, if yes please also allow .env or a config file to choose between ollama and code based support for qwen 2.5 coder model or a smaller model and when the code based .env or config parameter suppose Local_LLM=code or Local_llm=ollama then when code based llm is active or some how working i need to mimic many of the answer via Co-pilot to come from the code assuming the response from the code based llm will be slow or may not happen so the codogn must compensate for that to mimic the LLM"

**Asked before writing this document:**

| Question | User's answer |
|---|---|
| How to run the model on the CPU | "i am fine with llama.cpp but what if the llama.cpp is now allowed in corporate secure env" |
| Default model | **Qwen2.5-Coder 3B** (the recommended option) |
| Internet on the target | **No internet**: files are always copied in by hand; the portal only imports and checks them |

**The answer to "what if llama.cpp is not allowed":** the CPU model is an optional add-on in this design. With `LOCAL_LLM=code`, every copilot answer is first built by the application's own code from the evidence, so the copilot works fully with **no model program at all** (`CODE_LLM_RUNTIME=none`). If security allows llama.cpp, the CPU model may improve an answer when it replies in time. If a vendor-signed runtime is required, ONNX Runtime GenAI (Microsoft) is the candidate for a later phase (section 11).

## 2. How the copilot uses a model today

| Step | With a model | Without a model today |
|---|---|---|
| Catalog questions (50 fixed questions) | Never uses the model | The same: answered from readings in code (`present_catalog`) |
| Routing | The supervisor (one model call) picks a specialist; the model may nominate up to 3 readings | Fixed patterns route (`ai_supervisor_enabled=False` path) |
| Database facts (a reading was taken) | The model explains the rows (`_compose`) | "The language model is not answering", the evidence list and the reading rows (`_fallback_structured`, `_with_reading`) |
| Oracle concepts (manuals) | The model explains, citing passages | "Oracle guidance needs the configured model" (`_advice_unavailable`) |
| Company policy | The model states the requirement from the policy passages | The cited evidence list |
| SQL draft | The model writes a draft | "A SQL example was not created" |
| Change request | The model writes guidance; the change is stored as a proposal, never run | A fixed refusal |
| Fleet answers | The model writes them from fleet rows | Rows only |
| Agents | The local model plans and concludes; the Verifier checks | Evidence-only findings |
| Knowledge embeddings | Ollama `nomic-embed-text` (768 numbers) | Word hashing (`HashingEmbeddingProvider`, keyword-like) |

So without Ollama, the copilot today mostly says "the model is not answering". This phase replaces those messages with real answers composed in code.

## 3. The changes

| # | Change | Effect |
|---|---|---|
| 1 | Setting `LOCAL_LLM` = `ollama` (today, the default) or `code` | Chooses how the local model is served |
| 2 | **Code answers** (`ai/composer.py`), used whenever `LOCAL_LLM=code` | Every copilot path gets an immediate answer in the model's format (summary, confidence, limitations, next steps), built from readings, stored records, manual and policy passages, and a built-in Oracle notes file |
| 3 | **Optional CPU model** through llama.cpp (`CODE_LLM_RUNTIME` = `llama_cpp` or `none`) | When the program and the model file are present and allowed, the app runs `llama-server.exe` on 127.0.0.1 and asks it to improve the code answer, within a time budget. If it is slow or missing, the code answer stands |
| 4 | **Model files: copied in, then imported in the portal** (Admin → Local CPU model, also linked from the Copilot page) | No internet on the target. `llm_local\Prepare-CpuModel.ps1` downloads the files on a computer that has internet, with SHA-256 checks. The portal imports and verifies them from a folder on the target |
| 5 | Optional CPU embeddings | With the `nomic-embed-text` GGUF present, knowledge search by meaning works without Ollama (768 numbers, the same as today). Without it, the existing word hashing is used |

## 4. Change 1 — settings

| Setting | Default | Meaning |
|---|---|---|
| `local_llm` | `ollama` | `ollama`: today's local provider (`AI_LOCAL_URL`). `code`: code answers, plus the CPU model when it is available |
| `code_llm_runtime` | `llama_cpp` | `llama_cpp`: start and use `llama-server.exe` when its files are present. `none`: never start a model program (corporate rule); code answers only |
| `code_llm_dir` | `models` (at the repository root) | Folder holding `llama.cpp\llama-server.exe` (with its DLLs), the GGUF model files and `manifest.json` |
| `code_llm_model_file` | `qwen2.5-coder-3b-instruct-q4_k_m.gguf` | The chat model. Smaller: `qwen2.5-coder-1.5b-instruct-q4_k_m.gguf`; larger: the 7B file |
| `code_llm_embed_file` | `nomic-embed-text-v1.5.Q8_0.gguf` | The optional embedding model. Empty means word hashing |
| `code_llm_port` | 8091 (embeddings on `code_llm_port + 1`) | 127.0.0.1 only |
| `code_llm_threads` | 0 (auto: physical cores minus one) | CPU threads |
| `code_llm_context` | 4096 | Context tokens. About 4 GB of RAM for the 3B model |
| `code_llm_answer_seconds` | 25 | How long a copilot answer waits for the CPU model before the code answer is shown |
| `code_llm_agent_seconds` | 180 | The same for agents, which run in the background |
| `code_llm_autostart` | `true` | Start the model program with the API when its files are present |

All of these are portal-editable (Admin → Configuration → **Local CPU model**), and also `.env` keys (`LOCAL_LLM=code` and so on). `local_llm=code` needs `ai_enabled=true` and `ai_provider=local`, as today for Ollama.

## 5. Change 2 — code answers (the code "mimics the model")

### 5.1 Decisions

| # | Decision | Why |
|---|---|---|
| 1 | **In code mode the code answer is always built first**, before any model call, and is the answer unless the CPU model returns a valid one within `code_llm_answer_seconds` | The user expects the model to be slow or absent. The operator never waits more than the budget, and never sees "the model is not answering" |
| 2 | Code answers use the same `StructuredAnswer` shape as model answers (`kind="code"`), so the portal shows them the same way, with the label **"Answered by Sentinel (code)"** | Operators see one kind of answer. The label is honest about the source |
| 3 | **Routing in code mode uses the fixed patterns.** The supervisor and nomination are skipped unless the CPU model is ready *and* `code_llm_supervisor=true` (default `false`) | A CPU routing call costs 3–8 s on every question. The fixed patterns route about two thirds of questions correctly; the composer covers the rest with an honest "what I can answer" list |
| 4 | Code answers never invent figures: every number comes from a reading, a stored record or a cited passage | Evidence over confidence, as everywhere |
| 5 | Every rule of the model path stays: no SQL is run, a change becomes a proposal, a company requirement comes only from a policy document, admin-only details are masked | The project's hard rules |

### 5.2 What the composer answers, by route

| Route | Code answer |
|---|---|
| **Database reading** (live or diagnosis) | One rule set per reading (memory, sessions, top SQL, waits, storage, tablespaces, FRA, backups, Data Guard, locks, jobs, users, parameters…) turns rows into:<br>- a headline: the worst finding first, with thresholds from `rules/default.yaml` where they exist;<br>- two to five facts with figures;<br>- what is normal;<br>- next steps (which tab to open, which runbook passage).<br>Confidence is high when the reading is complete, medium when partial |
| **Diagnosis** ("why is it slow") | Combines the performance reading, current incidents and recent ORA errors into "what stands out", ranked by severity, plus runbook passages |
| **Oracle concept** (manuals) | An extractive answer: the two or three sentences of the best manual passages that match the question, quoted with citations. For about 60 common terms (SGA, PGA, FRA, redo, undo, archivelog, tablespace, ORA-01555, ORA-00060 and others) a short definition from a built-in notes file (`ai/oracle_notes.yaml`) leads, marked "general Oracle guidance" |
| **Company policy** | The policy passages quoted with citations. With a database: the matching compliance result. No passage gives the existing "policy not found" answer |
| **SQL draft** | A template library (`ai/sql_templates.py`, about 25 read-only drafts: tablespace usage, top SQL, sessions by program, blocking, FRA usage, invalid objects…) chosen by keywords, marked "draft — not run". No match: the list of templates offered |
| **Change request** | A fixed explanation: changes are stored as proposals for approval and never run. It names the proposal type when one applies (tablespace extension) |
| **Fleet** | A ranked summary from the fleet rows (worst first, counts, which databases) |
| **Other** | What the copilot can answer, with guided questions for this scope |
| **Agents** | The Investigator's conclusion is built from the playbook's checks (which ones failed, with figures). The Verifier checks it like a model conclusion |

### 5.3 Files

| File | Change |
|---|---|
| `backend/src/sentinel/ai/composer.py` (new) | `compose(mode, question, outcomes, citations, scope) -> StructuredAnswer`, and the rule sets per reading |
| `backend/src/sentinel/ai/oracle_notes.yaml` (new) | Short definitions of common Oracle terms and errors, with manual references |
| `backend/src/sentinel/ai/sql_templates.py` (new) | Read-only SQL drafts, shown only |
| `backend/src/sentinel/ai/orchestrator.py` | `_compose` and the fleet and routing paths use the composer in code mode; the model only refines |
| `backend/src/sentinel/agents/runner.py` (or the Investigator) | Code conclusion in code mode |
| `frontend/src/CopilotPage.tsx` | Shows "Answered by Sentinel (code)" or "Local CPU model", and a note when the CPU model ran out of time |

## 6. Change 3 — the optional CPU model (llama.cpp)

### 6.1 Decisions

| # | Decision | Why |
|---|---|---|
| 1 | The app runs the official `llama-server.exe` (llama.cpp, CPU build) as a child process on 127.0.0.1, not a Python library inside the API | Works with Python 3.14 without a compiler. A slow answer uses another process, so the portal stays responsive. The process can be switched off by policy |
| 2 | A new provider talks to it through its OpenAI-compatible API (`/v1/chat/completions`, JSON response format) and reports itself as **local** | Agents and the copilot already require a local provider for evidence; nothing leaves the computer |
| 3 | The process is started with the API (`code_llm_autostart`) and stopped when the API stops. An Admin button starts, stops and restarts it. A crash is shown in Admin, with the program's last lines | Visible and controllable |
| 4 | **The process runs only after its files are verified** against `models\manifest.json` (SHA-256), written by the prepare script on the computer that downloaded them | No internet on the target, so the hashes must travel with the files. This also catches a corrupt copy |
| 5 | The model gets the same prompts as Ollama today. With `code_llm_context` 4096, the evidence is cut to fit | One prompt set |
| 6 | Expected speed on a modern 16 GB laptop CPU (3B Q4): about 10–20 tokens a second, so a 250-word answer takes 20–40 s. With the 25 s budget, short answers are refined and long ones keep the code answer | The user's concern that the model is slow |
| 7 | A copilot answer that timed out shows a **Ask the CPU model again (slow)** button. It runs once in the background with `code_llm_agent_seconds`, and replaces the answer when it finishes | The operator chooses to wait |

### 6.2 Files

| File | Change |
|---|---|
| `backend/src/sentinel/ai/cpu_runtime.py` (new) | Start, stop and health of `llama-server`; argument list; status for Admin |
| `backend/src/sentinel/ai/providers/cpu.py` (new) | The OpenAI-compatible provider for the runtime (name `local`) |
| `backend/src/sentinel/ai/gateway.py` | `build_gateway` chooses the CPU provider when `local_llm=code` |
| `backend/src/sentinel/knowledge/embeddings.py` | A CPU embedding provider (llama-server `/v1/embeddings`, 768 numbers) |
| `backend/src/sentinel/main.py` | Start and stop the runtime in the lifespan |

## 7. Change 4 — getting the model files onto a target with no internet

### 7.1 On a computer with internet: `llm_local\Prepare-CpuModel.ps1`

1. Downloads, over HTTPS, from pinned addresses:
   - the llama.cpp Windows CPU release zip (a fixed release tag, from GitHub);
   - `qwen2.5-coder-3b-instruct-q4_k_m.gguf` (Hugging Face, Qwen's own repository);
   - optionally the 1.5B or 7B model, and `nomic-embed-text-v1.5.Q8_0.gguf`.
2. Unpacks `llama-server.exe` and its DLLs.
3. Computes SHA-256 for each file. Where the publisher shows a hash (Hugging Face shows one for each large file, and GitHub for release assets), it compares them and stops on a mismatch.
4. Writes `manifest.json`: file, size, SHA-256, source address, release or revision, and the download date.
5. Leaves one folder, `sentinel-cpu-model\`, to copy onto the target (USB, share). It is about 2.2 GB for the 3B model plus embeddings.

### 7.2 On the target, in the portal (Admin → Local CPU model; a link on the Copilot page for administrators)

- **Import from folder:** the administrator types the folder path. The app copies the files listed in its `manifest.json` into `code_llm_dir`, checks every SHA-256, and reports each file as verified, missing or wrong.
- **Check files** re-verifies what is already in place.
- **Start / Stop / Test:**
  - Test sends one short prompt and shows tokens per second and the time to the first token.
  - The status shows the model name, the file size, RAM in use, and whether the program is running.
- Importing, starting and stopping need `config.write` and are audited.

The user asked for "download via the Copilot feature". With no internet on the target, the portal *imports and verifies*; the download itself happens with the prepare script. If a target with internet is used later, the same script runs there directly.

### 7.3 Files

| File | Change |
|---|---|
| `llm_local\Prepare-CpuModel.ps1`, `llm_local\README.md` (new) | Download, verification and manifest |
| `backend/src/sentinel/ai/cpu_files.py` (new) | Manifest reading, import, SHA-256 checks |
| `backend/src/sentinel/api/v1/admin.py` | `GET /api/v1/admin/cpu-model`, `POST .../import`, `POST .../verify`, `POST .../start`, `POST .../stop`, `POST .../test` |
| `frontend/src/AdminPage.tsx`, `frontend/src/CopilotPage.tsx`, `frontend/src/api.ts` | The panel and the Copilot link |

## 8. What does not change

- `LOCAL_LLM=ollama` (the default) behaves exactly as today.
- Hosted models are unchanged and are still never a fallback.
- No migration.
- Every hard rule: read-only Oracle, no SQL from a person or a model, proposals not run, policy only from policy documents.

## 9. Risks

| Risk | Handling |
|---|---|
| Security does not allow `llama-server.exe` | `CODE_LLM_RUNTIME=none`. The code answers stand alone; nothing is started |
| The CPU is too slow | The budget keeps waits short; the 1.5B model; code answers |
| 16 GB RAM shared with the API, PostgreSQL and the portal | 3B Q4 at a 4096 context uses about 4 GB; Admin shows the RAM in use. 7B is not the default |
| Code answers read as mechanical | They follow the model's format, lead with the finding, and are labelled as code. Tests compare them with real-model answers for the same evidence |
| A wrong file is copied in | SHA-256 against the manifest; the program will not start unverified |
| A port conflict on 8091/8092 | Configurable; the error is shown in Admin |

## 10. How to verify

**Backend tests:**

- every route answers in code mode without a model;
- no answer says "model is not answering";
- figures in code answers come from the evidence;
- the budget: a fake slow provider gives the code answer, and a fast one gives the model answer;
- `code_llm_runtime=none` starts nothing;
- manifest import and hash checks, including a wrong file;
- runtime arguments;
- Admin permissions and audit.

**Frontend tests:** the labels, the "ask again" button, the Admin panel.

**Live check, on this machine:**

- with Ollama stopped and `LOCAL_LLM=code`: the 53-question routing set and twenty end-to-end answers in code only;
- **then with the real llama.cpp and the 3B model**: timings and answers. This depends on the files being downloaded (about 2.2 GB) with the prepare script, which I will ask before running.

**Launcher:** `test_real_phase35\Verify_Phase35_Real.ps1` runs the copilot checks in code mode.

## 11. Not included

- ONNX Runtime GenAI or another vendor runtime (a later phase, if llama.cpp is refused).
- GPU use.
- Downloading from the portal when the target has internet. The prepare script can run on the target instead.
- Fine-tuning.

## 12. What changed while building it, and results

### 12.1 What changed while building it

| # | Change | Why |
|---|---|---|
| 1 | **llama.cpp's newest "release" (v1.1.0) holds only a tag file.** Its builds are pre-releases named `bNNNNN`. The prepare script takes the newest build that is **at least 14 days old** and has `*-bin-win-cpu-x64.zip` (`-MinAgeDays`, `-LlamaTag`) | Found with `-ListOnly`: "latest" pointed at a release with no Windows build. Avoiding a build published hours ago is also safer |
| 2 | Agents keep their existing evidence-only path when the CPU model is not running, instead of a new code conclusion | It already ends in plain code with the Verifier. The CPU model, when running, is used by agents as the local provider |
| 3 | The start-up check of the model files compares sizes only; **Check files** and **Start** in Admin hash every file | Hashing 2 GB at every API start delays the start-up. The files were hashed when imported |
| 4 | Code answers lead with the built-in note when the question asks what something is, even when a reading was taken. Change requests are recognised in code ("add 10 GB to USERS"). Lines ending in ":" are not listed as findings. Lists have a blank line before them | Found by reading sample answers and in the browser: "What is the PGA?" returned only the reading; the change request fell through; a heading was shown as a finding; Markdown joined the list into one line |
| 5 | The "ask again" button creates a new turn (the same question with `slow: true`) instead of replacing the answer | Simpler and honest: both answers stay visible |
| 6 | `embedding_provider` keeps its three values. In code mode, `ollama` means "the CPU embedding model", or word hashing when `code_llm_embed_file` is empty | No new setting value to validate |

### 12.2 Results

| Check | Result |
|---|---|
| Backend | 705 passed, 1 skipped (25 new in `tests/ai/test_phase35_code_copilot.py`) |
| Frontend | 122 passed (2 new in `Phase35.test.tsx`); `tsc` and colour tokens clean |
| Ruff, mypy | Clean on new and changed files (`ai/gateway.py` keeps 6 earlier mypy findings) |
| Sample answers (synthetic database, code mode, no model) | Ten questions:<br>- **Tablespaces:** USERS 96 % flagged first.<br>- **Blocking:** the blocked session and the ORA-00060 deadlock.<br>- **PGA:** definition, then the reading.<br>- **ORA-01555:** the built-in note.<br>- **SQL:** the top-CPU draft.<br>- **"Add 10 GB":** the proposal explanation.<br>- **Memory, ORA errors and backups:** from their readings.<br>None says the model is not answering |
| Browser (ports 8010/5180, code mode) | Database copilot answers labelled **Code answer**, with lists and SQL blocks rendered. The Admin panel and the Copilot's "ask again" button are covered by tests |
| Prepare script | `-ListOnly` resolved llama.cpp **b12535** (2026-11-19, 25 MB), `qwen2.5-coder-3b-instruct-q4_k_m.gguf` (2,007 MB) and `nomic-embed-text-v1.5.Q8_0.gguf` (139 MB), each with the publisher's SHA-256; 2.12 GB in all. **Nothing was downloaded** |
| Real llama.cpp | **Not run yet.** It needs the 2.1 GB download, which waits for the user's approval |
| Launcher | `Verify_Phase35_Real.ps1` parses and passes `-CheckPrerequisites`. Not run in full (it stops ports 8000 and 5173) |

### 12.4 Added after the build: `llm_local\Test-LocalStack.ps1`

The user asked for one script that tests the local model with the local PostgreSQL and does all the preparation. It tries a download, then a local copy, and otherwise falls back to code answers only; the files are moved to the target by FTP.

**How it works:** the helper `llm_local\local_stack.py` loads settings as the API does (stored values over `.env`) and runs everything in its own process. It does not touch ports 8000 and 5173. It changes settings only in `app_config` (audited as `test-local-stack`) and puts them back at the end.

**Checked on a scratch local database (`sentinel_p35_check`, dropped afterwards):**

| Case | Result |
|---|---|
| No files, `-NoDownload` | Fell back to code answers only; 5 of 5 answered |
| Damaged FTP copy (one file differs from the manifest) | Import refused it and removed the bad file; fell back to code |
| Intact copy whose program cannot run | Imported and verified; the start failed with the Windows error shown; code answers still worked |
| Online, unattended (no one to answer the download question) | No download; code fallback |
| Settings | Put back each time |

**Found and fixed:**

- **A `.env` saved by Windows PowerShell 5.1 starts with a byte-order mark,** which hid the first key (`SECRET_KEY`). Settings now read `.env` as `utf-8-sig`, and `config/env_file.py` keeps the mark while matching keys without it. A test was added.
- **"Please add 10 GB to the USERS tablespace" in fleet chat** went to the data-file-size finder. In code mode a change request is now recognised first. A test was added.

**Results:** backend 707 passed.

### 12.5 The real CPU model (2026-12-03)

The user downloaded the files into `models\` with `Prepare-CpuModel.ps1 -OutDir .\models`:

- llama.cpp b12540 (54 files);
- Qwen2.5-Coder 3B Q4_K_M;
- nomic-embed Q8_0.

`Test-LocalStack.ps1` then ran the real model against a scratch local database (dropped afterwards).

| Measure | Result (this machine, Intel Core Ultra 9) |
|---|---|
| Files | 54, all SHA-256 verified |
| Start and short prompt | Ready; short prompt in 0.5–0.8 s, **13–16 tokens per second**, **3.3 GB RAM** |
| Answers by the model | 2.6–9.8 s each |

**Two bugs in the prepare script, fixed:**

- **`manifest.json` was written with a byte-order mark** (Windows PowerShell 5.1 `Set-Content -Encoding UTF8`), so it could not be read. The script now writes UTF-8 without a BOM, and `cpu_files.read_manifest` reads `utf-8-sig`.
- **A relative `-OutDir` (`.\models`) gave wrong llama.cpp names in the manifest** ("llama.cpp/-OracleSentinelAI/models/llama.cpp/..."). The script now resolves the full path first. The user's manifest was repaired in place: the names were corrected, the SHA-256 values untouched, and every file was then re-verified.

**What the 3B model got wrong, and the guards added:**

| Seen | Guard |
|---|---|
| It defined ORA-01555 as a rollback error, and wrote its own SQL | `composer.model_may_refine`: the model never replaces a built-in note, a vetted SQL draft, a change, a policy or the "what I can answer" text. It only explains readings, or concepts without a note |
| It called a 96 % tablespace "not fully utilized", blamed CPU at 25 %, and wrote "No ORA errors" beside an ORA-00600, or when the reading was unavailable | `composer.check_model_answer`, like the agents' Verifier, rejects a model answer that:<br>- quotes no figure from the reading;<br>- uses a figure or ORA code that is not in it;<br>- denies or ignores a severe finding;<br>- or explains a reading that was unavailable.<br>The code answer is then shown, with the reason |

**After the guards:**

- **Code answers stood** for the FRA, ORA-01555, the SQL draft and the change request.
- **The model's answer was used** for fleet incidents, and for tablespaces ("USERS at or above 80 percent", grounded).
- **Rejected for code:** the slowness and ORA-error answers.

Backend 711 passed.

### 12.3 Open choices

- The default model is 3B Q4_K_M (the user's choice). The answer budget is 25 s, the agent budget 180 s, and the CPU model does not route (`code_llm_supervisor=false`): those three are mine.
- The built-in Oracle notes (42 topics) and SQL drafts (21) are mine and can be extended.
- If llama.cpp is refused, a vendor runtime such as ONNX Runtime GenAI is a later phase.

