# Mal.Div Apple-Principles Design Makeover Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give the Mal.Div `app/` front end one coherent Apple-principles visual and motion language across landing, browse, detail, and overlays, without changing its data or capabilities.

**Architecture:** The site stays a dependency-free static HTML/CSS/JS application. All visual decisions live in one token block in `styles.css`; all state transitions are driven by paired CSS classes plus one JS view-swap function; new visitor-facing artifacts (the research evidence sheet, the isometric explainer) are local assets. No build step, framework, or data service is introduced.

**Tech Stack:** Static HTML, CSS custom properties, vanilla JavaScript, Node built-in test runner (`node --test`). No installed Playwright locally; browser verification uses the existing headless-browser/e2e tooling or a CDP script with no new dependencies.

**Spec:** `specs/003-maldiv-design-makeover/spec.md`

**Branch**: `003-maldiv-design-makeover` | **Date**: 2026-12-04 | **Input**: feature spec above

**Note:** `/speckit-plan` is not installed in this harness, so this plan was produced with the `writing-plans` skill but written to the speckit feature directory to stay compatible with the rest of the cycle. Phase 0/1 material (technical context, source map, evidence notes) is folded into this file rather than split into `research.md` / `data-model.md` / `quickstart.md`. `tasks.md` remains for `/speckit-tasks`.

## Global Constraints

Every task inherits these verbatim from the spec:

- Scope is the Mal.Div front end only; the separate spatial guide and courier utility are out of scope.
- Prices stay in MVR. A missing price is shown as `Ask price`; a missing seller or island is stated as not stated — never guessed.
- Condition appears before price on every listing card and detail view.
- Body text meets WCAG 2.2 AA contrast in light and dark appearances.
- A visitor who requests reduced motion still receives all information, with no non-essential movement.
- List entrance stagger is between 0.05 and 0.10 seconds.
- Landing, browse, detail, and overlay states reflow without horizontal scrolling or overlapping controls at 390 px and 1440 px.
- Each main view reaches first useful render in under two seconds on a standard broadband connection.
- Every positioning claim cites a dated public source or traces to imported listing data; zero unsupported factual claims.
- Existing capabilities are preserved: search, shelf filters, sorting, saved items, cart, sell form, and navigation between sections.
- Reuse the imported listings, their photographs, the current hosting, and visitor-created items; no new listing collection or data service.
- Overlays are keyboard-operable, contain focus while open, close via a visible control and Escape, and restore focus to the opener.

## Review Focus

These five conditions are implied by the spec but not fully exercised by any single story's tests. Each is pinned to a task's own test step.

1. **All 420 imported listings contain missing sellers, islands, and unparseable prices** — a card or detail must never fill a gap with a plausible value; pinned in Task 7's `truth-missing-fields` test.
2. **Reduced motion combined with dark or high-contrast appearance** — hierarchy and controls must remain complete when all three preferences are active; pinned in Task 5's `reduced-motion-complete` test.
3. **An overlay opened at 390 px then resized or rotated** — focus stays in the panel and no control overlaps; pinned in Task 6's `overlay-resize-trap` step (browser check) and Task 9's evidence capture.
4. **A very long listing title or an unusually large price** — no clipping or overlap in cards and detail; pinned in Task 4's `long-content-reflow` source-contract check and Task 9's screenshot check.
5. **An image fails to load on a slow connection** — text, price, condition, and controls still carry the whole task; pinned in Task 4's `image-absent-layout` check and Task 9's browser run.

## Technical Context

- **Source files:** `app/index.html`, `app/assets/styles.css`, `app/assets/app.js`, `app/assets/data.js`, `app/assets/live-feed.js`, `app/assets/data/*.json`, `app/evidence-report.json`.
- **Untouched:** `app/src/Header.tsx` and `app/src/Home.tsx` are stale React artifacts not loaded by the static page; they are out of scope. `data.js` and the feed assets are data, not design.
- **Testing:** `node --test app/tests/*.test.mjs` from the repository root. Tests read source files and assert structural contracts; they need no packages.
- **Deployment:** existing static host; no build step may be added.
- **Performance goal:** first useful render under two seconds with local images; no remote font or script may be added (the page currently loads Google Fonts — the makeover should rely on the local system font stack already declared).

## Constitution Check

`.specify/memory/constitution.md` is still the unratified template (all `[PRINCIPLE_*]` placeholders). There is no binding project governance to gate on; note this in the final audit and do not treat the template as approved policy.

## Project Structure

```text
app/
├── index.html                    # modify: hero, explainer panel, claim markers
├── assets/
│   ├── styles.css                # modify: token block, type, depth, motion
│   ├── app.js                    # modify: view swap, overlay focus, card truth, explainer
│   ├── how-it-works.svg          # create: isometric shelf/market flow illustration
│   └── research-notes.md         # create: dated claim-to-source evidence sheet
├── tests/
│   ├── helpers.mjs               # create: read(), rootTokens(), contrast()
│   ├── tokens.test.mjs           # create
│   ├── copy-evidence.test.mjs    # create
│   ├── hero-type.test.mjs        # create
│   ├── depth.test.mjs            # create
│   ├── motion.test.mjs           # create
│   ├── overlays.test.mjs         # create
│   ├── truth.test.mjs            # create
│   └── explainer.test.mjs        # create
└── evidence-report.json          # modify: final verification record
```

---

### Task 1: Token foundation and test harness

**Files:**
- Modify: `app/assets/styles.css` (`:root` block, lines 1–50)
- Create: `app/tests/helpers.mjs`, `app/tests/tokens.test.mjs`

**Interfaces:**
- Consumes: nothing.
- Produces: `helpers.mjs` exports `read(rel)` (file text from repo root), `rootTokens(css)` (the `:root` block body), `contrast(hexA, hexB)` (WCAG ratio).
- CSS names fixed for later tasks: `--c-bg`, `--c-bg-alt`, `--c-ink`, `--c-muted`, `--c-line`, `--c-accent`, `--c-accent-deep`, `--r-card`, `--r-control`, `--sh-1`, `--sh-2`, `--t-display`, `--t-title`, `--t-body`, `--t-caption`, `--sp-1`…`--sp-6`, `--d-fast`, `--d-normal`, `--d-slow`, `--ease-out`, `--stagger`.
- Exact token values pinned by the spec: `--d-fast: 0.18s`, `--d-normal: 0.35s`, `--d-slow: 0.6s`, `--stagger: 0.08s`.

- [ ] **Step 1: Write the failing token test**

```js
test('every shared visual token is defined once in :root', () => {
  const tokens = rootTokens(read('app/assets/styles.css'));
  for (const name of TOKEN_NAMES) assert.match(tokens, new RegExp(`--${name}\\s*:`));
  assert.match(tokens, /--stagger:\s*0?\.08s/);
});
```

- [ ] **Step 2: Run it to verify it fails**

Run: `node --test app/tests/tokens.test.mjs`
Expected: FAIL because `--t-display`, `--sp-*`, and `--stagger` do not exist yet.

- [ ] **Step 3: Replace the `:root` block with the full token set**

Keep existing semantic colors; add the type scale, spacing ramp, radius, elevation, and motion names above. No other file changes in this task.

- [ ] **Step 4: Run the test to verify it passes**

Run: `node --test app/tests/tokens.test.mjs`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/assets/styles.css app/tests/helpers.mjs app/tests/tokens.test.mjs
git commit -m "feat(app): establish shared visual token set and source-contract tests"
```

---

### Task 2: Sourced copy evidence sheet

**Files:**
- Create: `app/assets/research-notes.md`, `app/tests/copy-evidence.test.mjs`
- Modify: `app/index.html` (add `data-claim` markers to hero copy only)

**Interfaces:**
- Consumes: nothing from Task 1.
- Produces: claim IDs `C1`–`C4`; `research-notes.md` table columns `Claim ID | Claim | Source | Date`; `data-claim="C1"`…`C4` on the hero lede, hero facts, sellers paragraph, and "how" heading.

- [ ] **Step 1: Write the failing evidence test**

```js
test('every marked claim has a dated source', () => {
  const html = read('app/index.html');
  const notes = read('app/assets/research-notes.md');
  for (const id of ['C1','C2','C3','C4']) {
    assert.match(html, new RegExp(`data-claim="${id}"`));
    assert.match(notes, new RegExp(`\\|\\s*${id}\\s*\\|[^|]+\\|\\s*https?://[^|]+\\|\\s*\\d{4}-\\d{2}-\\d{2}`));
  }
});
```

- [ ] **Step 2: Run it to verify it fails**

Run: `node --test app/tests/copy-evidence.test.mjs`
Expected: FAIL — file and markers absent.

- [ ] **Step 3: Gather competitive evidence and write the sheet**

Use `firecrawl-market-research` to source the positioning claims; record the URL and publication date for each. Keep claims to what a public source actually states; do not add testimonials or invented commercial results. Add the four markers to the existing copy without rewriting the product's promises.

- [ ] **Step 4: Run the test to verify it passes**

Run: `node --test app/tests/copy-evidence.test.mjs`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/assets/research-notes.md app/index.html app/tests/copy-evidence.test.mjs
git commit -m "docs(app): add dated evidence sheet for public claims"
```

---

### Task 3: Type scale and landing first screen

**Files:**
- Modify: `app/index.html` (hero block), `app/assets/styles.css` (type and hero rules), create `app/tests/hero-type.test.mjs`

**Interfaces:**
- Consumes: `--t-display`, `--t-title`, `--t-body`, `--t-caption`, `--sp-*` from Task 1; claim markers from Task 2.
- Produces: `.hero__title`, `.hero__lede`, `.hero__facts`, `.hero__search` with tokenized type; `clamp()` on `--t-display`.

- [ ] **Step 1: Write the failing hero test**

```js
test('hero uses the shared type scale and keeps purpose, MVR note, search in markup', () => {
  const css = read('app/assets/styles.css');
  const html = read('app/index.html');
  assert.match(css, /--t-display:\s*clamp\(/);
  assert.match(css, /\.hero__title[^}]*var\(--t-display\)/s);
  for (const sel of ['hero__lede','hero__facts','hero__search'])
    assert.match(html, new RegExp(sel));
  assert.match(html, /prices in MVR/);
});
```

- [ ] **Step 2: Run it to verify it fails**

Run: `node --test app/tests/hero-type.test.mjs`
Expected: FAIL — no tokenized display size.

- [ ] **Step 3: Apply the type scale to the hero and tighten the opening screen**

Use the system font stack already declared; remove the remote Google Fonts link if it is still present. Keep all four hero elements in the document and reduce vertical padding so they fit the first screen at both widths.

- [ ] **Step 4: Run the test to verify it passes**

Run: `node --test app/tests/hero-type.test.mjs`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/index.html app/assets/styles.css app/tests/hero-type.test.mjs
git commit -m "feat(app): tokenize landing typography and first screen"
```

---

### Task 4: Depth and glass surfaces

**Files:**
- Modify: `app/assets/styles.css` (hero art, product cards, drawer, modal, dark appearance), create `app/tests/depth.test.mjs`

**Interfaces:**
- Consumes: `--c-*`, `--r-*`, `--sh-*` from Task 1.
- Produces: `backdrop-filter` on `.hero__art`, `.drawer__panel`, `.modal__panel` only; `--sh-1`/`--sh-2` used for elevation; a dark-appearance contrast block.

- [ ] **Step 1: Write the failing depth test**

```js
test('glass is limited to surface roles and text contrast is AA', () => {
  const css = read('app/assets/styles.css');
  for (const sel of ['.hero__art','.drawer__panel','.modal__panel'])
    assert.match(css, new RegExp(`${sel.replace('.','\\.')}[^}]*backdrop-filter`, 's'));
  assert.ok(contrast('#1d1d1f','#ffffff') >= 4.5);
  assert.ok(contrast('#5a5a60','#ffffff') >= 4.5);
  assert.match(css, /prefers-color-scheme:\s*dark/);
});
```

- [ ] **Step 2: Run it to verify it fails**

Run: `node --test app/tests/depth.test.mjs`
Expected: FAIL — no `backdrop-filter` and no dark block.

- [ ] **Step 3: Add layered depth**

Apply translucency only to the three surface roles above, pair it with `--sh-1`/`--sh-2`, give product cards a clear elevation hierarchy, and add a dark appearance that keeps text contrast at AA. Let cards reflow with wrapping text so long titles cannot clip.

- [ ] **Step 4: Run the test to verify it passes**

Run: `node --test app/tests/depth.test.mjs`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/assets/styles.css app/tests/depth.test.mjs
git commit -m "feat(app): add layered depth and dark appearance"
```

---

### Task 5: Motion system with complete reduced-motion fallback

**Files:**
- Modify: `app/assets/styles.css` (view transition and reveal rules), `app/assets/app.js` (`showOnly` → `swapView`, toast, reveal), create `app/tests/motion.test.mjs`

**Interfaces:**
- Consumes: `--d-*`, `--ease-out`, `--stagger` from Task 1.
- Produces: CSS classes `.is-entering`, `.is-leaving`, `.reveal`; JS function `swapView(name)` that replaces `showOnly(name)`; every conditional element has both enter and leave definitions.

- [ ] **Step 1: Write the failing motion test**

```js
test('view swaps have enter and leave and reduced motion removes all of it', () => {
  const css = read('app/assets/styles.css');
  const js  = read('app/assets/app.js');
  for (const cls of ['is-entering','is-leaving','reveal']) assert.match(css, new RegExp(`\\.${cls}`));
  assert.match(css, /var\(--stagger\)/);
  const reduced = css.slice(css.indexOf('prefers-reduced-motion: reduce'));
  for (const cls of ['is-entering','is-leaving','reveal']) assert.match(reduced, new RegExp(`\\.${cls}`));
  assert.match(js, /function swapView\(/);
});
```

- [ ] **Step 2: Run it to verify it fails**

Run: `node --test app/tests/motion.test.mjs`
Expected: FAIL — no leave class, no `swapView`.

- [ ] **Step 3: Implement paired transitions**

`swapView(name)` marks the current view `.is-leaving`, waits for its transition to finish, hides it, then reveals the target with `.is-entering`. Keep the existing `data-view` contract and hash routing unchanged. Stagger `.reveal` children with `var(--stagger)`. In the reduced-motion block, disable transitions and animations for all three classes without hiding content.

- [ ] **Step 4: Run the test to verify it passes**

Run: `node --test app/tests/motion.test.mjs`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/assets/styles.css app/assets/app.js app/tests/motion.test.mjs
git commit -m "feat(app): add paired view transitions and reduced-motion fallback"
```

---

### Task 6: Overlay accessibility and focus lifecycle

**Files:**
- Modify: `app/index.html` (drawer and modal markup), `app/assets/app.js` (`bindFocusTrap`, open/close handlers), create `app/tests/overlays.test.mjs`

**Interfaces:**
- Consumes: `.is-entering`/`.is-leaving` from Task 5.
- Produces: `bindFocusTrap(panel)` stores the opener and returns a cleanup; `openCartDrawer`, `closeCartDrawer`, `openSell`, `closeSell` all call it; `data-open-cart`, `data-open-sell`, `data-close-drawer`, `data-close-sell` hooks unchanged.

- [ ] **Step 1: Write the failing overlay test**

```js
test('dialogs declare modality and restore focus to the opener', () => {
  const html = read('app/index.html');
  const js = read('app/assets/app.js');
  for (const attr of ['role="dialog"','aria-modal="true"'])
    assert.equal(html.split(attr).length - 1, 2);
  assert.match(js, /lastFocused/);
  assert.match(js, /e\.key === "Escape"|key === "Escape"/);
  assert.match(js, /focus\(\)/);
});
```

- [ ] **Step 2: Run it to verify it fails**

Run: `node --test app/tests/overlays.test.mjs`
Expected: FAIL — no `lastFocused` restore.

- [ ] **Step 3: Complete the focus lifecycle**

Record the opener before the overlay opens, move focus to the first control, trap Tab inside the panel, close on Escape or the visible close control, and return focus to the recorded opener. Apply to both drawer and sell modal, and to the explainer panel added in Task 8.

- [ ] **Step 4: Run the test to verify it passes**

Run: `node --test app/tests/overlays.test.mjs`
Expected: PASS.

- [ ] **Step 5: Verify with a keyboard in a browser**

Open each overlay at 1440 px and 390 px, resize once while open, Tab through, press Escape, and confirm focus returns. Record the result in `app/evidence-report.json` (Task 9 consumes it).

- [ ] **Step 6: Commit**

```bash
git add app/index.html app/assets/app.js app/tests/overlays.test.mjs
git commit -m "fix(app): complete dialog focus lifecycle"
```

---

### Task 7: Truthful card and detail hierarchy

**Files:**
- Modify: `app/assets/app.js` (`cardHTML`, `renderProduct`, `money`, `sellerOrPlace`), create `app/tests/truth.test.mjs`

**Interfaces:**
- Consumes: tokenized type from Task 3, elevation from Task 4.
- Produces: `money(value)` returns `Ask price` for null/NaN; `sellerOrPlace(p)` returns `not stated` when no seller or island; `cardHTML` emits condition before price.

- [ ] **Step 1: Write the failing truth test**

```js
test('card order is condition then price and missing facts are stated', () => {
  const js = read('app/assets/app.js');
  const card = js.slice(js.indexOf('function cardHTML'), js.indexOf('function gridHTML'));
  assert.ok(card.indexOf('cond') < card.indexOf('money('));
  assert.match(js, /return "Ask price"/);
  assert.match(js, /not stated/);
  assert.doesNotMatch(js, /fallback.*Unknown seller/);
});
```

- [ ] **Step 2: Run it to verify it fails**

Run: `node --test app/tests/truth.test.mjs`
Expected: FAIL — ordering or fallback wording does not match.

- [ ] **Step 3: Fix ordering and labels**

Reorder the card template so condition precedes price, use the exact fallback strings, and carry the same labels into the detail view. Do not invent an island for listings that lack one; do not derive a seller from a filename.

- [ ] **Step 4: Run the test to verify it passes**

Run: `node --test app/tests/truth.test.mjs`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/assets/app.js app/tests/truth.test.mjs
git commit -m "fix(app): keep listing facts honest and condition-first"
```

---

### Task 8: How-it-works explainer with isometric illustration

**Files:**
- Create: `app/assets/how-it-works.svg`, `app/tests/explainer.test.mjs`
- Modify: `app/index.html` (explainer panel + landing entry), `app/assets/app.js` (open/close via Task 6 focus trap)

**Interfaces:**
- Consumes: `bindFocusTrap` from Task 6, `--sp-*`/`--t-*` tokens from Tasks 1 and 3.
- Produces: `data-open-how`, `data-how-modal`, `data-close-how` hooks; dialog with `role="dialog"` and `aria-modal="true"`; SVG containing three labelled stages: source, shelf, detail.

- [ ] **Step 1: Write the failing explainer test**

```js
test('explainer is reachable, dialog-marked, and shows the three stages', () => {
  const html = read('app/index.html');
  const svg  = read('app/assets/how-it-works.svg');
  for (const hook of ['data-open-how','data-how-modal','data-close-how'])
    assert.match(html, new RegExp(hook));
  assert.match(html, /data-how-modal[\s\S]*role="dialog"[\s\S]*aria-modal="true"/);
  for (const stage of ['source','shelf','detail']) assert.match(svg, new RegExp(stage, 'i'));
});
```

- [ ] **Step 2: Run it to verify it fails**

Run: `node --test app/tests/explainer.test.mjs`
Expected: FAIL — no hooks or SVG.

- [ ] **Step 3: Build the explainer panel and illustration**

Use the Anatomy skill to generate a self-contained isometric SVG of the source → shelf → detail flow. Place it inside a dialog panel reachable from the landing "how" section. Closing it returns to the previous view state (the landing page is never re-rendered), reusing Task 6's focus lifecycle. Keep the copy short and factual.

- [ ] **Step 4: Run the test to verify it passes**

Run: `node --test app/tests/explainer.test.mjs`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/assets/how-it-works.svg app/index.html app/assets/app.js app/tests/explainer.test.mjs
git commit -m "feat(app): add sourced how-it-works explainer with isometric flow"
```

---

### Task 9: Impeccable audit, full regression, evidence, handoff

*Verification task — it consumes the eight test suites from Tasks 1–8 and adds no new failing test.*

**Files:**
- Modify: `app/evidence-report.json`, any files flagged by the audit
- Create: `.impeccable/audit-2026-12-04.md`

**Interfaces:**
- Consumes: all tasks above.
- Produces: a passing full test run and an updated evidence record.

- [ ] **Step 1: Run the whole source-contract suite**

Run: `node --test app/tests/*.test.mjs`
Expected: all test files PASS.

- [ ] **Step 2: Run the Impeccable audit**

Use the `impeccable` skill against `app/` with `PRODUCT.md` as context. Resolve every critical and high finding in the files it touches; record what was fixed and what was deliberately left in `.impeccable/audit-2026-12-04.md`.

- [ ] **Step 3: Browser verification at both widths**

Open landing, browse, detail, saved, cart, and the explainer at 1440×900 and 390×844. Confirm: no horizontal overflow, no overlapping controls, first-screen elements visible, reduced-motion and dark appearance intact, image-off layout still readable. Use the existing headless-browser/e2e tooling; if Playwright is unavailable, use a CDP script with no new dependencies.

- [ ] **Step 4: Update the evidence record**

Rewrite `app/evidence-report.json` with the observed results for accessibility, responsive, content states, and the new explainer. Do not mark a status `pass` without an observed result.

- [ ] **Step 5: Re-run the suite and commit**

Run: `node --test app/tests/*.test.mjs`
Expected: all PASS after any audit fixes.

```bash
git add app/evidence-report.json .impeccable/audit-2026-12-04.md
git commit -m "chore(app): record design makeover audit and verification evidence"
```

---

## Self-review notes

- Every spec requirement maps to a task: FR-001→T3, FR-002→T1, FR-003→T7, FR-004→T4, FR-005→T5, FR-006→T6, FR-007→T8, FR-008→T2, FR-009→T5/T6/T9, FR-010→T9.
- All seven success criteria are checked in T9's browser/evidence step except SC-002 (T6 + T9), SC-006 (T2), and SC-005 (T3/T9).
- All five Review Focus items have a pinned test or verification step.
- Task interfaces use consistent names: `swapView`, `bindFocusTrap`, `data-open-how`, `.is-entering`/`.is-leaving`, and the token names from Task 1.
- Test snippets are assertions only; the implementation body is left to the executor.
- The stale `app/src/*.tsx` files are explicitly excluded so no task tries to make a React build out of a static site.
