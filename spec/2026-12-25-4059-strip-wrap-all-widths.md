---
status: approved
approved_digest: 34dc9eecb15acd85
intent_digest: 233f3f8616e9812f
issue: 4059
intent: intent/2026-12-25-4059-strip-wrap-all-widths.md
---

# Spec: the pipeline strip wraps at every width

## Design

Decided by the manager on the owner's pre-approval of 2026-12-23. This replaces
the earlier decision (#3876) that nothing changes from 640 px up.

The base `.f-strip` rule gets `flex-wrap: wrap`, loses `height: 64px` (keeps
`min-height`) and gets `padding: var(--f-space-2) var(--f-space-4)`.
`.f-strip__connector` becomes `flex: 1 1 0; max-width: 64px`, so a strip wraps
only when its stages do not fit. The strip rule in the 639 px media block goes;
connectors stay hidden below 640 px.

## Alternatives rejected

- Raise the #4001 breakpoint to 1199 px: busy portal strips still scroll at
  1200 and 1280 px, and fitting strips below it lose their connectors.
- Wrap with today's connector basis: strips that fit today would wrap.
- `overflow-x: auto`: hides stages.

## Risks

A wrapped row can end with a connector, and at some widths start with one, which
indents that stage. A tall strip leaves less page height on a short, narrow
window. All accepted. Below 640 px a single stage wider than the screen still
scrolls the page; that goes to a follow-up issue.

## Verification

- O1, O2: headless Chromium measurement, recorded in the plan.
- O3: the strip test in `tests/test_check_factory_ui_drift.py`.
- O4: per portal pull request after the hub merge.
