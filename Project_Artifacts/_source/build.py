"""Build the three Project_Artifacts pages."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from kit import arrow, box, code, figure, lane, page, path, pill, section, svg, table, text  # noqa: E402
from shared import (  # noqa: E402
    copilot_common, sec_architecture, sec_docker, sec_postgres, sec_remote, sec_workflow, sec_working,
)

OUT = Path(__file__).resolve().parents[1]
OUT.mkdir(exist_ok=True)


# ============================== Page 1: with API key (hosted) and local GPU ==============================

def hosted_svg() -> str:
    s = []
    s.append(lane(14, 24, 600, 330, "Your network"))
    s.append(lane(644, 24, 402, 330, "Internet · approved vendor"))
    s.append(box(30, 64, 250, 84, "Copilot orchestrator", "question + evidence", "api", sub2="redacted, bounded"))
    s.append(box(330, 64, 260, 84, "Model gateway", "AI_PROVIDER=hosted", "ai", sub2="AI_HOSTED_VENDOR openai | anthropic"))
    s.append(box(330, 184, 260, 76, "Key from secret://", "Fernet-encrypted in .env", "neutral", sub2="never stored in app_config"))
    s.append(box(30, 184, 250, 76, "Approval + disclosure", "AI_HOSTED_APPROVED=true", "ok", sub2="privacy sentence shown in chat"))
    s.append(box(30, 290, 560, 46, "Agents never send evidence to a hosted model; a local failure never falls back to it", "", "bad"))
    s.append(box(670, 64, 360, 96, "OpenAI chat API  or  Anthropic messages API", "HTTPS · the vendor's public endpoint", "ai",
                 sub2="or AI_HOSTED_API_BASE"))
    s.append(box(670, 196, 360, 76, "JSON answer", "assessment · confidence · limitations · next steps", "neutral"))
    s.append(arrow(280, 106, 330, 106))
    s.append(arrow(590, 106, 670, 106, "HTTPS + API key", dy=-8))
    s.append(arrow(850, 160, 850, 196))
    s.append(path("M 670 234 C 600 234 520 180 460 148", "", 0, 0))
    s.append(arrow(460, 184, 460, 148, ""))
    return svg(1060, 368, "".join(s))


def gpu_svg() -> str:
    s = []
    s.append(lane(14, 24, 1032, 380, "One Windows computer with an NVIDIA GPU (or a second computer on the LAN)"))
    s.append(box(34, 64, 280, 90, "Oracle Sentinel API", "model gateway: AI_PROVIDER=local", "api", sub2="LOCAL_LLM=ollama"))
    s.append(box(34, 196, 280, 90, "Knowledge indexer", "EMBEDDING_PROVIDER=ollama", "api", sub2="nomic-embed-text"))
    s.append('<rect x="390" y="64" width="300" height="222" rx="10" class="ai" stroke-width="1.5"/>')
    s.append(text(540, 94, "Ollama service · :11434", "t"))
    s.append(text(540, 114, "/api/chat (JSON schema)", "ts"))
    s.append(text(540, 132, "/api/embed (768 numbers)", "ts"))
    s.append(pill(420, 180, 240, "qwen2.5-coder:14b (chat)", "solid-ai"))
    s.append(pill(420, 214, 240, "nomic-embed-text (embeddings)", "solid-ai"))
    s.append(box(760, 64, 266, 222, "GPU", "model weights in VRAM", "ok", sub2="CUDA on NVIDIA, used by Ollama automatically"))
    s.append(arrow(314, 109, 390, 109, "HTTP localhost", dy=-8))
    s.append(arrow(314, 241, 390, 241, "embed passages", dy=-8))
    s.append(arrow(690, 175, 760, 175, "inference", both=True))
    s.append(box(34, 316, 992, 64, "Used for: supervisor routing · copilot answers · fleet answers · agent plans and conclusions · knowledge embeddings",
                 "evidence stays on the computer; measured 2–7 s per fleet answer with qwen2.5-coder:14b", "neutral"))
    return svg(1060, 418, "".join(s))


def page_apikey() -> str:
    copilot = copilot_common("Compose with the model", "hosted (API key) or local GPU")
    copilot += f"""
<h3>Scenario A — a hosted model with an API key</h3>
{figure(hosted_svg(), "Figure 9 — A hosted model (OpenAI or Anthropic) through an API key: approval, a secret reference and a privacy disclosure are required.", "Hosted model with API key")}
{table(["Setting", "Value"], [
    ["<code>AI_ENABLED</code>, <code>AI_PROVIDER</code>", "<code>true</code>, <code>hosted</code>"],
    ["<code>AI_HOSTED_VENDOR</code>", "<code>openai</code> (chat API) or <code>anthropic</code> (messages API)"],
    ["<code>AI_HOSTED_MODEL</code>, <code>AI_HOSTED_API_BASE</code>", "Model name; empty base uses the vendor's public endpoint"],
    ["<code>AI_HOSTED_API_KEY_SECRET_REF</code>", "<code>secret://…</code> — the key itself is encrypted in <code>.env</code>; never typed into the portal or stored in the database"],
    ["<code>AI_HOSTED_APPROVED</code> + <code>AI_HOSTED_PRIVACY_DISCLOSURE</code>", "Explicit approval and the sentence shown to users about what leaves the network"],
])}
<ul>
<li><strong>What is sent:</strong> the question, the readings' text (bounded and redacted) and cited passages. Passwords and keys never are.</li>
<li><strong>What is not:</strong> agent evidence goes to a local model only; a hosted model gives evidence-only findings. A local failure never calls the hosted model.</li>
<li><strong>Development only:</strong> with <code>APP_ENV=dev</code>, the local administrator can pick local, Claude or OpenAI for one answer to compare.</li>
</ul>
<h3>Scenario B — a local model on a GPU (Ollama)</h3>
<p>The model runs on the same computer (or one on the LAN) under Ollama. Nothing leaves the network, and a GPU makes
a 14-billion-parameter model fast enough to answer every question with the model in a few seconds.</p>
{figure(gpu_svg(), "Figure 10 — Local model on a GPU: Ollama serves the chat model and the embedding model from VRAM.", "Local LLM with GPU")}
{table(["Setting", "Value"], [
    ["<code>AI_PROVIDER</code>, <code>LOCAL_LLM</code>", "<code>local</code>, <code>ollama</code> (the default)"],
    ["<code>AI_LOCAL_URL</code>, <code>AI_LOCAL_MODEL</code>", "<code>http://localhost:11434</code>, for example <code>qwen2.5-coder:14b</code>"],
    ["<code>EMBEDDING_PROVIDER</code>, <code>EMBEDDING_OLLAMA_MODEL</code>", "<code>ollama</code>, <code>nomic-embed-text</code> (768 numbers)"],
    ["<code>AI_SUPERVISOR_ENABLED</code>", "<code>true</code>: one short model call routes each question"],
])}
<p><strong>Flow for a database question:</strong> the supervisor names the route and up to 3 readings → the readings run
on pooled read-only connections → passages are found with pgvector → the model writes the JSON answer → safety checks →
the portal shows the answer, who answered, the reading and the citations. Agents use the same local model for their
plan and conclusion, and the Verifier rejects a conclusion whose figures or names are not in the evidence.</p>
{table(["", "Hosted (API key)", "Local GPU (Ollama)", "Local CPU (LOCAL_LLM=code)"], [
    ["Leaves the network", "Question + evidence (approved)", "Nothing", "Nothing"],
    ["Speed per answer", "Seconds, depends on the vendor", "2–7 s (14B on a GPU)", "Instant in code; CPU model 3–10 s when it helps"],
    ["Needs", "Internet, key, approval", "GPU, Ollama, models pulled", "Nothing; optionally <code>models\\</code> files"],
    ["Agents", "Evidence-only", "Full", "Full with the CPU model, otherwise evidence-only"],
    ["See", "This page", "This page", "<code>Product_Architecture_with_LLM_in_code.html</code>"],
])}"""
    body = "".join([
        sec_architecture(1, "Hosted API · Ollama on a GPU"),
        sec_working(2),
        sec_workflow(3),
        sec_docker(4),
        sec_postgres(5, "<code>nomic-embed-text</code> running under Ollama (or a remote embedding service when explicitly approved)"),
        sec_remote(6),
        section("copilot", 7, "How the copilot works — API key and local GPU", copilot),
    ])
    toc = [("architecture", "Product architecture"), ("working", "How the product works"), ("workflow", "Product workflow"),
           ("docker", "The Docker part"), ("postgres", "PostgreSQL and pgvector"), ("remote", "Remote databases: snapshot and refresh"),
           ("copilot", "Copilot with an API key or a local GPU")]
    return page(
        "Product Architecture — API key and GPU", "Oracle Sentinel AI · product architecture",
        "Product architecture with an API-key model or a local GPU",
        "How Oracle Sentinel is built and how it works: the portal, the API, Oracle, PostgreSQL with pgvector, Docker, "
        "fast screens on remote databases, and the copilot when the language model is a hosted service reached with an "
        "API key, or a local model on a GPU.",
        ["Python 3.14 · FastAPI", "React · Vite", "PostgreSQL 16 + pgvector", "Oracle 19c · read-only", "OpenAI / Anthropic", "Ollama on GPU"],
        toc, body,
    )


# ============================== Page 2: LLM in code (CPU, models folder) ==============================

def code_flow_svg() -> str:
    s = []
    s.append(box(14, 60, 180, 80, "Evidence collected", "readings · records", "api", sub2="passages"))
    s.append(box(224, 60, 200, 80, "Code composer", "ai/composer.py · instant", "ok", sub2="never invents a figure"))
    s.append(box(454, 40, 200, 120, "May the model help?", "not for notes, SQL drafts,", "neutral", sub2="changes, policy"))
    s.append(box(684, 20, 170, 64, "No", "show the code answer", "ok"))
    s.append(box(684, 110, 170, 74, "CPU model ready?", "llama-server :8091", "ai"))
    s.append(box(884, 110, 162, 74, "Wait ≤ 25 s", "the answer budget", "ai"))
    s.append(box(884, 220, 162, 84, "Check the answer", "figures, ORA codes,", "bad", sub2="severe findings"))
    s.append(box(684, 230, 170, 64, "Passed", "show the CPU answer", "ok"))
    s.append(box(454, 230, 200, 64, "Failed / late / not ready", "show the code answer + why", "ok"))
    s.append(arrow(194, 100, 224, 100))
    s.append(arrow(424, 100, 454, 100))
    s.append(arrow(654, 70, 684, 52, "no"))
    s.append(arrow(654, 130, 684, 147, "yes"))
    s.append(arrow(854, 147, 884, 147, "yes"))
    s.append(arrow(965, 184, 965, 220))
    s.append(arrow(884, 262, 854, 262, "ok"))
    s.append(path("M 769 184 C 760 205 700 215 654 248", "no", 700, 214))
    s.append(path("M 884 290 C 800 330 700 330 654 280", "rejected or timed out", 770, 334))
    s.append(text(530, 368, "The operator never waits more than the budget and never sees \"the model is not answering\".", "tm"))
    return svg(1060, 380, "".join(s))


def cpu_runtime_svg() -> str:
    s = []
    s.append(lane(14, 24, 1032, 412, "Target computer · CPU only · 16 GB RAM · no internet"))
    s.append(box(34, 64, 300, 100, "Oracle Sentinel API", "LOCAL_LLM=code", "api", sub2="starts and stops the model program"))
    s.append(box(34, 196, 300, 90, "Admin → Local CPU model", "Import · Check files · Start · Test", "portal"))
    s.append(box(34, 318, 300, 92, "llm_local\\Test-LocalStack.ps1", "database · files · copilot check", "neutral", sub2="puts settings back"))
    s.append(box(390, 64, 300, 100, "llama-server.exe (chat)", "127.0.0.1:8091 · OpenAI-style API", "ai", sub2="Qwen2.5-Coder 3B Q4_K_M · ~3.3 GB RAM"))
    s.append(box(390, 196, 300, 90, "llama-server.exe (embeddings)", "127.0.0.1:8092", "ai", sub2="nomic-embed-text v1.5 · 768 numbers"))
    s.append(box(746, 64, 280, 222, "models\\ folder", "copied in, not in git", "db", sub2="every file has a SHA-256 in manifest.json"))
    s.append(box(390, 318, 636, 92, "CODE_LLM_RUNTIME=none", "the program is never started (for example, security does not allow llama.cpp)", "bad",
                 sub2="the copilot keeps answering in code; knowledge search uses word hashing or keywords"))
    s.append(arrow(334, 100, 390, 100, "chat", dy=-8))
    s.append(arrow(334, 140, 390, 230, "embed", dy=-6))
    s.append(arrow(690, 114, 746, 140, "loads", dy=-6))
    s.append(arrow(690, 241, 746, 220, "loads", dy=16))
    s.append(arrow(184, 196, 184, 164, "controls", dx=30))
    return svg(1060, 450, "".join(s))


def files_flow_svg() -> str:
    s = []
    s.append(lane(14, 24, 330, 240, "Computer with internet"))
    s.append(lane(374, 24, 672, 240, "Target computer (no internet)"))
    s.append(box(30, 64, 298, 86, "Prepare-CpuModel.ps1 -OutDir .\\models", "llama.cpp build ≥ 14 days old · Qwen 3B · nomic", "neutral",
                 sub2="checked against the publisher's SHA-256"))
    s.append(box(30, 172, 298, 70, "models\\manifest.json", "name · size · SHA-256 of every file", "db"))
    s.append(box(390, 64, 200, 86, "FTP / USB", "binary mode", "neutral", sub2="about 2.1 GB"))
    s.append(box(620, 64, 200, 86, "SHA-256 check", "every file", "ok", sub2="damaged file removed"))
    s.append(box(850, 64, 180, 86, "Start", "llama-server", "ai", sub2="127.0.0.1 only"))
    s.append(box(620, 172, 410, 70, "No good copy → CODE_LLM_RUNTIME=none", "answers in code only", "bad"))
    s.append(arrow(179, 150, 179, 172))
    s.append(arrow(328, 107, 390, 107, "copy"))
    s.append(arrow(590, 107, 620, 107))
    s.append(arrow(820, 107, 850, 107, "match"))
    s.append(arrow(720, 150, 720, 172, "mismatch / missing", dx=56))
    return svg(1060, 276, "".join(s))


def page_code() -> str:
    tree = r"""models\                                   (code_llm_dir; ignored by git)
├── manifest.json                         size + SHA-256 of every file below
├── qwen2.5-coder-3b-instruct-q4_k_m.gguf 2.0 GB  chat model (code_llm_model_file)
├── nomic-embed-text-v1.5.Q8_0.gguf       139 MB  embedding model (code_llm_embed_file)
└── llama.cpp\                             llama.cpp Windows CPU build (b12540)
    ├── llama-server.exe                   the program Sentinel starts
    ├── llama-server-impl.dll, llama.dll, ggml*.dll, libomp.dll …
    └── … (54 files in all, each listed in the manifest)"""
    copilot = copilot_common("Compose in code first", "the CPU model may replace it in time")
    copilot += f"""
<h3>Code answers first — the code "mimics" the model</h3>
<p>With <code>LOCAL_LLM=code</code>, every answer is first built in code by <code>ai/composer.py</code>, in the same
shape a model would write. The CPU model is optional: it may replace the code answer only when it is allowed for that
kind of question, answers within the budget, and passes a check against the evidence.</p>
{figure(code_flow_svg(), "Figure 9 — Code answer first; the CPU model only replaces it when allowed, in time and consistent with the evidence.", "Code composer and CPU model decision flow")}
{table(["Question kind", "Code answer", "May the CPU model replace it?"], [
    ["About this database (readings)", "The reading's headline, <em>what stands out</em> (most severe first), main figures, next steps naming the tab to open", "Yes, if it quotes figures from the reading and keeps the severe findings"],
    ["Oracle term or error (42 built-in notes)", "Short definition + the best sentences from the indexed manuals, cited", "No — a reviewed note stands (the 3B model misdefined ORA-01555)"],
    ["Oracle concept with no note", "Best manual sentences, cited", "Yes"],
    ["SQL request (21 vetted drafts)", "A read-only draft, shown and never run; no AWR/ASH views", "No — the vetted draft stands"],
    ["Change request (\"add 10 GB to USERS\")", "Sentinel does not change databases; raise a proposal", "No"],
    ["Company policy", "Policy passages only; otherwise \"cannot be established\"", "No"],
    ["Fleet questions", "Ranked summary from fleet rows", "Yes"],
])}
<div class="callout bad"><p><strong>Why the checks exist — measured with the real 3B model on 2026-12-03:</strong> it called a 96 %
full tablespace "not fully utilized", blamed CPU at 25 % for slowness, and wrote "No ORA errors" next to an ORA-00600
(and once when no reading was available). <code>check_model_answer</code> now rejects such answers and shows the
code answer with the reason, the same idea as the agents' Verifier.</p></div>
<h3>The CPU model and the <code>models</code> folder</h3>
{figure(cpu_runtime_svg(), "Figure 10 — The CPU model: two llama-server processes started by the API from the verified models folder, or none at all.", "CPU model runtime and models folder")}
<div class="tree">{tree}</div>
<div class="kpi">
<div><b>13–16 tok/s</b><span>Qwen2.5-Coder 3B on the development CPU (Intel Core Ultra 9)</span></div>
<div><b>3.3 GB</b><span>RAM of llama-server with a 4,096-token context</span></div>
<div><b>3–10 s</b><span>per answer when the CPU model answers; code answers ≈ 0 s</span></div>
<div><b>25 s</b><span>longest wait before the code answer is shown ("ask again, slow": 180 s)</span></div>
</div>
<p>Expect a 16 GB laptop CPU to be about 2–3 times slower than the development machine; the 1.5B model is faster and
the 7B model better but slower (about 7 GB RAM).</p>
<h3>Getting the files there with no internet</h3>
{figure(files_flow_svg(), "Figure 11 — Files are downloaded and checked on a computer with internet, copied by FTP or USB, and checked again on the target.", "Model files transfer flow")}
{table(["Setting", "Default", "Meaning"], [
    ["<code>LOCAL_LLM</code>", "<code>ollama</code>", "<code>code</code> turns on code answers"],
    ["<code>CODE_LLM_RUNTIME</code>", "<code>llama_cpp</code>", "<code>none</code>: never start a model program"],
    ["<code>CODE_LLM_DIR</code>", "<code>models</code>", "Folder of the files (relative to the project)"],
    ["<code>CODE_LLM_MODEL_FILE</code> / <code>CODE_LLM_EMBED_FILE</code>", "3B Q4_K_M / nomic Q8_0", "Empty embedding file: word hashing"],
    ["<code>CODE_LLM_PORT</code>", "8091", "Chat; embeddings on the next port"],
    ["<code>CODE_LLM_ANSWER_SECONDS</code> / <code>CODE_LLM_AGENT_SECONDS</code>", "25 / 180", "Wait for a copilot answer / an agent or \"ask again\""],
    ["<code>CODE_LLM_THREADS</code>, <code>CODE_LLM_CONTEXT</code>", "0 (cores − 1), 4096", "CPU threads and context size"],
    ["<code>CODE_LLM_SUPERVISOR</code>", "false", "Fixed patterns route; true lets the CPU model route (slower)"],
])}
<p>Settings live in Admin → Configuration → <em>Local CPU model</em>; values saved there win over <code>.env</code>.
The step-by-step guide is <code>HowToRun_with_CodeLLM.html</code> in this folder.</p>"""
    body = "".join([
        sec_architecture(1, "LOCAL_LLM=code · llama.cpp on the CPU", extra="<p>On a target with no internet and no Ollama, the "
                         "<em>Language models</em> box is the application's own code plus an optional llama.cpp program on the same computer.</p>"),
        sec_working(2),
        sec_workflow(3),
        sec_docker(4),
        sec_postgres(5, "the <code>nomic-embed-text</code> model run by llama.cpp on the CPU (from the <code>models</code> folder), or, without it, word hashing"),
        sec_remote(6),
        section("copilot", 7, "How the copilot works — local model on the CPU and in code", copilot),
    ])
    toc = [("architecture", "Product architecture"), ("working", "How the product works"), ("workflow", "Product workflow"),
           ("docker", "The Docker part"), ("postgres", "PostgreSQL and pgvector"), ("remote", "Remote databases: snapshot and refresh"),
           ("copilot", "Copilot in code and on the CPU")]
    return page(
        "Product Architecture — LLM in code", "Oracle Sentinel AI · product architecture",
        "Product architecture with the copilot in code and a CPU model",
        "How Oracle Sentinel is built and how it works on a target with no internet, no Ollama and possibly no Docker: "
        "local PostgreSQL, answers composed in code, and an optional llama.cpp model on the CPU loaded from the "
        "<code>models</code> folder.",
        ["Python 3.14 · FastAPI", "React · Vite", "PostgreSQL local or Docker", "Oracle 19c · read-only", "LOCAL_LLM=code", "llama.cpp · Qwen2.5-Coder 3B"],
        toc, body,
    )


# ============================== Page 3: how to run with the code LLM ==============================

def run_flow_svg() -> str:
    s = []
    steps = [("Prepare files", "internet PC", "neutral"), ("Copy project", "FTP binary", "neutral"), ("Python + Node", "venv, node_modules", "api"),
             ("PostgreSQL", "Setup-LocalPostgres", "db"), ("Test-LocalStack", "-NoDownload", "ok"), ("Start API", "uvicorn :8000", "api"),
             ("Start portal", "npm run dev :5173", "portal"), ("Use copilot", "Code answer / CPU", "ai")]
    x = 14
    for index, (title, sub, cls) in enumerate(steps):
        s.append(box(x, 44, 112, 76, title, sub, cls))
        s.append(pill(x + 36, 14, 40, str(index + 1), "solid-api"))
        if index < len(steps) - 1:
            s.append(arrow(x + 112, 82, x + 130, 82))
        x += 130
    return svg(1060, 140, "".join(s))


def page_howto() -> str:
    sample = r"""1. Application database
[PASS] PostgreSQL 16.x at localhost:5432/sentinel as sentinel_app (local, settings from APP_DB_* settings)
[PASS] Schema 0013, 32 tables; pgvector: in_use; knowledge search: vectors

2. Model files
Model folder D:\Sentinel\models: 54 file(s). All files verified.
[PASS] CPU model files ready (models folder)

3. Settings for this test (stored in app_config, put back at the end)
local_llm = code (was ollama)
code_llm_runtime = llama_cpp (was llama_cpp)

4. Copilot test
[PASS] CPU model ready: short prompt in 0.8 s, 14.5 tokens per second, 3335 MB RAM
Question                                      answer      seconds  words
What is the fast recovery area?               code            0.1     92
Explain ORA-01555                             code            0.0     68
Write SQL to find blocking sessions           code            0.0     98
Please add 10 GB to the USERS tablespace      code            0.0     81
Which databases have open incidents?          CPU model       4.8     84
[PASS] 5 questions answered without Ollama: 1 by the CPU model, 4 in code

5. Putting the settings back"""
    steps = f"""
<ol class="steps">
<li><h3>On a computer with internet: download the model files into <code>models</code></h3>
<p>From the project root. Check first, then download about 2.1 GB (llama.cpp, Qwen2.5-Coder 3B, nomic-embed). Each file
is checked against the publisher's SHA-256 and listed in <code>models\\manifest.json</code>.</p>
{code(r".\llm_local\Prepare-CpuModel.ps1 -OutDir .\models -ListOnly")}
{code(r".\llm_local\Prepare-CpuModel.ps1 -OutDir .\models")}
<p class="callout"><code>models\\</code> is ignored by git — copy it with the project, not through the repository.</p></li>

<li><h3>Prepare what the target cannot download</h3>
<p>The target has no internet, so bring the Python packages and the portal's packages with you. On the internet
computer, from the project root:</p>
{code(r".\.venv\Scripts\python.exe -m pip download -d .\wheels .\backend[dev] setuptools wheel")}
{code(r"cd frontend; npm ci; cd ..")}
<p>This fills <code>wheels\\</code> (every package, plus the build tools needed for an offline install) and
<code>frontend\\node_modules\\</code>. Python 3.14 must be installed on the target too (copy the installer).
<strong>Simpler alternative:</strong> if the project will sit at the same path on the target and the same Python 3.14
is installed there, copy <code>.venv\\</code> as it is and skip the install in step 4.</p></li>

<li><h3>Copy the project to the target</h3>
<p>Copy the whole folder, including <code>models\\</code>, <code>wheels\\</code> and <code>frontend\\node_modules\\</code>,
for example to <code>D:\\Sentinel</code>. <strong>Use FTP in binary mode.</strong> A file damaged on the way will fail its
SHA-256 check in step 6 and will not be used.</p></li>

<li><h3>Create the Python environment on the target (offline)</h3>
{code(r"py -3.14 -m venv .venv")}
{code(r".\.venv\Scripts\python.exe -m pip install --no-index --find-links .\wheels -e .\backend[dev]")}
<p>Then create <code>.env</code> from <code>.env.example</code> and set <code>SECRET_KEY</code> to an encryption key:</p>
{code(r".\.venv\Scripts\python.exe scripts\encrypt-secret.py key")}</li>

<li><h3>Set up the local PostgreSQL</h3>
<p>Install PostgreSQL 16 for Windows first (pgvector optional). Check, then create the role, database and every table,
and write the <code>APP_DB_*</code> settings to <code>.env</code>:</p>
{code(r".\postgres_local\Setup-LocalPostgres.ps1 -CheckOnly")}
{code(r".\postgres_local\Setup-LocalPostgres.ps1 -GeneratePassword")}
<p>Without pgvector, knowledge search works by keywords; everything else is the same.</p></li>

<li><h3>Test the local model with the local database</h3>
{code(r".\llm_local\Test-LocalStack.ps1 -NoDownload")}
<p>It checks the database, verifies every file in <code>models\\</code> against <code>manifest.json</code>, starts the CPU
model, asks five copilot questions, shows who answered, stops the model and puts the settings back. It does not use
ports 8000 or 5173. A successful run looks like this:</p>
<pre><code>{sample}</code></pre>
{table(["Option", "Use"], [
    ["<code>-ImportFrom D:\\ftp\\sentinel-cpu-model</code>", "Copy the files from an FTP or USB folder into <code>models\\</code> and check them"],
    ["<code>-TnsAlias MY19C</code>", "Also ask three questions about a registered Oracle database (fixed read-only readings)"],
    ["<code>-DefenderScan</code>", "Scan the model folder with Microsoft Defender before use"],
    ["<code>-CodeOnly</code>", "Skip the model files: code answers only"],
    ["<code>-KeepSettings</code>", "Keep <code>local_llm=code</code> and the runtime so the API uses them"],
    ["<code>-SetupPostgres</code>", "Run the PostgreSQL setup when the database does not answer"],
])}
<p>If no good copy of the files exists, it falls back to <code>CODE_LLM_RUNTIME=none</code> and still passes: the copilot
answers in code.</p></li>

<li><h3>Switch the portal to code answers</h3>
<p>Either run step 6 with <code>-KeepSettings</code>, or after starting the API use Admin → Configuration → <em>Local CPU
model</em>: <code>local_llm=code</code>, <code>code_llm_runtime=llama_cpp</code> (or <code>none</code>); Language model:
<code>ai_enabled=true</code>, <code>ai_provider=local</code>. Settings saved in Admin win over <code>.env</code>.</p></li>

<li><h3>Start the API and the portal</h3>
{code(r".\.venv\Scripts\python.exe -m uvicorn sentinel.main:app --host 127.0.0.1 --port 8000")}
{code(r"cd frontend; npm run dev")}
<p>Open <code>http://localhost:5173</code> and sign in. In Admin → <em>Local CPU model</em> the status shows the files
and <em>Ready</em> once the model has loaded (it starts with the API); <strong>Test</strong> shows tokens per second.</p></li>

<li><h3>Use the copilot</h3>
<p>Open a database → Copilot. Answers are labelled <strong>Code answer</strong> or come from the <strong>Local CPU
model</strong>. When the CPU model was too slow, <em>Ask the CPU model again (slow)</em> waits up to 3 minutes.</p></li>
</ol>"""
    trouble = table(["What you see", "What to do"], [
        ["<code>No manifest.json in …models</code>", "Copy <code>models\\</code> again, or use <code>-ImportFrom</code>"],
        ["<code>Not usable (missing or damaged): …</code>", "The file differs from the manifest — copy it again in binary mode"],
        ["<code>The CPU model did not start</code>", "Security may block <code>llama-server.exe</code>: use <code>CODE_LLM_RUNTIME=none</code> (code answers still work)"],
        ["<code>was not ready after 180 s</code>", "A slow disk or CPU: run again with <code>-LoadSeconds 600</code>, or use the 1.5B model"],
        ["<code>The application database did not answer</code>", "Run <code>Setup-LocalPostgres.ps1 -CheckOnly</code>; check <code>APP_DB_*</code> in <code>.env</code>"],
        ["Answers always say the CPU model was late", "Raise <code>code_llm_answer_seconds</code>, use a smaller model, or keep code answers"],
    ])
    body = (
        section("overview", 1, "The run at a glance", figure(run_flow_svg(), "From downloading the model files to using the copilot on a target with no internet.", "Run steps overview")
                + "<p>You need: Windows 10/11, 16 GB RAM, PostgreSQL 16 for Windows, Python 3.14, Node.js (for the portal), "
                  "the Oracle TNS names and the read-only <code>GSYSTEM</code> account. No Docker, Ollama or internet on the target.</p>")
        + section("steps", 2, "Step by step", steps)
        + section("trouble", 3, "Troubleshooting", trouble)
        + section("more", 4, "More detail", "<p><code>Product_Architecture_with_LLM_in_code.html</code> (this folder) explains how it "
                  "works; <code>llm_local\\README.md</code> and <code>postgres_local\\README.md</code> list every switch.</p>")
    )
    return page(
        "HowToRun with CodeLLM", "Oracle Sentinel AI · how to run",
        "Run Oracle Sentinel with the copilot in code and a CPU model",
        "Step by step for a Windows computer with no internet, no Ollama and no Docker: local PostgreSQL, the "
        "<code>models</code> folder, and the one-command test <code>.\\llm_local\\Test-LocalStack.ps1 -NoDownload</code>.",
        ["Windows · PowerShell", "local PostgreSQL", "LOCAL_LLM=code", "models folder", "no internet"],
        [("overview", "The run at a glance"), ("steps", "Step by step"), ("trouble", "Troubleshooting"), ("more", "More detail")],
        body,
    )


for name, builder in (
    ("Product_Architecture_with_APIKey.html", page_apikey),
    ("Product_Architecture_with_LLM_in_code.html", page_code),
    ("HowToRun_with_CodeLLM.html", page_howto),
):
    (OUT / name).write_text(builder(), encoding="utf-8")
    print(name, (OUT / name).stat().st_size)
