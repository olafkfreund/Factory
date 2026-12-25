---
status: approved
approved_digest: 233f3f8616e9812f
issue: 4059
---

# Intent: the pipeline strip must not scroll the page

## Problem

From 640 px up the shared pipeline strip is a single row with a fixed height.
When its stages do not fit, the whole page scrolls sideways and buttons are off
screen. With today's portal labels and counts of three digits the busy strip
needs up to 1333 px, so it also happens at 1280 px.

## Proposed outcome

- **O1.** From 640 px up, the strip never makes the page scroll sideways, idle or busy.
- **O2.** A strip that fitted on one row looks the same: 64 px high, same positions.
- **O3.** A removed or lowered wrap rule fails CI.
- **O4.** The four portals that show the strip carry the new stylesheet.

## Affected

`shared/factory-ui/shell.css` and its copies in AIFactory, PFactory, TFactory
and CFactory.

## Constraints

CSS only: no JavaScript, no new class, no dependency. No stage is hidden or
shrunk. Keyboard order stays.

## Open questions

None. This file exists because this repository's approval check requires a
spec, and a spec an intent, for every plan.
