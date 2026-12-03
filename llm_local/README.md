# Local CPU model for Oracle Sentinel (Phase 35)

Use this when the target computer has no Ollama, no LM Studio and no internet. The spec is [Phase_35_Code_Copilot.md](../Phase_35_Code_Copilot.md).

## How the copilot works without a model

With `LOCAL_LLM=code`, every copilot answer is first built by Sentinel's own code from the evidence: readings, stored records, and manual and policy passages. The copilot therefore works with no model program at all.

**If your security rules do not allow llama.cpp**, set `CODE_LLM_RUNTIME=none`. Nothing is downloaded or started, and the code answers stand alone.

**When llama.cpp is allowed:**

- Sentinel runs `llama-server.exe` on 127.0.0.1 with a GGUF model.
- It asks the model to improve an answer, for at most `CODE_LLM_ANSWER_SECONDS` (25). If the model is slower, the code answer is shown with a note.
- **Ask the CPU model again (slow)** waits up to `CODE_LLM_AGENT_SECONDS` (180).

## 1. On a computer with internet

```powershell
.\llm_local\Prepare-CpuModel.ps1 -ListOnly
```

```powershell
.\llm_local\Prepare-CpuModel.ps1
```

| Option | Default | Use |
|---|---|---|
| `-Model` | `3b` | `1.5b`, `3b` or `7b`: Qwen2.5-Coder Instruct, Q4_K_M quantisation, from Qwen's own Hugging Face repository |
| `-NoEmbed` | off | Leave out `nomic-embed-text-v1.5.Q8_0.gguf`; knowledge search then uses word hashing |
| `-LlamaTag` | `latest` | `latest` means the newest llama.cpp build at least `-MinAgeDays` old (14). `bNNNNN` picks one build exactly |
| `-OutDir` | `.\sentinel-cpu-model` | Output folder |
| `-ListOnly` | off | Show the files, sizes and publisher hashes, then stop |

The script checks each download against the SHA-256 that GitHub (llama.cpp) and Hugging Face (models) publish, and stops on a mismatch. It then writes `manifest.json` with every file's size and SHA-256.

**Sizes for the 3B model with embeddings:** about 2.1 GB in total (llama.cpp 25 MB, model 2.0 GB, embeddings 139 MB).

## 2. Copy the folder to the target

Use a USB stick or a share, and copy the whole `sentinel-cpu-model` folder.

## 3. On the target, in the portal

1. In Admin → Configuration → **Local CPU model**, set:
   - `local_llm` = `code`
   - `code_llm_runtime` = `llama_cpp`
   - `code_llm_model_file`, if you prepared another model (the script prints the name)
2. In Admin → **Local CPU model**, enter the folder path in **Import from folder**, for example `E:\sentinel-cpu-model`.
   - The files are copied into `code_llm_dir` (default `models` at the repository root), and each SHA-256 is checked.
   - A file that differs is removed.
3. Click **Start**. The status shows *Loading*, then *Ready*. **Test** reports the answer time and tokens per second.
4. Also check, in Admin → Configuration:
   - Language model: `ai_enabled=true` and `ai_provider=local`.
   - Knowledge: `embedding_provider` stays `ollama`. In code mode it means "the CPU embedding model", or word hashing when `code_llm_embed_file` is empty.

The model starts by itself with the API (`code_llm_autostart`) once its files are in place.

## 4. Test everything with one script

`Test-LocalStack.ps1` tests the local PostgreSQL and the copilot's CPU model together. It does not start or stop the API or the portal.

```powershell
.\llm_local\Test-LocalStack.ps1
```

```powershell
.\llm_local\Test-LocalStack.ps1 -ImportFrom D:\ftp\sentinel-cpu-model -TnsAlias MY19C -DefenderScan
```

**What it does:**

1. Checks the application database: version, pgvector, search mode, schema. `-SetupPostgres` runs `postgres_local\Setup-LocalPostgres.ps1` first if the database does not answer.
2. Gets the model files. The first good source wins:
   - `models\` already verified;
   - `-ImportFrom <folder>` (an FTP or USB copy);
   - a download when the internet answers (it asks first; `-Yes` skips the question, `-NoDownload` never downloads);
   - otherwise **code answers only** (`CODE_LLM_RUNTIME=none`).

   Every file's SHA-256 is checked against `manifest.json`, so a file damaged in transfer is refused and removed. `-DefenderScan` also scans the folder with Microsoft Defender.
3. Stores `local_llm=code`, `code_llm_runtime`, `ai_enabled=true` and `ai_provider=local` in `app_config` for the test (audited).
4. Starts the CPU model and reports tokens per second and RAM. It asks five fleet questions, plus three database questions with `-TnsAlias`, and shows for each whether code or the CPU model answered, and how long it took.
5. Stops the model and puts the settings back. With `-KeepSettings` they stay, so the API uses them after a restart.

`-CodeOnly` skips the model files. `-AnswerSeconds` (60) and `-LoadSeconds` (180) set the waits.

**FTP:** transfer in **binary** mode. The manifest proves the bytes are the ones the prepare script downloaded from the publisher; it does not prove they are virus-free, which is what `-DefenderScan` is for.

## 5. Run the portal without any model

`Start-NoLlmRun.ps1` prepares and starts Oracle Sentinel with no language model at all (`LOCAL_LLM=code`, `CODE_LLM_RUNTIME=none`), on the local PostgreSQL.

```powershell
.\llm_local\Start-NoLlmRun.ps1 -Interactive
```

**What it does:**

1. Stops any running instance of this app: the API, the portal, the CPU model, and anything on ports 8000 or 5173. It leaves ACBSEOD alone.
2. Checks Python, the backend, Node and the portal packages, and installs whatever is missing.
3. Sets up `.env`:
   - creates it from `.env.example` if missing;
   - generates `SECRET_KEY` only while it is the placeholder;
   - writes the no-model keys, sign-in, and the administrator (it asks for a password only when none is set).
4. Checks the Oracle password and `tnsnames.ora`, unless `-Synthetic` is given.
5. Prepares the database:
   - runs `Setup-LocalPostgres.ps1` when needed;
   - brings the schema to head;
   - copies the `.env` values for AI, sign-in, the scheduler and synthetic mode into `app_config`, because stored values win at start-up;
   - checks the administrator account.
6. With `-Interactive`, starts the API and the portal in two windows, waits for both, and opens `http://localhost:5173/`.

**Switches:**

| Switch | Effect |
|---|---|
| `-Synthetic` | No Oracle needed |
| `-Scheduler` | Turns on collection |
| `-AdminUser <name>` | Names the administrator account |
| `-ResetAdminPassword` | Resets the account to the `.env` password |
| `-ResetDbPassword` | Gives `sentinel_app` a new password |
| `-TestCopilot [-TnsAlias X]` | Runs `Test-LocalStack.ps1 -CodeOnly` |
| `-NoBrowser` | Does not open the browser |
| `-StopOnly` | Only stops a running instance |

## What to expect on a 16 GB laptop CPU

| Model | File | RAM (4096 context) | Speed (rough) | A 250-word answer |
|---|---|---|---|---|
| Qwen2.5-Coder 1.5B | 1.0 GB | about 2.5 GB | 20–40 tokens/s | 10–20 s |
| **Qwen2.5-Coder 3B** (default) | 2.0 GB | about 4 GB | 10–20 tokens/s | 20–40 s |
| Qwen2.5-Coder 7B | 4.7 GB | about 7 GB | 4–8 tokens/s | 60–120 s |

**Settings that affect speed:**

- `code_llm_threads`: 0 = cores minus one.
- `code_llm_context`: 4096. More context uses more RAM.
- `code_llm_answer_seconds`: 25. Set it to 0 to never wait (code answers only, the model is used for agents).
- `code_llm_supervisor`: false. When true, the CPU model also routes questions, which adds a few seconds to each one.

## Troubleshooting

| What you see | Meaning |
|---|---|
| "The llama.cpp program or the model file is missing or not verified" | Import the folder, or **Check files**: the list shows which file is missing or has a wrong hash |
| Status stays *Loading* | A large model takes time to load. See *Last lines from llama-server* |
| A port error in the last lines | Another program uses `code_llm_port` (8091) or 8092. Change `code_llm_port` |
| Answers always say the CPU model did not answer in time | Use a smaller model, raise `code_llm_answer_seconds`, or use **Ask the CPU model again (slow)** |
