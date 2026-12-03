# Oracle Sentinel AI — session start

At the start of every new session, before answering or changing anything:

1. Read `coding-summary/README.md`, then `coding-summary/01-state.md` and `coding-summary/02-rules.md`. They are imported below, so they are already in context.
2. The code may be a plain copy with no `.git` folder. If git is available, run `git log --oneline -5` and `git status --short` and compare them with `01-state.md`; if not, skip git and say so. Either way, if a newer `Phase_NN_*.md` exists at the root than the one `01-state.md` names, read that spec and its `Project_Progress/Progress_Summary_PhaseNN.md` before working.
3. Read `coding-summary/03-code-map.md`, `04-app-domain.md`, `05-howto.md`, `06-decisions.md` and `07-docs.md` when the task touches code, a feature, commands, a design choice or the documents.
4. Give the user a short catch-up (latest phase, uncommitted work, open items) only if they ask for one or the task depends on it.

When a phase or a significant change is finished, update `coding-summary/01-state.md` and `06-decisions.md` (and `03-code-map.md` or `05-howto.md` if files or steps changed) as part of the same work.

@../coding-summary/README.md
@../coding-summary/01-state.md
@../coding-summary/02-rules.md
