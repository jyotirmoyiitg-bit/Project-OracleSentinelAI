# Phase 33 Implementation Summary — Portal looks

**Status:** The portal has two looks, Sentinel light (as before) and Operator console. The administrator sets the default from the portal, and each user can choose their own look from the top bar. Automated checks pass, and the browser check passed on synthetic data.<br>
**Phase specification:** [Phase 33 — Portal looks](../Phase_33_Portal_Looks.md), written before the code changes.<br>
**Previous summary:** [Phase 32 — Faster database tabs on remote links](./Progress_Summary_Phase32.md)<br>
**Architecture:** [docs/architecture.md](../docs/architecture.md)

The migration head stays `0013`, and there are no Oracle grants or SQL changes. One setting was added (`portal_look`, Admin, Portal). Privileged execution stays disabled.

## What was asked

1. The user was shown four looks (A Sentinel light, B Control room, C Enterprise slate, D Operator console) and chose **A and D**.
2. "i want these to be controlled from the portal".

## What changed

| Area | Change |
|---|---|
| Stylesheets | `styles.css` and `acbs/acbs.css`: 867 colours rewritten as `var(--c-<token>, <colour>)`, plus the two font stacks. Unwrapped, the files are identical to before, so Sentinel light is unchanged |
| Token choice | `frontend/scripts/tokenize_colours.py` assigns each colour a token from its family and lightness band:<br>- 14 slate tokens<br>- 5 colour families with 6 bands each<br>- shadow, backdrop, glow and highlight<br>It can be rerun, and `--check` reports colours left without a token |
| Operator console | `frontend/src/looks.css`:<br>- every token for `:root[data-look="operator_console"]`: dark green-black surfaces, a phosphor-green accent, amber and red alerts, Consolas or Cascadia Mono type<br>- square corners and a flat brand mark<br>- explicit colours for two GraphDB badges<br>- console rules for the shared `license.css` |
| Charts | `TimelineChart`, `ForecastPanel`, `WaitCharts` and `WaitStats` take their grid, tick, tooltip and series colours from tokens (`--c-series-1` to `--c-series-10`) |
| Control | Backend: `portal_look` setting (`sentinel_light` or `operator_console`), in the new Portal section, sent with `/api/v1/auth/session`.<br>Frontend: `look.ts` applies the look through `data-look` on `<html>`. The top-bar Portal look selector stores the user's choice in that browser; Default follows Admin. The Admin page has a Portal look panel with previews. The first frame uses the stored look, so the page does not flash |

## Found while building

- **`license.css`:** it must stay byte-identical to the ACBS Sentinel copy (a test enforces this), so it keeps its colours, and `looks.css` colours its rules instead.
- **Navy shadows:** they were first classed as the accent colour. Only a saturated indigo now becomes the glow token.
- **GraphDB badges:** their gradients run light to dark. Once the bands flipped, the gears had a dark centre under dark text; `looks.css` now gives them console colours.

## Files

- **Backend:**
  - `config/settings.py`, `config/store.py`, `api/v1/auth.py`
  - test: `tests/api/test_phase33_look.py`
- **Frontend (new):**
  - `src/look.ts`, `src/looks.css`, `scripts/tokenize_colours.py`
  - test: `src/Phase33.test.tsx`
- **Frontend (changed):**
  - `src/styles.css`, `src/acbs/acbs.css`, `src/main.tsx`, `src/api.ts`, `src/App.tsx`, `src/AdminPage.tsx`
  - charts: `components/TimelineChart.tsx`, `components/ForecastPanel.tsx`, `WaitCharts.tsx`, `WaitStats.tsx`
- **Live check:** `test_real_phase33/Verify_Phase33_Real.ps1`, `real_runtime.py`, `.env` (copied from Phase 32; not committed)
- **Docs:** `Phase_33_Portal_Looks.md`, `docs/architecture.md`, `docs/operations-runbook.md`

## Verification

| Check | Result |
|---|---|
| Backend | 669 passed, 1 skipped (4 new) |
| Frontend | 118 passed (10 new); TypeScript clean |
| Ruff, mypy | Clean on new and changed files |
| Guard tests | No stylesheet colour without a token. Every token is defined for the console. Every coloured `license.css` rule has a console rule |
| Browser (synthetic, ports 8010/5180) | **Console:** Fleet, Overview, GraphDB, WaitDB, MemoryDB, StorageDB, SessionDB, ACBS EOD (with an EOD run), Admin, License and Incidents. Chart colours resolve through `var()`.<br>**Light:** unchanged after switching back |
| Launcher | Parses; `-CheckPrerequisites` passes. Not run in full, because it stops ports 8000 and 5173 |

## Open decisions

- The user's own look is kept in the browser, not with the account.
- The console palette and the look names are this phase's choices.
- The sign-in page in the console was not seen in the browser, because the synthetic check ran with sign-in off.
