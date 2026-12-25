---
status: approved
approved_digest: 0f889fc06fd0f0a6
intent_digest: 3fde08069a15954c
issue: 4060
intent: intent/2026-12-25-4060-strip-stage-fits-phones.md
---

# Spec: one pipeline stage wraps on a phone

## Design

Decided by the manager on the owner's pre-approval of 2026-12-23.

In the existing `@media (max-width: 639px)` block of
`shared/factory-ui/shell.css`:

- `.f-strip__item` gets `flex: 0 1 auto; flex-wrap: wrap`. A stage may shrink
  to the screen, and its failure pill then moves to a second line.
  `row-gap: var(--f-space-1)` keeps that pill nearer its own stage.
- `.f-strip__label` and `.f-strip__service` get `overflow-wrap: anywhere`.
  Names wrap at spaces; a word wider than the space beside the count ring breaks.

The full name stays on screen, so no tooltip, title or DOM change is needed.

## Alternatives rejected

- Ellipsis: hides part of the name, and showing it again needs a `title` in
  `PipelineStrip.tsx`, which touch and keyboard users cannot open.
- No `flex-wrap` on the item (shrink the stage button beside the pill): also
  fits, but splits words inside the long German labels at 320 and 390 px.
- No `overflow-wrap`: a single long word still makes the page 394 px wide.
- `overflow-x: auto`: hides the pill off screen.

## Risks

A stage that used to spill into the strip's 16 px side padding, without
scrolling the page, now wraps and is taller. The strip then takes more height
on a phone. Both accepted.

CFactory adds its own `.f-strip` horizontal scroll rule in `index.css`, against
the shared README. It does not undo this fix, but CFactory's strip is not the
shared behaviour until that rule is deleted in its refresh.

The failure pill itself does not wrap. A failure label of about 37 characters
would still overflow at 320 px (34 fit). No shipped locale (en, fr, pt-BR) is
near that; the long German labels tested are longer than any shipped one.

## Verification

- O1, O2: headless Chromium measurement, recorded in the plan.
- O3: a new test in `tests/test_check_factory_ui_drift.py`.
- O4: per portal pull request after the hub merge.
