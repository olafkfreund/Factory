---
status: approved
approved_digest: 5a95e012de4cfd38
spec_digest: 0f889fc06fd0f0a6
issue: 4060
spec: spec/2026-12-25-4060-strip-stage-fits-phones.md
tiers:
  1: "standard — one shared stylesheet that four portals copy, with a new regression check"
  2: "light — one sentence in the component guide"
reviewers:
  - agy (plan) # independent read of the CSS decision before approval
  - agy (diff) # every task gets a diff review, by a provider other than the implementer
files:
  - intent/2026-12-25-4060-strip-stage-fits-phones.md
  - spec/2026-12-25-4060-strip-stage-fits-phones.md
  - plan/2026-12-25-4060-strip-stage-fits-phones.md
  - shared/factory-ui/shell.css
  - shared/factory-ui/README.md
  - tests/test_check_factory_ui_drift.py
dependencies: []
---

# Plan: one pipeline stage wraps on a phone

Factory hub, branch off `origin/main` for #4060. The pull request targets
`main`. Both steps are done by the manager session; no coders.

The #4059 fix is on `main` (a5622779, PR #4061). It changed the same rules, the
same README row and the same test file, so **rebase this branch onto a5622779 or
later before step 1**.

## Why

Below 640 px `.f-strip` wraps between stages, but `.f-strip__item` is
`flex: none`, so one stage with its failure pill cannot be narrower than its
longest text plus the pill. The issue is still true at 2b8c9b84 with #4059
applied: at 320 px (305 usable) the page is 443 px wide with AIFactory's labels,
350 px with TFactory's, 342 px with PFactory's and up to 560 px with long German
labels. AIFactory also overflows at 390 px.

## Design

Decided by the manager on the owner's pre-approval of 2026-12-23. In the
`@media (max-width: 639px)` block:

- `.f-strip__item { flex: 0 1 auto; flex-wrap: wrap; row-gap: var(--f-space-1); }`.
  The failure pill drops to a second line when the stage is wider than the
  strip, closer to its own stage than to the next one.
- `.f-strip__label, .f-strip__service { overflow-wrap: anywhere; }`. Names wrap
  at spaces; only a word wider than the space beside the count ring breaks.
- Full names stay visible, so no ellipsis, `title`, JavaScript or new class.
  DOM and keyboard order are unchanged.
- Rejected: ellipsis (hides the name); shrinking the stage button beside the
  pill (splits words in long labels); `overflow-x: auto` (hides the pill).

**Measured** in headless Chromium with `tokens.css` and `shell.css`, shell
markup copied by hand (not a portal page, fallback fonts). Labels: AIFactory
(with "· Active" and "Failed (128)"), TFactory, PFactory, CFactory, long German,
and one very long unbroken word; whole strips and single stages; idle and busy;
320, 390, 639, 640 and 1280 px; 250 cases, light theme.

- Old CSS: 33 cases overflow. New CSS: 0, and no element's content is clipped.
- No button is lower than before (lowest is 24 px, as before).
- 35 cases change geometry, none at 640 px or wider. Two of them did not scroll
  the page before: a stage spilled into the strip padding and now wraps.
- Words split only in the artificial one-word labels.

## Steps

1. Tests first, then the rules. Deps: none. Skills: none.
   Append to `tests/test_check_factory_ui_drift.py` (helpers `_media_blocks`
   and `_declarations` already exist there; `_declarations` needs the grouped
   selector written exactly as in the CSS):

   ```python
   def test_pipeline_strip_stage_fits_a_phone() -> None:
       """One stage with its failure pill was wider than a 320px screen (Factory#4060)."""
       raw = (_REPO_ROOT / "shared/factory-ui/shell.css").read_text(encoding="utf-8")
       css = re.sub(r"/\*.*?\*/", "", raw, flags=re.DOTALL)
       narrow = "\n".join(_media_blocks(css, "(max-width: 639px)"))
       item = _declarations(narrow, ".f-strip__item")
       assert item.get("flex") == "0 1 auto"
       assert item.get("flex-wrap") == "wrap"
       assert item.get("row-gap") == "var(--f-space-1)"
       assert not {"flex-flow", "flex-shrink", "gap"} & item.keys()
       # Same specificity as the base `flex: none`, so source order decides.
       assert _declarations(css, ".f-strip__item").get("flex") == "0 1 auto"
       names = _declarations(narrow, ".f-strip__label, .f-strip__service")
       assert names.get("overflow-wrap") == "anywhere"
       # The phone rules exist once, inside the block: nothing changes from 640px up.
       for rule in ("flex-wrap: wrap; row-gap: var(--f-space-1)", "overflow-wrap: anywhere"):
           assert css.count(rule) == narrow.count(rule) == 1
   ```

   See it fail (`assert None == '0 1 auto'`). Then in
   `shared/factory-ui/shell.css`, at the end of the 639 px block, after
   `.f-strip__connector { display: none; }`, add:

   ```css
   /* A stage wider than a phone wraps: the failure pill drops below, then long names break. */
   .f-strip__item { flex: 0 1 auto; flex-wrap: wrap; row-gap: var(--f-space-1); }
   .f-strip__label, .f-strip__service { overflow-wrap: anywhere; }
   ```

   → verify by `pytest tests/test_check_factory_ui_drift.py`: all pass.
2. In `shared/factory-ui/README.md`, `PipelineStrip.tsx` row, after "do not add
   a horizontal scroll override." add: "Below 640 px a stage wider than the
   screen moves its failure pill to a second line and wraps long names."
   Deps: 1. Skills: none.
   → verify by `grep -c "moves its failure pill" shared/factory-ui/README.md`, which prints 1.

## Done when

| Outcome | Proven by | When |
|---|---|---|
| O1 No sideways scroll at 320 px from a stage | the measurement described under Tests, repeated on the branch and recorded in Evidence | pre-merge |
| O2 No change from 640 px up | the same measurement: equal geometry at 640 and 1280 px | pre-merge |
| O3 Removing the rules fails CI | the new test, red on the old stylesheet | pre-merge |
| O4 Portals carry the stylesheet | `check_factory_ui_drift.py` in each of AIFactory, PFactory, TFactory and CFactory after its bump, and CFactory no longer overrides `.f-strip` (the drift check cannot see that) | post-merge |

## Tests

- `pytest tests/test_check_factory_ui_drift.py tests/test_check_banned_constructs.py tests/test_gate_honesty.py tests/test_pin_freshness.py`
- `python3 scripts/check_factory_ui_drift.py --self-test`
- CI: `ruff format --check` and the ruff ratchet, `pytest tests/`, the artifact
  approval gate.

Measurement for O1 and O2 (repeat it on the branch before the pull request):

- A page per case with `tokens.css` + `shell.css` inlined and the shell markup
  (`.f-shell`, `.f-topbar`, `.f-strip` with `.f-strip__item`, node, ring, meta,
  label, service, fail pill and clear button, `.f-side`, `.f-page`), in an
  iframe of 320, 390, 639, 640 and 1280 px, idle and busy, light theme,
  headless Chromium.
- Labels: each portal's real ones, long German ones and one unbroken word, as
  whole strips and as single stages.
- Pass: no case where `scrollWidth` exceeds the width, a button ends off screen
  or content is clipped; no button lower than before; equal geometry from
  640 px up.

## Post-merge

The hub pull request says `Refs #4060`, not `Closes`: O4 is still open then.
Each portal is its own pull request in its own repository, targeting `dev`. One
refresh can carry this change and #4059's. `HUB_PIN_SHA` is in
`.github/workflows/factory-ui-drift.yml`; read it again before bumping.

1. AIFactory, PFactory, TFactory and CFactory: set `HUB_PIN_SHA` to this merge
   commit on `main` and copy `shell.css` to
   `apps/frontend-web/src/styles/shell.css`, byte for byte.
2. CFactory, in the same pull request, unless the #4059 refresh already did:
   delete `.f-strip { max-width: 100%; overflow-x: auto; overflow-y: hidden; }`
   from `apps/frontend-web/src/index.css` (line 206 on `dev` at planning time).
   Keep `.f-shell__content { min-width: 0; }`.
3. In each portal, run its frontend build and drift gate, then check a busy
   strip at 320 px in a local window. No live portal is opened.
4. Close #4060 after the four portal pull requests are merged. This issue also
   is the follow-up that post-merge step 4 of the #4059 plan asks for: link it
   from #4059.

Users see the fix only with each portal's next release and deploy, which this
plan does not cover. RFactory copies `shell.css` but renders no strip; it can
take it at its next pin bump.

## Rollback

Revert the hub pull request. Portals stay on their pins until bumped; revert
their pull requests if already bumped. No data or configuration changes.

## Deviations

## Evidence

Measured on the branch, against main a5622779:

- 1 red: the new test with the old shell.css fails, `assert None == '0 1 auto'`
- 1: `pytest` on the four Tests files → 107 passed, 1 skipped; `--self-test` → OK
- 2: `grep -c "moves its failure pill" shared/factory-ui/README.md` → 1
- O1, O2: 250 cases: old CSS 33 overflow, new 0; 35 change geometry against the old CSS, none at 640 px or wider; no button lower
- Failure pill length at 320 px (AIFactory stages): 34 characters fit, 37 overflow

## Review triage

- agy-plan r1: 2 findings
- agy-plan r1 F1 editing Evidence after approval breaks the digest => rejected: known in this repository; the plan is approved again after the records are filled in, as for #4059
- agy-plan r1 F2 the test does not guard flex-flow or gap shorthands => fixed (tests/test_check_factory_ui_drift.py)
- agy-diff r1: 4 findings
- agy-diff r1 F1 [blocker] code was committed while the documents were still drafts => fixed (plan/2026-12-25-4060-strip-stage-fits-phones.md)
- agy-diff r1 F2 no evidence for step 2, and the digest claim => fixed (plan/2026-12-25-4060-strip-stage-fits-phones.md)
- agy-diff r1 F3 a flex-shrink, a later rule or a copy at top level would pass => fixed (tests/test_check_factory_ui_drift.py)
- agy-diff r1 F4 the plan's test text is behind the test => fixed (plan/2026-12-25-4060-strip-stage-fits-phones.md)
