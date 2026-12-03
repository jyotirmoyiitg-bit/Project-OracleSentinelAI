Use the first prompt so the agent reads the summary and catches up before a task. Use the second to have it check that the summary still matches the code. Both work in Claude Code and in GitHub Copilot Chat (agent mode) in VS Code.
==========================================================================================================================================================================================
==========================================================================================================================================================================================
1. Catch up before working

Before doing anything, read coding-summary/README.md and then every file it lists, in order (01-state.md to 07-docs.md). Treat 02-rules.md as hard rules you must follow.

This code is a plain copy and may have no .git folder. Use git only if it is available; otherwise do not try. Work out the current state from the files themselves:
- the highest-numbered Phase_NN_*.md at the repository root;
- the highest-numbered Project_Progress/Progress_Summary_PhaseNN.md;
- the newest file in backend/alembic/versions (the schema version).
If any of these is newer than what coding-summary/01-state.md says, read that phase's spec and progress summary as well.

Reply with no more than 10 lines:
- the latest phase and the schema version;
- the open items waiting on me;
- anything in the summary that looks out of date compared with the files.
Treat the "uncommitted" notes in 01-state.md as unverifiable without git, and say so.

Do not change any files. Then wait for my task.

2. Check that the summary is accurate

Review the coding-summary folder against the code in this folder. Do not trust the summary; check each fact in the code and the documents it cites. This code is a plain copy and may have no .git folder: skip anything that needs git, such as the last commit or uncommitted work, and mark it "not checkable without git".

Check:
1. 01-state.md: phase list against the Phase_NN_*.md and Project_Progress/Progress_Summary_PhaseNN.md files; schema version against backend/alembic/versions and backend/tests/test_migrations.py; test counts and open items against the latest progress summary.
2. 02-rules.md: every rule is still enforced in code (fixed SQL only in adapters/oracle/activity.py CATALOG and acbs/queries.py, bind_value_allowed, rbac.require plus record_action on changing routes, licensed() on routers, var(--c-…) colours, files identical with ACBSEOD).
3. 03-code-map.md: every path, module, router, page and route exists and is described correctly.
4. 04-app-domain.md: roles and permissions match backend/src/sentinel/auth/rbac.py; licence features match license_keys.py; tabs and readings match the code.
5. 05-howto.md: commands and recipe steps are correct for this code (paths, file names, function names).
6. 06-decisions.md and 07-docs.md: they agree with the phase specs and progress summaries, and no document is missing.

Report a table with columns File | Claim | What the code shows | Fix, listing only claims that are wrong, missing, out of date, or not checkable without git, most important first. Then list anything an agent would need that the summary does not cover.

Do not edit files, run the launchers in test_real_phase*, start servers, or connect to Oracle. Reading files and running the unit tests (pytest, vitest) are allowed.

To have the agent fix what it finds, send this after its report:

Apply the fixes from your table to the coding-summary files only. Keep each file short and factual and match the existing style. Do not touch anything outside coding-summary.

I also changed two places that assumed git was always present:

.claude/CLAUDE.md: a new session now uses git only if the copy has a .git folder. Otherwise it skips git and judges what's current from the newest phase spec.
coding-summary/README.md: the "last refreshed" check no longer depends on git.

Because the git details can't be confirmed on a plain copy, keep the "Last commit" and "Uncommitted" lines in 01-state.md up to date before you copy the code.















































================================================================================================================================================================================================
===============================================================================================================================================================================================

1. Catch up before working

Before doing anything, read coding-summary/README.md and then every file it lists, 
in order (01-state.md to 07-docs.md). 
Treat 02-rules.md as hard rules you must follow. Then run `git log --oneline -5` and `git status --short` and compare them with 01-state.md. If a Phase_NN_*.md at the repository root is newer than the latest phase in 01-state.md, read that spec and its Project_Progress/Progress_Summary_PhaseNN.md as well.

Reply with no more than 10 lines:
- the latest phase and what is uncommitted;
- the open items waiting on me;
- anything in the summary that looks out of date compared with git.

Do not change any files. Then wait for my task.

2. Check that the summary is accurate

Review the coding-summary folder against the actual repository. Do not trust the summary; verify each fact in the code, git, and the docs it cites.

Check:
1. 01-state.md: last commit, uncommitted work, Alembic head (backend/alembic/versions), phase list against the Phase_NN_*.md files, open items.
2. 02-rules.md: every rule is still enforced in code (fixed SQL only in adapters/oracle/activity.py CATALOG and acbs/queries.py, bind_value_allowed, rbac.require plus record_action on changing routes, licensed() on routers, var(--c-…) colours, files identical with ACBSEOD).
3. 03-code-map.md: every path, module, router, page and route exists and is described correctly.
4. 04-app-domain.md: roles and permissions match backend/src/sentinel/auth/rbac.py; licence features match license_keys.py; tabs and readings match the code.
5. 05-howto.md: commands and recipe steps are correct for this repository (paths, file names, function names).
6. 06-decisions.md and 07-docs.md: they agree with the phase specs and progress summaries, and no document is missing.

Report a table with columns File | Claim | What the code shows | Fix, listing only claims that are wrong, missing, or out of date, most important first. Then list anything an agent would need that the summary does not cover.

Do not edit files, run the launchers in test_real_phase*, start servers, or connect to Oracle. Read-only checks, git commands, and unit tests (pytest, vitest) are allowed.

To have the agent fix what it finds, send this after its report:

Apply the fixes from your table to the coding-summary files only. Keep each file short and factual and match the existing style.

Copilot in VS Code:

Use Agent mode, not Ask, so it can open files and run git.
If it doesn't read the folder on its own, add #codebase or attach the folder with #file:coding-summary.
Copilot doesn't read .claude/CLAUDE.md. For it to load the summary automatically every time, the file it reads is .github/copilot-instructions.md, which I can create with the same instructions as .claude/CLAUDE.md.