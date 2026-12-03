# 07 — Other documents

Where to look for more depth. The paths are relative to the repository root.

## Specs and progress (newest is the most reliable)

| Document | Use |
|---|---|
| `Phase_NN_<Title>.md` (root) | The spec of each phase: what was asked, decisions, files, verification. Phases 32–35 were written before the code and end with "what changed while building it, and results". Missing numbers: 9 (its policy is in `docs/assistant-policy.md`), 10, 29, 30 |
| `postgres_local/README.md`, `llm_local/README.md` | How to set up a local PostgreSQL (Phase 34), and how to prepare, import and run the CPU model (Phase 35) |
| `Phase_22_Agentic_Design.html` | Illustrated agent design |
| `Project_Progress/Progress_Summary_PhaseNN.md` | What each phase actually delivered, with test counts and open decisions. **Keep it complete**: it is the source for the user's quarter summaries |
| `Project_Progress/Progress_Summary_Configuration.md` | The settings-in-PostgreSQL step (migration `0010`) |
| `Project_Progress/Project_Quarter1_Summary.md` / `.html` | Phases 0–25 overview: the decision trail, risks, ideas. The user writes Quarter 2 (phases 25–50) |
| `Oracle_Sentinel_AI_Implementation_Plan.md`, `Oracle_Sentinel_AI_Revised_HLD_v2.html` | The original plan and high-level design. Historical; later phases changed details |
| `How_To_Run_Sentinel.html` | An illustrated run guide |
| `Project_Artifacts/Product_Architecture_with_APIKey.html`, `Product_Architecture_with_LLM_in_code.html`, `HowToRun_with_CodeLLM.html` | Illustrated, offline pages (inline SVG diagrams): architecture, how it works, workflow, Docker, PostgreSQL and pgvector, remote refresh, the copilot with a hosted or GPU model, or in code with the CPU model; step-by-step run on an offline target. Rebuild with `.\.venv\Scripts\python.exe Project_Artifacts\_source\build.py` |
| `Project_Artifacts/Oracle_Sentinel_ACBS_EOD.pptx` | 32-slide product deck for business and operations audiences: the problem (shared privileged passwords, ad-hoc SQL, EOD buried in the ACBS GUI, late discovery), the answer, a screen-by-screen demo from logon to the EOD step grid (synthetic data), the AI copilot on a local LLM (what it does for an operator, how an answer is checked, the four engines), security, modern UI, before and after, deployment. Speaker notes on every slide. Built with pptxgenjs outside the repository; edit it in PowerPoint |

## `docs/`

| Document | Use |
|---|---|
| `architecture.md` | **The current architecture in prose**, one section per feature (copilot, agents, database sections, ACBS EOD, faster tabs, portal looks, graph history, labelled metrics, proposals) plus the non-negotiable principles. Update it each phase |
| `architecture_v3.html`, `architecture_v2.html`, `architecture.html` | Illustrated architecture. v3 lists components and their switches, and v2 shows data flow. Both are current to Phase 25; v1 stops at GraphDB |
| `operations-runbook.md` | **How to run and operate**: start-up, synthetic mode, polling and recovery, and one section per phase (newest first) with settings, grants and launcher use |
| `api-contracts.md` | REST endpoints and payloads by area (registry, detail, compliance, metrics, alerts, knowledge, copilot, GraphDB, WaitDB, security, agents, sections, proposals). Not updated for every later phase; the code in `api/v1/` wins |
| `assistant-policy.md` | Which source may make which claim (model, reading, manual, policy), routing and the supervisor, answer contents, fleet questions, agents |
| `oracle-permissions.md` | GSYSTEM privileges, the ORA-02030 gotcha (grant on `V_$` views), provisioning, verification, emergency revoke |
| `security-threat-model.md`, `privileged-operations-security-review.md` | Threats, and why privileged execution stays off |
| `project_review__feedback_post_24.md` | A review after Phase 24 that fed later phases |
| `agentic_ai_architecture_for_oracle_sentinel.html` | Agent architecture background |
| `adr/README.md` | An architecture decision record index (sparse; decisions live in the phase specs) |

## Other places

| Path | Use |
|---|---|
| `README.md` | A short quick start (lists phases 0–8 only) |
| `scripts/oracle/README.md` | The order of the GSYSTEM and ACBS grant scripts |
| `scripts/implementation/Oracle_Sentinel_PDB_NonCDB_50_Question_implementation.md` | The 50 copilot catalog questions and their tools |
| `knowledge-intake/README.md` | How manuals and policy files are taken in and quarantined |
| `licensing/README.md` | Issuing and installing licence keys |
| `ACBSEOD/README.md`, `ACBSEOD/docs/` | The separate ACBS Sentinel app (being spun off; its "move into Oracle Sentinel" table is outdated) |
| `.junie/plans/` | Plans from another coding agent (historical) |
| `test_real_phaseNN/Verify_PhaseNN_Real.ps1` | The header comment of each launcher says exactly what that phase's live check does and what it changes |
