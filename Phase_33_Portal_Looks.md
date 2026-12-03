# Phase 33 — Portal looks: Sentinel light and Operator console

**Phase:** 33
**Status:** Implemented (this document was written before the code changes; section 11 records what changed while building it)
**Prerequisites:** [Phase 32 — Faster database tabs on remote links](Phase_32_Faster_Tabs.md)

## 1. What was asked

The user was shown four look-and-feel options for the portal:

| Option | Name | Description |
|---|---|---|
| A | Sentinel light | The portal as it is today: soft white cards, indigo accent, DM Sans and Manrope |
| B | Control room | Dark navy, cyan data, amber alerts |
| C | Enterprise slate | Dense grids, square corners, teal accent |
| D | Operator console | Dark, monospace type, green readings with amber and red alerts, a terminal feel |

The user chose **A and D**. The user's words: "do A and D in phase 33, i want these to be controlled from the portal".

So this phase:

1. keeps look A exactly as it is today;
2. adds look D;
3. makes the look a setting **controlled from the portal**, not from a file or an environment variable.

B and C are not built. Section 4.5 shows how a later phase adds another look.

## 2. Where the colours are today (the problem)

The portal has no theme layer. Its colours are written directly into the stylesheets:

| Place | Colour literals |
|---|---|
| `frontend/src/styles.css` (1,272 lines) | Most of them |
| `frontend/src/acbs/acbs.css` | ACBS EOD tab, Phase 31 |
| `frontend/src/license.css` | License page |
| **Total in CSS** | **About 890 uses of 350 different colours** |
| TSX charts | `components/TimelineChart.tsx`, `components/ForecastPanel.tsx`, `WaitCharts.tsx`, `WaitStats.tsx`: grid lines, tick labels, tooltip borders, and series palettes passed as props to Recharts or written into SVG |

The `:root` block defines only seven custom properties (`--ink`, `--muted`, `--line`, `--panel`, `--accent`, `--accent-dark`, `--shadow`), and most rules do not use them.

The fonts are written the same way: `'DM Sans', 'Segoe UI', sans-serif` for text and `Manrope, sans-serif` for headings. No web font is loaded, so a machine without those fonts falls back to Segoe UI. That stays as it is.

**The consequence:** a second look cannot be a short override file. It would have to repeat hundreds of selectors and would fall out of step with every later CSS change.

The 350 colours fall into a few families:

| Family | Different colours | Uses |
|---|---|---|
| Slate (greys and greyish blues: page, panels, lines, text) | about 180 | about 560 |
| Indigo accent (links, selection, primary buttons, charts) | about 55 | about 110 |
| Red (critical, errors, remove buttons) | 42 | 78 |
| Amber (warnings, production tags) | 43 | 63 |
| Green (healthy, success) | 27 | 60 |
| Violet (staging tags) | 5 | 5 |
| Translucent (shadows, backdrops, focus rings) | 17 | 26 |

## 3. The approach in one paragraph

Every colour in the CSS becomes a **named colour with today's colour as its fallback**:

```css
color: #536176;                    /* before */
color: var(--c-text, #536176);     /* after */
```

Look A defines **none** of the `--c-*` names, so the browser uses every fallback and look A is the same colours as today, pixel for pixel. Look D defines all of them in one block in `frontend/src/looks.css`, under `:root[data-look="operator_console"]`. The portal switches looks by setting `data-look` on `<html>`.

## 4. Change 1 — named colours in the stylesheets

### 4.1 Decisions

| # | Decision | Why |
|---|---|---|
| 1 | Tokens are written with the original literal as the fallback: `var(--c-NAME, <original>)` | Look A stays exactly as today with no risk of drift. The user picked A as it is |
| 2 | Each literal is assigned a token **by a script**, not by hand: the colour's family (hue and chroma) and its lightness band choose the token (table 4.2) | 890 edits by hand would be error-prone, and the same rule then applies to any later CSS |
| 3 | White used as **text** (`color: #fff`) becomes `--c-on-strong`, not `--c-panel` | In look D the panels are dark. White text sits on strong colours (primary buttons, count badges) that become light in D, so that text must become dark |
| 4 | Shadows (translucent slate, alpha up to 0.2) become `--c-shadow`; backdrops (alpha over 0.2) `--c-backdrop`; translucent accent (focus rings, glows) `--c-glow` | D is flat: it has no shadows, but keeps a visible focus ring |
| 5 | Fonts get two tokens: `--c-font` (text) and `--c-font-head` (headings, values) | D uses monospace throughout. Existing monospace rules (Consolas, Cascadia Mono) stay as they are |
| 6 | Token names are prefixed `--c-` | They must not clash with the seven existing custom properties, which now take their own values from `--c-*` too (`--ink: var(--c-ink, #202b40)`) |
| 7 | A guard test fails when a stylesheet gets a bare colour literal outside a `var(--c-…, …)` fallback | So later phases keep both looks working. An agent adding CSS must write `var(--c-<token>, <colour>)` |
| 8 | A second guard test fails when any `--c-*` name used in CSS or TSX is missing from the D block | Look D can never silently fall back to a light colour on a dark page |

### 4.2 Token table

The lightness L is HSL lightness from 0 to 1. "Representative A" is the most common colour in that band today; the real fallback is always the original literal, so A does not change.

**Slate tokens:** neutral colours, and blue-greys with low chroma.

| Token | L band | Representative A | Operator console D | Typical use |
|---|---|---|---|---|
| `--c-panel` | ≥ 0.995 | `#fff` | `#121512` | Cards, panels, top bar, inputs |
| `--c-raised` | 0.975–0.995 | `#f8f9fc` | `#161a16` | Table headers, row hover |
| `--c-bg` | 0.955–0.975 | `#f5f7fb` | `#0c0e0c` | Page background |
| `--c-fill` | 0.935–0.955 | `#f0f2f6` | `#1a1f1a` | Neutral chips, quiet buttons |
| `--c-line` | 0.90–0.935 | `#e5eaf1` | `#262c26` | Borders, dividers |
| `--c-line-strong` | 0.84–0.90 | `#d9e0eb` | `#343c34` | Input borders, strong dividers |
| `--c-faint` | 0.70–0.84 | `#b1bac8` | `#4a554a` | Disabled text, faint marks |
| `--c-subtle` | 0.61–0.70 | `#99a3b1` | `#627062` | Captions, meta text |
| `--c-muted` | 0.53–0.61 | `#8290a4` | `#7a887a` | Labels, table headings |
| `--c-soft` | 0.445–0.53 | `#667388` | `#94a294` | Notes |
| `--c-text` | 0.36–0.445 | `#536176` | `#b3c0b3` | Body text |
| `--c-strong` | 0.26–0.36 | `#3e4b60` | `#cbd8cb` | Emphasised text |
| `--c-ink` | < 0.26 | `#202b40` | `#e3eee0` | Headings, values |
| `--c-on-strong` | (white as text) | `#fff` | `#0a0d0a` | Text on primary buttons and badges |

**Colour families:** accent (indigo, D: phosphor green), good (green, D: emerald), warn (amber), bad (red), violet. Each family has the same six bands.

| Band | L band | Use |
|---|---|---|
| `wash` | ≥ 0.945 | Very light backgrounds (selected row, chip) |
| `tint` | 0.85–0.945 | Badge backgrounds |
| `line` | 0.70–0.85 | Coloured borders |
| `main` | 0.55–0.70 | The colour itself: accent, chart lines |
| `strong` | 0.40–0.55 | Buttons, dots, strong marks |
| `ink` | < 0.40 | Coloured text on a wash or tint |

| Family | Token prefix | Representative A main | D wash / tint / line / main / strong / ink |
|---|---|---|---|
| Accent | `--c-accent-*` | `#566fe7` | `#102016` / `#15301f` / `#23573a` / `#4ade80` / `#6ee79a` / `#a7f3c0` |
| Good | `--c-good-*` | `#4ab38a` | `#0e1f19` / `#123326` / `#1f5c45` / `#34d399` / `#6ee7b7` / `#a7f3d0` |
| Warn | `--c-warn-*` | `#da9b2c` | `#221a0a` / `#33260c` / `#6b4f12` / `#fbbf24` / `#fcd34d` / `#fde68a` |
| Bad | `--c-bad-*` | `#cf5962` | `#261113` / `#3a1619` / `#7f2a32` / `#f87171` / `#fca5a5` / `#fecaca` |
| Violet | `--c-violet-*` | `#805fb5` | `#1c1628` / `#2a2140` / `#4c3d75` / `#a78bfa` / `#c4b5fd` / `#ddd6fe` |

In D the order runs the other way: `ink` is the lightest, because on a dark page coloured text has to be light. So `wash` stays "the quietest background" and `ink` stays "the most readable text" in both looks.

**Other tokens:**

| Token | A | D |
|---|---|---|
| `--c-shadow` | (each original translucent slate) | `transparent` |
| `--c-backdrop` | (original) | `rgba(0, 0, 0, .65)` |
| `--c-glow` | (original translucent indigo) | `rgba(74, 222, 128, .35)` |
| `--c-font` | `'DM Sans', 'Segoe UI', sans-serif` | `Consolas, 'Cascadia Mono', 'Courier New', monospace` |
| `--c-font-head` | `Manrope, sans-serif` (and its variants) | the same monospace stack |
| `--c-series-1` … `--c-series-10` | today's chart palettes | bright console palette (section 6) |
| `--c-chart-grid`, `--c-chart-tick` | `#e9edf4` / `#e6ebf2`, `#8a95a8` | `#262c26`, `#7a887a` |

**How the family is chosen** (in the script):

- The **chroma** is the largest RGB channel minus the smallest, out of 255.
- **Slate:** chroma under 10. Blue-greys (hue 200–260) also count as slate when their chroma is under 40, unless their hue is 225–260 with a chroma of 14 or more.
- **Accent:** hue 200–260 that is not slate (indigo, and the few info blues).
- **Good:** hue 70–200 (green and teal).
- **Warn:** hue 15–70 (amber and yellow).
- **Bad:** hue under 15 or 335 and over (red), and 300–335 (pink).
- **Violet:** hue 260–300.

### 4.3 Files

| File | Change |
|---|---|
| `frontend/scripts/tokenize_colours.py` (new) | The script in 4.1 #2. It is run once in this phase and kept, so the rule is written down and can be run again on new CSS. It is idempotent: it skips literals that are already a `var(--c-…)` fallback |
| `frontend/src/styles.css`, `acbs/acbs.css` | Every colour literal becomes `var(--c-<token>, <literal>)`. Every `'DM Sans'` and `Manrope` font stack becomes `var(--c-font, …)` or `var(--c-font-head, …)` |
| `frontend/src/license.css` | **Not changed** (see section 11): it must stay byte-identical to the ACBS Sentinel copy. `looks.css` gives each of its coloured rules a console rule instead |
| `frontend/src/looks.css` (new) | The D block: every `--c-*` token, plus `color-scheme: dark` and the small structural overrides in 4.4. Imported in `main.tsx` after `styles.css` |
| `frontend/src/Phase33.test.tsx` (new) | The two guard tests (4.1 #7 and #8) and the switching tests (section 5) |

### 4.4 Structural differences in D

D is not only a palette. A few rules in `looks.css` change shape, all under `:root[data-look="operator_console"]`:

- corners: cards, panels, metric cards, badges and buttons get a 3–4 px radius instead of 8–12 px;
- no gradients on the brand mark (a flat accent square);
- headings and values: `letter-spacing: 0`, because the negative tracking set for Manrope crowds monospace;
- the page background gets no shadows (already covered by `--c-shadow`).

Nothing else about layout changes: the same pages, the same sizes, the same controls.

### 4.5 Adding another look later

1. Add the value to `portal_look` (section 5.1).
2. Copy the D block in `looks.css` under `:root[data-look="<name>"]` and give each token its value.
3. The guard test in 4.1 #8 runs for every look block, so a missing token fails the build.

## 5. Change 2 — the look is controlled from the portal

### 5.1 Decisions

| # | Decision | Why |
|---|---|---|
| 1 | **The administrator sets the portal default:** new setting `portal_look`, either `sentinel_light` (the default) or `operator_console` | "Controlled from the portal": it is saved in the Admin page, stored in PostgreSQL (`app_config`), audited (`config.update`) like every setting, and needs no restart |
| 2 | The Admin page gets a **Portal look** panel with the two looks as choices and a small preview of each. The setting also appears in Configuration under a new **Portal** section | A plain text box would invite typing errors in a value that has only two choices |
| 3 | **Each user can override it** with a **Look** selector in the top bar: "Portal default (…)", "Sentinel light", "Operator console" | A DBA on a night shift may want D while the office default stays A |
| 4 | The user's own choice is kept **in that browser** (`localStorage` key `sentinel.look`), not in the account | AD and OIDC users have no account row to store it in, and a look is a per-screen preference. This needs no migration. Open choice: a later phase can store it with the account |
| 5 | `GET /api/v1/auth/session` returns `look` (the portal default), signed in or not | The sign-in page then already uses the portal's look. A look name is not sensitive |
| 6 | The look is applied by setting `data-look` on `<html>`; look A removes the attribute | One switch point. Look A then runs exactly today's CSS |
| 7 | To avoid a flash at start-up, `main.tsx` applies the user's stored choice, or the last default seen (`sentinel.look.default`), before the first render | Otherwise a console user would see a white page for a moment on every load |
| 8 | When an administrator saves a new default, the open portal switches at once. Other users see it on their next page load or session check | There is no push channel. This is enough for a setting changed rarely |
| 9 | Every storage read and write is wrapped in `try`/`catch` | Private windows and blocked storage must still show the portal default |
| 10 | `<meta name="theme-color">` follows the look | The browser's own frame matches the page |

### 5.2 Files

| File | Change |
|---|---|
| `backend/src/sentinel/config/settings.py` | `portal_look: Literal["sentinel_light", "operator_console"] = "sentinel_light"` |
| `backend/src/sentinel/config/store.py` | New section `("Portal", ("portal_look",))` after Application; the key is editable |
| `backend/src/sentinel/api/v1/auth.py` | `look` added to both session payloads |
| `frontend/src/look.ts` (new) | `LOOKS`, `type Look`, `storedLook()`, `setStoredLook()`, `applyLook()`, `effectiveLook()`, `rememberDefault()` |
| `frontend/src/main.tsx` | Imports `looks.css`; applies the stored look before render |
| `frontend/src/api.ts` | `AuthSession.look`; `getSession` passes it through (`sentinel_light` when missing or unknown) |
| `frontend/src/App.tsx` | Holds the portal default and the user's choice; applies the effective look; passes the **Look** selector to the header; the Admin page reports a saved default back |
| `frontend/src/AdminPage.tsx` | The **Portal look** panel |
| `frontend/src/styles.css` | Small rules for the Look selector (same shape as the refresh selector) and for the Admin panel previews |

## 6. Change 3 — charts follow the look

Recharts draws SVG, and browsers accept `var()` in SVG presentation attributes and inline styles. So the chart colours become CSS variables too:

| File | Change |
|---|---|
| `components/TimelineChart.tsx` | Grid `var(--c-chart-grid, #e9edf4)`, ticks `var(--c-chart-tick, #8a95a8)`, tooltip border, background and text from `--c-line`, `--c-panel` and `--c-ink`, legend text `--c-soft`, active-dot ring `--c-panel`. `SERIES_COLOURS[i]` becomes `var(--c-series-<i+1>, <original>)` |
| `components/ForecastPanel.tsx` | Grid, ticks, capacity line `--c-bad-strong`, band `--c-accent-tint`, observed `--c-accent-main`, forecast `--c-warn-strong` |
| `WaitCharts.tsx`, `WaitStats.tsx` | Grid lines `--c-chart-grid`. `CHART_COLORS` and `CLASS_COLORS` entries become `var(--c-series-N, <original>)` |

D series palette: `#4ade80`, `#fbbf24`, `#38bdf8`, `#f472b6`, `#a78bfa`, `#34d399`, `#fb923c`, `#f87171`, `#60a5fa`, `#a3e635`.

Any code that needs a series colour as a plain hex value (for example to compute a lighter shade) is checked while building. If one exists, it reads the resolved value with `getComputedStyle`.

## 7. What does not change

- **Look A:** every colour is today's colour.
- **Layout:** pages, routes, sizes and controls.
- **The data:** readings, the Phase 32 kept readings, and the Oracle work.
- **No migration:** `portal_look` is one row in the existing `app_config` table.
- **Permissions:** only administrators change the portal default (the existing admin rule). Every signed-in user can choose their own look.

## 8. Risks and how they are handled

| Risk | Handling |
|---|---|
| The script assigns a token that reads wrongly in D (for example a light slate used as text on a dark chip) | Every page is checked in D in the browser (section 9); a wrong pick is fixed by giving that rule an explicit token. Look A cannot be affected, because its fallbacks are the original literals |
| A later CSS change adds a bare colour that D does not cover | Guard test 4.1 #7 fails |
| Monospace at the same pixel size is wider, so some tables or labels overflow | Checked page by page in D; `looks.css` may reduce letter-spacing or font size for a few dense rules |
| `var()` in Recharts attributes not drawn | Checked in the browser on GraphDB, WaitDB and the forecast panel |
| Flash of the wrong look at load | Decision 5.1 #7 |
| Storage blocked | Decision 5.1 #9: the portal default is used |

## 9. How to verify

**Automated:**

```powershell
cd backend; python -m pytest -q
```

```powershell
cd frontend; npx vitest run; npx tsc --noEmit
```

**What the tests cover:**

- **Guard tests:** no bare colour in the CSS, and D defines every token.
- The session returns `look`.
- `portal_look` accepts only the two values.
- The top-bar selector sets `data-look` and keeps the choice.
- "Portal default" follows the administrator's setting.
- Saving in the Admin panel applies at once.
- Blocked storage falls back to the default.

**Browser,** on spare ports (8010/5180, synthetic data, the user's servers on 8000/5173 are not stopped):

- every main page in A, compared by eye with today;
- every main page in D: Fleet, a database's Overview, GraphDB, WaitDB, MemoryDB, StorageDB, ParameterDB, AlertDB, SessionDB, ACBS EOD, Copilot, Incidents, Admin, License and the sign-in page;
- the Admin panel switch, and the top-bar override.

**Live launcher,** `test_real_phase33\Verify_Phase33_Real.ps1`, built like the Phase 32 launcher:

- step 7 reads the session's `look`;
- it saves `portal_look = operator_console` through the Admin API, reads it back, then restores the value it found;
- `-Interactive` opens the portal so the user can try both looks.

It stops whatever is on ports 8000 and 5173, like the earlier launchers.

## 10. Not included

- Looks B (Control room) and C (Enterprise slate).
- Storing the user's choice with their account (5.1 #4).
- Following the operating system's light or dark setting automatically.
- Pushing a changed default to portals that are already open.
- The ACBSEOD separate app, which keeps its own styling.

## 11. What changed while building it, and results

### 11.1 What changed while building it

| # | Change | Why |
|---|---|---|
| 1 | `license.css` keeps its literal colours. `looks.css` has one console rule for each of its coloured rules, built with the same token rule. A test checks that every coloured selector has one | `tests/test_license.py` requires `license.css` to be byte-identical in Oracle Sentinel and ACBS Sentinel, and ACBSEOD is not changed |
| 2 | Translucent navy shadows were first read as the accent family (their chroma is about 50). Now only a saturated indigo (chroma 100 or more) becomes `--c-glow`; the rest become `--c-shadow` or `--c-backdrop` | The page shadow would otherwise have become a green glow in the console |
| 3 | New token `--c-highlight` for the one translucent white (the stripes on the rate bars) | It is neither a shadow nor a backdrop |
| 4 | `looks.css` sets two GraphDB badges explicitly: the process gears get a light console gradient, and the empty pills and gears get `--c-line-strong` with `--c-soft` text | Their gradients run light to dark in A. Once the bands flip, the centre became dark under dark text |
| 5 | The guard tests read the sources through Vite (`import.meta.glob` with `?raw`), not `node:fs` | The frontend has no Node type definitions, and `tsc` must stay clean |
| 6 | `frontend/scripts/tokenize_colours.py --check` exits 1 on any colour without a token | The same rule is usable from the command line |

### 11.2 Results

| Check | Result |
|---|---|
| Colours given a token | 867: 784 in `styles.css` and 83 in `acbs.css`. Unwrapping the tokens gives back the original files exactly, so look A is unchanged |
| Tokens used | 45 colour tokens, 2 font tokens, 12 chart tokens. All are defined for the Operator console |
| Backend | 669 passed, 1 skipped (4 new in `tests/api/test_phase33_look.py`) |
| Frontend | 118 passed (10 new in `Phase33.test.tsx`); `tsc` clean |
| Ruff, mypy | Clean on new and changed files |
| Browser (synthetic, ports 8010/5180) | **Console look checked on:** Fleet, Overview, GraphDB, WaitDB (Summary and Event waits), MemoryDB, StorageDB, SessionDB, ACBS EOD (Overview and an EOD run with its green and red rows), Admin (Portal look panel), License and Incidents.<br>**Chart colours:** `var()` resolves in the Recharts and SVG attributes; the grid is `#262c26` and the series take the console palette.<br>**Light look:** the same as before after switching back to Default |
| Launcher | `test_real_phase33\Verify_Phase33_Real.ps1` parses and `-CheckPrerequisites` passes. The full run was not done here because it stops ports 8000 and 5173 |

### 11.3 Open choices

- **Where the user's own choice is kept:** in the browser, not with the account. A later phase can store it per account.
- **Look names:** the two look names and the console palette are this phase's choices.
- **Sign-in page:** in the console it was not seen in the browser, because the synthetic check ran with sign-in off. It uses the same tokens.

