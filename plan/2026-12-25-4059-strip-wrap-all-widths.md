---
status: approved
approved_digest: 8d5347db7451cf32
spec_digest: 34dc9eecb15acd85
issue: 4059
spec: spec/2026-12-25-4059-strip-wrap-all-widths.md
tiers:
  1: "standard — one shared stylesheet rule that four portals copy, with a new regression check"
  2: "light — one sentence in the component guide"
reviewers:
  - agy (plan) # independent read of the CSS decision before approval
  - agy (diff) # every task gets a diff review, by a provider other than the implementer
files:
  - intent/2026-12-25-4059-strip-wrap-all-widths.md
  - spec/2026-12-25-4059-strip-wrap-all-widths.md
  - plan/2026-12-25-4059-strip-wrap-all-widths.md
  - shared/factory-ui/shell.css
  - shared/factory-ui/README.md
  - tests/test_check_factory_ui_drift.py
dependencies: []
---

# Plan: the pipeline strip wraps instead of scrolling the page

Factory hub, branch off `origin/main` for #4059. The pull request targets
`main`. Both steps are done by the manager session; no coders.

The outcomes O1 to O4 are in the intent and repeated under `## Done when`.

## Why

From 640 px up, `.f-strip` in `shared/factory-ui/shell.css` is a single row of
`flex: none` items with a fixed height and `overflow: visible`. When the stages
do not fit, the whole page scrolls sideways and buttons are off screen. #4001
added a wrap below 640 px only.

The issue is still true at 2b8c9b84, and is wider than it says. It measured
hand-written labels and found that 1280 px fits. With the labels the portals
use today and counts of three digits, the busy AIFactory strip needs 1333 px
and the busy TFactory strip 1294 px, so both also scroll at 1280 px.

## Design

Decided by the manager on the owner's pre-approval of 2026-12-23. This replaces
the earlier decision (#3876) that nothing changes from 640 px up.

- **Wrap at all widths.** `flex-wrap: wrap`, no fixed `height`, and
  `padding: var(--f-space-2) var(--f-space-4)` move into the base `.f-strip`
  rule. `min-height: 64px` stays. The strip rule leaves the 639 px media block;
  connectors stay hidden there.
- **Connectors get basis 0.** `flex: 1 1 0; max-width: 64px; min-width: 16px`.
  A strip then wraps only when the stages do not fit, not because of connector
  length. Where there is room they are 64 px, as before.
- **Rejected: raise the #4001 breakpoint to 1199 px.** The busy AIFactory and
  TFactory strips still scroll at 1200 and 1280 px, longer labels need 1918 px,
  and strips that fit between 640 and 1199 px lose their connectors.
- **Rejected: wrap with today's `flex: 0 1 64px` connectors.** Strips that fit
  today by shrinking connectors would wrap (long labels at 1200 px).
- **Rejected: `overflow-x: auto`.** It hides stages.
- No JavaScript, no new class. DOM and keyboard order are unchanged.
- **Accepted look.** A wrapped row can end with a connector. It reads as
  "continues below". At some widths a row also starts with one, so that stage
  is indented 72 px (connector and gap): portal labels, busy, at 863 to 886 px
  (AIFactory) and 848 to 871 px (TFactory); longer labels at more widths. The
  page never scrolls there. CSS cannot tell that a flex item starts or ends a row.

**Measured** in headless Chromium with `tokens.css` and `shell.css`, shell
markup copied by hand (not a portal page, fallback fonts), portal labels
(AIFactory, TFactory, CFactory) and a longer German set, counts and failure
pills of 128, idle and busy, light and dark, at 320, 390, 639, 640, 768, 900,
1024, 1137, 1199, 1200, 1280 and 1440 px:

- Before: the page scrolls at 640 px and up in seven of the eight cases
  (worst 1918 px). After: it never does.
- Dark matches light. The body below the strip starts where the strip ends.
- Every strip that fitted from 640 px up keeps its geometry within 1 px, except
  idle TFactory at 768 px, which ate into its right padding and now wraps.
- Wrapped heights from 640 px: 99 to 261 px (261 only for long labels, busy, 640 px).
- Nothing in the shell uses the 64 px height: the sidebar and page are a
  sibling row under the strip, and the sticky and fixed rules belong to the
  drawer and the command palette.

**Risk.** A tall strip leaves less height for the page on a short, narrow
window. That is preferred to hidden buttons.

**Not fixed here.** Below 640 px a single stage with its failure pill can be
wider than 320 px (page 334 to 358 px with portal labels, 514 px with long
labels also at 390 px). It is the same before and after. So the issue's
"from 320 px" is not fully met: the pull request says `Refs #4059`, not
`Closes`, and post-merge step 4 tracks the rest.

## Done when

| Outcome | Proven by | When |
|---|---|---|
| O1 no sideways scroll from the strip from 640 px up | step 1 test (wrap at every width), red before; measurement above | pre-merge |
| O2 a fitting strip looks the same | step 1 test (64 px minimum, connector basis); measurement above | pre-merge |
| O3 a removed or lowered rule fails | step 1 test | pre-merge |
| O4 portals carry the stylesheet | post-merge step 1 to 3 | post-merge |

## Steps

1. `shared/factory-ui/shell.css` and `tests/test_check_factory_ui_drift.py`.
   First replace `test_pipeline_strip_wraps_below_640px` (the last test in the
   file) with the test below and see it fail. Then:
   - `.f-strip` (line 526): `flex-wrap: wrap`; delete `height: 64px`;
     `padding: var(--f-space-2) var(--f-space-4)`.
   - `.f-strip__connector` (line 677): `flex: 1 1 0; min-width: 16px;
     max-width: 64px;` with the comment
     `/* Basis 0: the strip wraps only when stages do not fit, not for connector length. */`.
   - End of the last `@media (max-width: 639px)` block: delete the
     `.f-strip { ... }` line; keep `.f-strip__connector { display: none; }`.

   → verify by `pytest tests/test_check_factory_ui_drift.py`, all pass.
   Deps: none
   Traps: do not commit `graphify-out/`.
   Skills: none

   ```python
   def test_pipeline_strip_wraps_at_every_width() -> None:
       """An unwrapped strip scrolled the page sideways (Factory#3876, Factory#4059)."""
       raw = (_REPO_ROOT / "shared/factory-ui/shell.css").read_text(encoding="utf-8")
       css = re.sub(r"/\*.*?\*/", "", raw, flags=re.DOTALL)
       queries = set(re.findall(r"@media ([^{]+?)\s*\{", css))
       media = [block for query in queries for block in _media_blocks(css, query)]
       top = css
       for block in media:
           top = top.replace(block, "")
       strip = _declarations(top, ".f-strip")
       assert strip.get("flex-wrap") == "wrap"
       assert strip.get("min-height") == "64px"
       assert strip.get("padding") == "var(--f-space-2) var(--f-space-4)"
       assert strip.get("overflow") == "visible"
       # A capped height, a shorthand or a scroll would undo the wrap this test reads.
       capped = {"height", "max-height", "flex-flow", "overflow-x"}
       assert not capped & strip.keys()
       # No breakpoint may change where the strip wraps or how tall it may be.
       banned = capped | {"flex-wrap", "min-height", "padding", "padding-block", "overflow"}
       sized = {"flex", "flex-basis", "flex-grow", "flex-shrink", "min-width", "max-width"}
       for block in media:
           assert not banned & _declarations(block, ".f-strip").keys()
           assert not sized & _declarations(block, ".f-strip__connector").keys()
       # Basis 0 keeps a strip that fits on one row, as before the wrap.
       connector = _declarations(top, ".f-strip__connector")
       assert connector.get("flex") == "1 1 0"
       assert connector.get("min-width") == "16px"
       assert connector.get("max-width") == "64px"
       narrow = "\n".join(_media_blocks(css, "(max-width: 639px)"))
       assert _declarations(narrow, ".f-strip__connector").get("display") == "none"
   ```

2. `shared/factory-ui/README.md`, the `PipelineStrip.tsx` row (line 21): add
   "The strip wraps to more rows when its stages do not fit; do not add a
   horizontal scroll override." The repo keeps no changelog.
   → verify by `grep -c "do not add a horizontal scroll override" shared/factory-ui/README.md`, which prints 1.
   Deps: 1
   Traps: none
   Skills: none

## Post-merge

Each portal is its own pull request in its own repository. `HUB_PIN_SHA` is in
`.github/workflows/factory-ui-drift.yml`; set it to this merge commit on `main`.

1. AIFactory, PFactory, TFactory: bump the pin and copy `shell.css` to
   `apps/frontend-web/src/styles/shell.css`, byte for byte. Their pin on
   2026-12-25 (`46b35a7f`) means only this change arrives.
2. CFactory (pin `1e088147`): the same, and in the same pull request delete
   `.f-strip { max-width: 100%; overflow-x: auto; overflow-y: hidden; }` from
   `apps/frontend-web/src/index.css` (line 206). From 640 px up it then does
   nothing. Below 640 px it only matters for a stage wider than the screen,
   which CFactory's current labels are not: check a busy strip at 320 px in
   that pull request. Keep `.f-shell__content { min-width: 0; }`.
3. In each portal, run its frontend build and drift gate, then check one
   narrow window locally. No live portal is opened.
4. File a follow-up issue for a single stage wider than the screen below
   640 px, link it from #4059, and only then close #4059.

The portal pull requests target `dev`. Users see the fix only with each
portal's next release and deploy, which this plan does not cover.

RFactory copies `shell.css` but renders no strip; it can take it at its next
pin bump. Read every pin again before bumping: it may have moved.

## Tests

- `pytest tests/test_check_factory_ui_drift.py tests/test_check_banned_constructs.py tests/test_gate_honesty.py tests/test_pin_freshness.py`
  → all pass, 1 skipped (trial clone). On the old `shell.css` the new test
  fails with `assert None == 'wrap'`.
- `python3 scripts/check_factory_ui_drift.py --self-test` → `self-test OK`.
- CI: ruff ratchet and `ruff format --check scripts/ tests/`, `pytest tests/`,
  the artifact approval gate.

## Rollback

Revert the hub pull request. Portals stay on their pins until bumped; revert
their pull requests if already bumped. No data or configuration changes.

## Deviations

## Evidence

The approval digest of this repository covers this section and the review
triage, so the manager re-approves the plan after filling them in.

- 1 red: `pytest tests/test_check_factory_ui_drift.py` with the old shell.css → failed, `assert None == 'wrap'`
- 1: `pytest tests/test_check_factory_ui_drift.py` → passed; removing the connector min-width, or adding a media override of padding-block or flex-basis, each makes it fail
- 1: 47dfd352
- 2: `grep -c "do not add a horizontal scroll override" shared/factory-ui/README.md` → 1
- O1: `measure.py` in headless Chromium, 640 to 1440 px, light and dark, idle and busy → the old CSS makes the page wider than the window in 35 label, state and width cases, the new CSS in 0 (hand-copied markup and fallback fonts, no portal page)
- All: `pytest tests` → one failure, `tests/e2e/unit/test_acceptance.py::test_sandboxed_pytest_reports_real_starter_and_reference`, which also fails on `main` on this machine

## Review triage

- agy-plan r1: 3 findings
- agy-plan r1 F1 records after approval change the digest => rejected: the manager re-approves after recording, as on earlier hub tasks; now stated under Evidence
- agy-plan r1 F2 test misses connector min-width, longhands and padding-block => fixed (tests/test_check_factory_ui_drift.py)
- agy-plan r1 F3 step 2 check does not read the README => fixed (plan/2026-12-25-4059-strip-wrap-all-widths.md)
- agy-diff r1: 1 finding
- agy-diff r1 F1 the test would miss a later longhand in the same base rule or a compound selector => rejected: the stylesheet has only flat selectors, and removing or lowering the rule fails the test
