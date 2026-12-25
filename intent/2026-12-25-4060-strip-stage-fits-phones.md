---
status: approved
approved_digest: 3fde08069a15954c
issue: 4060
---

# Intent: one pipeline stage must fit a small phone

## Problem

Below 640 px the pipeline strip wraps between stages, but one stage with its
failure pill cannot wrap or shrink. On a 320 px screen a busy AIFactory,
TFactory or PFactory strip, or long translated labels, make the whole page
scroll sideways (up to 560 px wide with long labels).

## Proposed outcome

- **O1.** On a 320 px screen no stage makes the page scroll sideways. Names, counts and failure pills stay fully shown, buttons stay reachable by keyboard and are not lower than before.
- **O2.** From 640 px up the strip looks the same.
- **O3.** Removing the phone rules fails CI.
- **O4.** The four portals that show the strip carry the new stylesheet.

## Affected

`shared/factory-ui/shell.css` and its copies in AIFactory, PFactory, TFactory
and CFactory. RFactory copies the file too but renders no strip.

## Constraints

CSS only: no JavaScript, no new class, no dependency. No live portal.

## Open questions

None. This file exists because this repository's approval check requires a
spec, and a spec an intent, for every plan.
