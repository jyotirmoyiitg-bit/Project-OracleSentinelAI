"""Sections shared by both architecture pages."""

from __future__ import annotations

from kit import arrow, box, code, figure, lane, path, pill, section, svg, table, text


# ---- 1. Architecture ------------------------------------------------------------------------------------------

def architecture_svg(models_note: str) -> str:
    s = []
    s.append(lane(14, 30, 232, 540, "People and files"))
    s.append(lane(266, 30, 448, 540, "Oracle Sentinel API · one Python process · :8000"))
    s.append(lane(734, 30, 312, 540, "Data and services"))
    s.append(box(30, 64, 200, 70, "Operators, DBAs, admins", "Web browser", "portal"))
    s.append(box(30, 180, 200, 92, "Portal (React + Vite)", "localhost:5173", "portal", sub2="tabs · copilot · Admin"))
    s.append(box(30, 330, 200, 84, "knowledge-intake folder", "ora-19c-manual · Policy", "neutral"))
    s.append(box(30, 456, 200, 70, "Email (optional SMTP)", "incident alerts", "neutral"))
    s.append(box(282, 64, 416, 48, "REST API · sign-in · roles · licence · audit", "", "api"))
    s.append(box(282, 128, 202, 62, "Scheduler / collector", "probes every 60–1800 s", "api"))
    s.append(box(496, 128, 202, 62, "Graph sampler", "counters every 300 s", "api"))
    s.append(box(282, 204, 202, 62, "Rules → incidents", "alert log, thresholds", "api"))
    s.append(box(496, 204, 202, 62, "Agents", "Collector · Investigator · Verifier", "api"))
    s.append(box(282, 280, 416, 62, "Copilot orchestrator", "fixed router · supervisor · code composer · safety", "api"))
    s.append(box(282, 356, 416, 62, "Oracle adapter", "fixed read-only SQL catalog · connection pool · thin driver", "ora"))
    s.append(box(282, 432, 202, 62, "Knowledge indexer", "parse · chunk · embed", "api"))
    s.append(box(496, 432, 202, 62, "Model gateway", "never runs SQL", "ai"))
    s.append(box(282, 508, 416, 44, "Tab views: GraphDB · WaitDB · SessionDB · MemoryDB …", "", "neutral"))
    s.append(box(750, 64, 280, 120, "PostgreSQL + pgvector", "Docker container or local install · :5432", "db",
                 sub2="targets · metrics · incidents · chat · documents"))
    s.append(box(750, 300, 280, 110, "Oracle databases", "GSYSTEM · read-only · by TNS alias", "ora", sub2="19c CDB / PDB / non-CDB"))
    s.append(box(750, 440, 280, 112, "Language models", models_note, "ai", sub2="(see the copilot sections)"))
    s.append(arrow(130, 134, 130, 180, "opens"))
    s.append(arrow(230, 226, 282, 88, "HTTPS JSON + session cookie", dx=-6, dy=40, both=True))
    s.append(arrow(230, 372, 282, 463, "files", dx=-18, dy=0))
    s.append(arrow(282, 235, 230, 491, "alerts", dx=10, dy=40))
    s.append(arrow(698, 88, 750, 110, "SQLAlchemy", dy=-10, both=True))
    s.append(arrow(698, 387, 750, 355, "TNS, SQL*Net", dy=-8))
    s.append(arrow(698, 463, 750, 496, "HTTP 127.0.0.1 / HTTPS", dy=-8))
    s.append(path("M 590 190 L 590 204", ""))
    s.append(text(530, 594, "Dashed boxes are run-time boundaries. Every arrow into Oracle is a fixed SELECT from code; nothing writes to Oracle.", "tm"))
    return svg(1060, 604, "".join(s))


def sec_architecture(n: int, models_note: str, extra: str = "") -> str:
    inner = f"""
<p>Oracle Sentinel AI watches a fleet of Oracle databases from <strong>one central place</strong>, with no agent on the
database servers. A browser portal talks to one Python API process. The API reads each Oracle database through one
read-only account (<code>GSYSTEM</code>), keeps its own data in PostgreSQL, and explains what it sees with a copilot.</p>
{figure(architecture_svg(models_note), "Figure 1 — Product architecture. Blue: portal. Teal: API components. Purple: PostgreSQL. Orange: Oracle. Amber: language models.", "Product architecture diagram")}
{table(["Part", "What it does", "Where in the code"], [
    ["Portal", "Fleet overview, a workspace per database with tabs (Overview, GraphDB, WaitDB, SessionDB, ACBS EOD, MemoryDB, StorageDB, ParameterDB, AlertDB, Events, Copilot), Incidents, Knowledge, Admin, License.", "<code>frontend/src</code>"],
    ["REST API", "Every screen's data; sign-in (local, Active Directory, optional OIDC); roles; licence check; an audit row for every change.", "<code>backend/src/sentinel/api/v1</code>, <code>auth/</code>"],
    ["Scheduler / collector", "Runs fixed probes on every enabled database on a schedule and stores the results. Uses database leases so one process collects each database.", "<code>collectors/</code>"],
    ["Rules → incidents", "Thresholds and alert-log rules raise incidents (fingerprinted, so a repeat updates the same incident) and send portal and email alerts.", "<code>rules/</code>, <code>incidents/</code>"],
    ["Graph sampler", "Stores counters every 300 s so GraphDB and WaitDB open with charts already filled.", "<code>graph/sampler.py</code>, <code>graph/history.py</code>"],
    ["Oracle adapter", "The only place SQL exists: a fixed catalog of read-only statements, a small connection pool for interactive reads, python-oracledb thin mode (no Oracle client to install).", "<code>adapters/oracle</code>"],
    ["Copilot + agents", "Answer questions and investigate incidents from fixed readings, stored records and documents. They never run SQL from a person or a model.", "<code>ai/</code>, <code>agents/</code>"],
    ["PostgreSQL + pgvector", "The application's own database: registry, metrics, incidents, chat, documents with vectors, settings, audit.", "Docker or local (section 5)"],
])}
<div class="callout"><p><strong>Rules that hold everywhere:</strong> Oracle is read-only; no SQL from a person or a model;
monitoring never depends on a language model; no AWR, ASH or ADDM (licensed packs); privileged execution stays off —
a change is stored as a proposal for approval and never run.</p></div>
{extra}"""
    return section("architecture", n, "Product architecture", inner)


# ---- 2. How the product works --------------------------------------------------------------------------------

def working_svg() -> str:
    s = []
    s.append(box(14, 40, 150, 76, "Oracle database", "V$ / DBA_ views", "ora"))
    s.append(box(196, 40, 150, 76, "Probes", "connectivity 60 s", "api", sub2="storage 300 s …"))
    s.append(box(378, 40, 150, 76, "Normalise", "metric, labels, quality", "api"))
    s.append(box(560, 28, 190, 46, "observations", "history (retention)", "db"))
    s.append(box(560, 86, 190, 46, "current_observations", "latest value only", "db"))
    s.append(box(782, 40, 120, 76, "Health", "healthy … critical", "ok"))
    s.append(box(934, 40, 112, 76, "Portal", "fleet, tabs", "portal"))
    s.append(arrow(164, 78, 196, 78, "read"))
    s.append(arrow(346, 78, 378, 78))
    s.append(arrow(528, 70, 560, 52))
    s.append(arrow(528, 86, 560, 108))
    s.append(arrow(750, 108, 782, 86))
    s.append(arrow(902, 78, 934, 78))
    s.append(box(14, 176, 150, 76, "Alert log", "V$DIAG_ALERT_EXT", "ora"))
    s.append(box(196, 176, 150, 76, "Alert flow", "new lines since checkpoint", "api"))
    s.append(box(378, 176, 150, 76, "Rules", "rules/default.yaml", "api"))
    s.append(box(560, 176, 190, 76, "Incidents", "new → acknowledged → resolved", "bad"))
    s.append(box(782, 176, 120, 76, "Alerts", "portal bell · email", "neutral"))
    s.append(box(934, 176, 112, 76, "Copilot", "explains", "ai"))
    s.append(arrow(164, 214, 196, 214, "read"))
    s.append(arrow(346, 214, 378, 214))
    s.append(arrow(528, 214, 560, 214, "match"))
    s.append(path("M 655 132 L 655 176", "thresholds", 690, 158))
    s.append(arrow(750, 214, 782, 214))
    s.append(arrow(902, 214, 934, 214))
    s.append(box(196, 300, 332, 56, "Compliance + forecasting", "policies/compliance.yaml · growth by regression (no AWR)", "neutral"))
    s.append(box(560, 300, 190, 56, "policy_results, forecasts", "", "db"))
    s.append(arrow(528, 328, 560, 328))
    s.append(path("M 655 132 C 600 250 380 250 362 300", "", 0, 0, "dash"))
    s.append(text(530, 392, "Collection, rules, incidents and alerts work with every AI feature switched off.", "tm"))
    return svg(1060, 404, "".join(s))


def sec_working(n: int) -> str:
    inner = f"""
<p>Monitoring is a plain loop with no language model in it. Each database is read with fixed SQL on a schedule; the
results become metrics; rules turn metrics and alert-log lines into incidents; the portal and the copilot show them.</p>
{figure(working_svg(), "Figure 2 — How monitoring works: probes, stored metrics, health, rules and incidents.", "Monitoring data flow")}
{table(["Probe group", "Every", "Examples of what is read"], [
    ["connectivity", "60 s", "Can GSYSTEM log on; instance status; open mode"],
    ["resources", "180 s", "Sessions, processes, CPU and wait statistics"],
    ["fra_archive", "180 s", "Fast recovery area use, archive destinations"],
    ["storage", "300 s", "Tablespaces (allocated and against the autoextend maximum), temp, data files"],
    ["instance", "300 s", "Instance and database facts, uptime"],
    ["configuration", "1800 s", "Parameters, versions"],
])}
<p>A value older than its "stale after" time is shown as stale, not as healthy. A database that cannot be reached is
reported as down and is disabled after 7 days, so the fleet view stays honest.</p>"""
    return section("working", n, "How the product works", inner)


# ---- 3. Workflow ---------------------------------------------------------------------------------------------

def workflow_svg() -> str:
    steps = [
        ("Register", "TNS alias", "test GSYSTEM", "portal"),
        ("Collect", "on a schedule", "fixed probes", "api"),
        ("Fleet view", "health of all", "databases", "portal"),
        ("Workspace", "GraphDB, WaitDB,", "SessionDB …", "portal"),
        ("Incident", "rule fires,", "alert sent", "bad"),
        ("Copilot", "evidence +", "citations", "ai"),
        ("Proposal", "stored for", "approval only", "ok"),
    ]
    s = []
    x = 14
    for index, (title, a, b, cls) in enumerate(steps):
        s.append(box(x, 50, 128, 96, title, a, cls, sub2=b))
        s.append(pill(x + 39, 18, 50, f"{index + 1}", "solid-portal" if cls == "portal" else "solid-api"))
        if index < len(steps) - 1:
            s.append(arrow(x + 128, 98, x + 148, 98))
        x += 148
    s.append(text(530, 182, "Admin can change settings, operators, the licence and the look at any point; every change is audited.", "tm"))
    return svg(1060, 196, "".join(s))


def sec_workflow(n: int) -> str:
    inner = f"""
{figure(workflow_svg(), "Figure 3 — Product workflow, from registering a database to a change proposal.", "Product workflow")}
<ol>
<li><strong>Register</strong> a database by its TNS alias (from <code>tns/tnsnames.ora</code>). Sentinel tests the logon as GSYSTEM and stores the target.</li>
<li><strong>Collect</strong>: the scheduler reads it with fixed probes and stores metrics; the graph sampler stores counters.</li>
<li><strong>Fleet view</strong>: every database with its health, incidents and environment.</li>
<li><strong>Workspace</strong>: one database, with tabs. GraphDB is a live "performance home"; WaitDB shows waits and blocking; SessionDB lists sessions and, for an administrator, the cached plan; ACBS EOD shows banking end-of-day runs.</li>
<li><strong>Incident</strong>: a rule fires; the incident appears in the portal (and by email when configured).</li>
<li><strong>Copilot</strong>: ask in plain language; the answer cites the readings and documents it used.</li>
<li><strong>Proposal</strong>: a change (for example "add space to USERS") becomes a stored proposal for a DBA to approve. Release 1 never executes it.</li>
</ol>"""
    return section("workflow", n, "Product workflow", inner)


# ---- 4. Docker -----------------------------------------------------------------------------------------------

def docker_svg() -> str:
    s = []
    s.append(lane(14, 26, 1032, 420, "Windows computer running Oracle Sentinel"))
    s.append(box(34, 64, 240, 64, "Launcher / you", "docker compose up -d --wait postgres", "neutral"))
    s.append(box(34, 168, 240, 76, "Oracle Sentinel API", "uvicorn · :8000 · on Windows", "api"))
    s.append(box(34, 282, 240, 64, "Portal", "Vite dev server · :5173", "portal"))
    s.append(lane(320, 60, 700, 370, "Docker Desktop (WSL 2 Linux VM)"))
    s.append(box(350, 98, 300, 150, "Container: sentinel-postgres", "image pgvector/pgvector:pg16", "db",
                 sub2="PostgreSQL 16 + vector extension"))
    s.append(box(370, 196, 260, 40, "healthcheck: pg_isready", "", "ok"))
    s.append(box(690, 98, 300, 110, "Container: sentinel-redis", "image redis:7-alpine · :6379", "neutral",
                 sub2="optional, not needed by the API today"))
    s.append(box(690, 240, 300, 74, "ollama (commented out)", "an optional GPU model container", "neutral", sub2="not used by default"))
    s.append('<path d="M 400 300 a 60 12 0 1 0 200 0 a 60 12 0 1 0 -200 0 v 70 a 60 12 0 1 0 200 0 v -70" class="db" stroke-width="1.5"/>')
    s.append(text(500, 335, "volume postgres_data", "t"))
    s.append(text(500, 352, "survives restarts and upgrades", "ts"))
    s.append(arrow(274, 96, 350, 130, "starts", dy=-4))
    s.append(arrow(274, 206, 350, 170, "localhost:5432 → container 5432", dy=30, both=True))
    s.append(arrow(154, 282, 154, 244, "/api proxy", dx=36, dy=4))
    s.append(path("M 500 248 L 500 288", "data files", 540, 272))
    s.append(text(530, 438, "Only port 5432 (and 6379) are published to the host. The API and portal run on Windows, not in containers.", "tm"))
    return svg(1060, 452, "".join(s))


def sec_docker(n: int) -> str:
    compose = """
services:
  postgres:
    image: pgvector/pgvector:pg16
    container_name: sentinel-postgres
    environment: { POSTGRES_USER: postgres, POSTGRES_DB: sentinel }
    ports: ["5432:5432"]
    volumes: [postgres_data:/var/lib/postgresql/data]
    healthcheck: { test: ["CMD-SHELL", "pg_isready -U postgres"] }
  redis:
    image: redis:7-alpine
    container_name: sentinel-redis
    ports: ["6379:6379"]
volumes:
  postgres_data:"""
    inner = f"""
<p>Docker runs <strong>only the application database</strong> (and an optional Redis). The API and the portal run
directly on Windows. The file is <code>docker-compose.yml</code> at the project root.</p>
{figure(docker_svg(), "Figure 4 — The Docker part: one PostgreSQL container with pgvector, its data volume, and the published port the API uses.", "Docker architecture diagram")}
{code(compose)}
<h3>Why Docker was used, and how it helped</h3>
{table(["Need", "How Docker answered it"], [
    ["pgvector", "Knowledge search by meaning needs the <code>vector</code> extension. A plain Windows PostgreSQL install does not include it; the <code>pgvector/pgvector:pg16</code> image does, already built."],
    ["One command, same result everywhere", "<code>docker compose up -d --wait postgres</code> gives the same PostgreSQL 16 on every developer machine. The live launchers (<code>test_real_phase*</code>) start it, wait for <code>pg_isready</code>, then migrate."],
    ["No install on Windows", "No PostgreSQL service, users or paths to set up on the host; removing it leaves nothing behind."],
    ["Data kept safely", "The named volume <code>postgres_data</code> keeps the data across container restarts and image upgrades."],
    ["Isolation", "The preview and test databases (<code>sentinel_graph_preview</code>, scratch test databases) live in the same server without touching anything else on the computer."],
])}
<h3>When Docker is not available</h3>
<p>Since Phase 34 the same application runs against an installed PostgreSQL: <code>APP_DB_LOC_POSTGRES=local</code>
and <code>postgres_local\\Setup-LocalPostgres.ps1</code>. If that server has no pgvector, knowledge search uses
keywords only (section 5). Nothing else changes.</p>"""
    return section("docker", n, "The Docker part of the application", inner)


# ---- 5. PostgreSQL + pgvector --------------------------------------------------------------------------------

def postgres_svg() -> str:
    s = []
    s.append(box(14, 40, 300, 120, "APP_DB_LOC_POSTGRES=docker", "DATABASE_URL in .env", "db", sub2="container sentinel-postgres, pgvector included"))
    s.append(box(14, 200, 300, 140, "APP_DB_LOC_POSTGRES=local", "APP_DB_HOST · PORT · NAME · USER", "db",
                 sub2="APP_DB_PASSWORD encrypted with SECRET_KEY"))
    s.append(text(164, 318, "Setup-LocalPostgres.ps1 creates role, database, tables", "tm"))
    s.append(box(380, 120, 260, 110, "Same schema everywhere", "Alembic migrations 0001–0013", "api", sub2="32 tables, created by the app"))
    s.append(box(706, 40, 340, 140, "pgvector available and allowed", "document_chunks.embedding vector(768)", "ok",
                 sub2="HNSW cosine index → search by meaning"))
    s.append(box(706, 200, 340, 140, "No pgvector (or APP_DB_VECTORS=off)", "embedding kept empty (JSON column)", "neutral",
                 sub2="search by full text + ORA codes only"))
    s.append(arrow(314, 100, 380, 160))
    s.append(arrow(314, 270, 380, 192))
    s.append(arrow(640, 160, 706, 110, "vector exists"))
    s.append(arrow(640, 192, 706, 270, "no vector", dy=14))
    s.append(text(530, 376, "Admin → Application database shows which path is in use, the server version, pgvector and the search mode.", "tm"))
    return svg(1060, 390, "".join(s))


def pgvector_svg() -> str:
    s = []
    s.append(text(20, 26, "INDEXING (once per file, from the launcher or the scan)", "tm", "start"))
    row = [("Files", "manuals · policy", "neutral"), ("Parse", "PDF · DOCX · MD", "api"), ("Chunk", "passages + headings", "api"),
           ("Embed", "768 numbers", "ai"), ("Store", "document_chunks", "db")]
    x = 14
    for index, (title, sub, cls) in enumerate(row):
        s.append(box(x, 40, 170, 64, title, sub, cls))
        if index < len(row) - 1:
            s.append(arrow(x + 170, 72, x + 210, 72))
        x += 210
    s.append(text(20, 144, "SEARCHING (every copilot or Knowledge search)", "tm", "start"))
    s.append(box(14, 160, 170, 70, "Question", "\"FRA full, ORA-19809\"", "portal"))
    s.append(box(224, 160, 170, 70, "Embed question", "same model", "ai"))
    s.append(box(434, 150, 210, 40, "Vector: embedding <=> query", "", "ok"))
    s.append(box(434, 200, 210, 40, "Full text: ts_rank(tsvector)", "", "neutral"))
    s.append(box(434, 250, 210, 40, "ORA code phrase match", "", "neutral"))
    s.append(box(684, 180, 170, 80, "Fuse + rerank", "reciprocal rank fusion", "api", sub2="role ACL filter"))
    s.append(box(894, 180, 152, 80, "Cited passages", "document · page · heading", "ok"))
    s.append(arrow(184, 195, 224, 195))
    s.append(arrow(394, 195, 434, 170))
    s.append(path("M 184 215 C 300 270 330 225 434 220", ""))
    s.append(path("M 184 225 C 300 300 330 275 434 270", ""))
    s.append(arrow(644, 170, 684, 205))
    s.append(arrow(644, 220, 684, 220))
    s.append(arrow(644, 270, 684, 240))
    s.append(arrow(854, 220, 894, 220))
    s.append(text(530, 322, "Without pgvector the vector branch is skipped; the other two still find and cite passages.", "tm"))
    return svg(1060, 336, "".join(s))


def sec_postgres(n: int, embed_note: str) -> str:
    inner = f"""
<p>PostgreSQL is Sentinel's own memory. It never holds Oracle passwords in clear and is never read by Oracle. The
same schema is created by the app's migrations whether the server runs in Docker or is installed locally.</p>
{figure(postgres_svg(), "Figure 5 — Docker or local PostgreSQL, one schema, and the two knowledge-search modes.", "PostgreSQL local or Docker")}
{table(["Group of tables", "Holds"], [
    ["database_targets, target_credentials", "The registered databases (TNS alias, environment, owner)"],
    ["observations, current_observations, poll_runs, collector_checkpoints", "Metric history, the latest value of each metric, collection runs, alert-log position"],
    ["rule_definitions, rule_states, incidents, incident_events, notifications", "Rules and the incidents they raised"],
    ["policy_results, compliance policy versions", "Compliance checks per database"],
    ["documents, document_chunks", "Manuals and policies, split into passages, with <code>tsvector</code> and (with pgvector) <code>vector(768)</code>"],
    ["chat_threads, chat_messages, tool_executions", "Copilot conversations and every allowed or denied tool call"],
    ["agent_runs, agent_steps, evidence_snapshots, agent_findings", "Agent investigations and the readings they stored"],
    ["app_config, audit_events, operator_accounts, operation_proposals", "Settings edited in Admin (they win over <code>.env</code>), the audit trail, local accounts, change proposals"],
    ["acbs_databases", "Which databases host ACBS (Phase 31)"],
])}
<h3>How pgvector works in the architecture</h3>
<p>Each passage of an Oracle manual or a policy document is turned into a list of 768 numbers (an <em>embedding</em>)
by {embed_note}. Passages about the same idea get similar numbers, so the nearest vectors to a question's vector are
the passages most likely to answer it — even when they use different words. PostgreSQL stores the vector in
<code>document_chunks.embedding</code> with an HNSW index, beside a full-text <code>tsvector</code>.</p>
{figure(pgvector_svg(), "Figure 6 — Hybrid knowledge search: vector, full text and ORA-code matches fused, filtered by role, cited.", "pgvector hybrid search pipeline")}
<div class="callout"><p>A company requirement is only ever stated from a <strong>Policy</strong> passage; Oracle manuals are
general guidance. The search filters every passage by the caller's role before anything reaches the copilot.</p></div>"""
    return section("postgres", n, "PostgreSQL (local or Docker) and pgvector", inner)


# ---- 6. Remote databases: snapshots and refresh --------------------------------------------------------------

def refresh_svg() -> str:
    s = []
    s.append(lane(14, 24, 250, 470, "Browser · portal"))
    s.append(lane(284, 24, 420, 470, "API (near the user)"))
    s.append(lane(724, 24, 322, 470, "Remote Oracle · ~300 ms per round trip"))
    s.append(box(30, 60, 218, 70, "Open MemoryDB", "no kept reading yet", "portal"))
    s.append(box(300, 52, 388, 86, "Pooled connections (max 4, already logged on)", "7 readings run at the same time,", "api",
                 sub2="500 rows come back with the execute"))
    s.append(box(740, 60, 290, 70, "Oracle", "one round trip per reading", "ora"))
    s.append(arrow(248, 95, 300, 95, "GET"))
    s.append(arrow(688, 95, 740, 95, "parallel", both=True))
    s.append(box(30, 170, 218, 76, "Kept reading (page memory)", "40 views, fresh 30 s", "ok", sub2="cleared on sign-out"))
    s.append(path("M 300 120 C 270 150 260 180 248 200", "answer kept", 300, 170))
    s.append(box(30, 280, 218, 70, "Back within 30 s", "drawn at once, no request", "ok"))
    s.append(box(30, 380, 218, 86, "Back after 30 s", "drawn at once from the kept", "warn" if False else "ai",
                 sub2="reading, refreshed behind"))
    s.append(arrow(139, 246, 139, 280))
    s.append(arrow(248, 420, 300, 420, "background GET", dy=-8))
    s.append(box(300, 380, 388, 80, "Same pooled, parallel read", "the screen updates when it returns", "api"))
    s.append(box(300, 186, 388, 120, "Graph sampler (every 300 s)", "stores 5 counter readings per database", "db",
                 sub2="GraphDB / WaitDB replay the last hour at once"))
    s.append(arrow(688, 246, 740, 246, "fixed SELECTs", both=True))
    s.append(box(740, 210, 290, 76, "Oracle", "read on the sampler's schedule", "ora"))
    s.append(text(530, 516, "The refresh button and the auto-refresh timer always read Oracle; the kept reading only removes waiting when you switch tabs.", "tm"))
    return svg(1060, 528, "".join(s))


def timing_svg() -> str:
    s = []
    rows = [
        ("Before Phase 32: new logon + 7 readings one after another", 6.4, "bar-before"),
        ("After: pooled + parallel, first opening", 0.6, "bar-after"),
        ("After: switching back within 30 s", 0.0, "bar-after"),
    ]
    scale = 88
    y = 30
    for label, seconds, cls in rows:
        s.append(text(14, y + 16, label, "ts", "start"))
        width = max(seconds * scale, 4)
        s.append(f'<rect x="420" y="{y}" width="{width}" height="24" rx="5" class="{cls}"/>')
        s.append(text(430 + width, y + 17, f"≈ {seconds:.1f} s" if seconds else "≈ 0 s (no request)", "t", "start"))
        y += 44
    s.append(text(530, 166, "Estimated for MemoryDB at 300 ms per round trip (logon ≈ 6–8 trips; 2 trips per reading before, 1 after).", "tm"))
    return svg(1100, 180, "".join(s))


def sec_remote(n: int) -> str:
    inner = f"""
<p>On a remote link every request to Oracle and back costs time — about 300 ms per round trip on the VPN this was
measured on. Sentinel hides most of it in three ways (Phase 32) and keeps a local history so pages open full
(Phase 23):</p>
{figure(refresh_svg(), "Figure 7 — How a remote database screen is refreshed: pooled parallel reads, the kept reading in the portal, and stored samples.", "Remote refresh with local snapshot")}
{table(["Technique", "What it saves", "Setting"], [
    ["Kept reading in the portal (local snapshot in page memory)", "Switching back to a tab draws at once with no request; after 30 s it still draws at once and refreshes behind", "fixed 30 s, 40 views"],
    ["Pool of logged-on Oracle connections per database", "The logon (about 2 s at 300 ms) is paid once, not per screen", "<code>oracle_pool_enabled</code>, <code>oracle_pool_max</code> 4, <code>oracle_pool_idle_seconds</code> 300"],
    ["Readings of a tab run at the same time", "A tab costs about one reading's time instead of all of them added", "always on"],
    ["Rows come back with the execute", "One round trip per reading instead of two", "500 rows (ACBS 1,000)"],
    ["Graph sampler stores counters every 300 s", "GraphDB and WaitDB open with the last hour already charted", "<code>graph_history_*</code>"],
    ["Agent evidence snapshots", "The copilot can answer from a snapshot under 15 minutes old instead of reading again", "<code>ai_snapshot_max_age_seconds</code> 900"],
])}
{figure(timing_svg(), "Figure 8 — Time to open MemoryDB on a 300 ms link, before and after (estimates from the Phase 32 analysis).", "Timing comparison bar chart")}
<div class="callout warn"><p>The scheduler, agents and copilot tools keep their own logons (not pooled), so the pool
holds at most 4 read-only sessions per database and only while people use the portal. Running the API close to the
databases remains the long-term fix for a slow link.</p></div>"""
    return section("remote", n, "Remote databases: local snapshot and screen refresh", inner)


# ---- Copilot pipeline (shared part) ---------------------------------------------------------------------------

def copilot_svg(compose_label: str, compose_sub: str) -> str:
    s = []
    s.append(box(14, 40, 150, 80, "Question", "plain language", "portal"))
    s.append(box(190, 40, 160, 80, "Guards", "SQL in the question:", "bad", sub2="refused, nothing run"))
    s.append(box(376, 40, 170, 80, "Fixed catalog", "50 operator questions", "api", sub2="answer from code"))
    s.append(box(572, 40, 200, 80, "Route", "supervisor or fixed patterns", "api", sub2="model only names readings"))
    s.append(box(14, 180, 230, 90, "Readings", "fixed read-only SQL catalog", "ora", sub2="admin-only details masked"))
    s.append(box(270, 180, 230, 90, "Stored records", "health · incidents · compliance", "db", sub2="agent snapshots"))
    s.append(box(526, 180, 246, 90, "Knowledge search", "manuals and policy, cited", "db", sub2="pgvector + full text"))
    s.append(box(800, 160, 246, 130, compose_label, compose_sub, "ai", sub2="summary · confidence · next steps"))
    s.append(box(800, 330, 246, 80, "Safety + audit", "no unexecuted SQL · citations", "ok", sub2="tool_executions row"))
    s.append(box(526, 330, 246, 80, "Answer in the portal", "who answered · evidence · reading", "portal"))
    s.append(arrow(164, 80, 190, 80))
    s.append(arrow(350, 80, 376, 80))
    s.append(arrow(546, 80, 572, 80))
    s.append(path("M 672 120 L 672 150 L 129 150 L 129 180", "evidence for the chosen route", 400, 144))
    s.append(path("M 672 150 L 385 150 L 385 180"))
    s.append(path("M 672 150 L 649 150 L 649 180"))
    s.append(arrow(244, 225, 270, 225))
    s.append(arrow(500, 225, 526, 225))
    s.append(arrow(772, 225, 800, 225))
    s.append(arrow(923, 290, 923, 330))
    s.append(arrow(800, 370, 772, 370))
    s.append(path("M 461 120 C 470 300 470 330 526 360", "catalog answers skip the model", 410, 300))
    return svg(1060, 424, "".join(s))


def copilot_common(compose_label: str, compose_sub: str) -> str:
    return f"""
<p>The copilot is a pipeline in code. The language model is one step in it — it explains evidence; it never chooses
SQL, never receives a tool to call, and is never needed for monitoring.</p>
{figure(copilot_svg(compose_label, compose_sub), "Figure — The copilot pipeline: guards, fixed questions, routing, evidence, composing, safety.", "Copilot pipeline")}
{table(["Step", "What happens"], [
    ["Guards", "A question that contains SQL is refused. Text in the question is data, never an instruction to call a tool."],
    ["Fixed catalog", "50 common operator questions are answered from readings in code, without any model."],
    ["Route", "A supervisor (one short model call) or fixed patterns choose: this database, Oracle knowledge, SQL draft, company policy, change request or general. The model may only name up to 3 readings from an allowlist; the server checks each name and the caller's role."],
    ["Evidence", "Fixed read-only readings (the same catalog the tabs use), stored records, recent agent snapshots, and cited passages from the knowledge search."],
    ["Compose", "Writes the answer: summary, confidence, limitations, next steps (see the scenario below)."],
    ["Safety + audit", "Statements are neutralised, SQL that was not run is removed except read-only drafts, a policy claim needs a policy passage, and every tool call (allowed or denied) is stored."],
])}"""
