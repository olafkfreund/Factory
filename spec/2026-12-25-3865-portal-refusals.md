---
status: draft
issue: 3865
intent: intent/2026-12-25-3865-portal-refusals.md
---

# Spec: read what a 200 reply says was started

## Design

All changes are in `shared/factory-cli/factory_cli/actions.py`, which both the
CLI and the MCP tools call, so the two cannot differ. `_vendor` is not touched.

Decided by the manager on the owner's pre-approval of 2026-12-23:

1. `approve af:` exits 3 when `autoRestarted` is false, `delegated` is not true
   and `status` is not `queued`, or when `delegated` is true and
   `copilotAssigned` is false. The portal's message is in the no-build output,
   and both outputs say not to approve again. Exit 3, not 1, because the
   approval itself was recorded.
2. `retry` applies the existing `af:` rule to `tf:` too, treats
   `newStatus: queued` as `ok`, and adds `autoRestartError` when the portal
   gives one. It also exits 3 when `reviewReason` is set and `newStatus` is not
   `queued` or `in_progress`: a queue drain already failed the parked restart.
3. `card run` with `stage.ok` false exits 1. It exits 3 when the upstream may
   have acted: the stage's HTTP status is 5xx, the reason is
   starts with `dispatch failed: HTTP 0` (CFactory may add text), or the reason says the stage changed while it was
   being dispatched (the upstream had accepted it). Other status-0 refusals send
   nothing and exit 1.
4. `card create` or `move` asked for `ready` that returns `blocked` exits 3,
   not 1: the card is saved, and a repeat would create it again.
5. `approve` sends no `scan_digest`. A held task is refused with AIFactory's 409
   text, which tells the person to read the findings on the task page.
6. `factory test` with `planner_scheduled: false` stays `ok` and names the
   reason, as approved in the 2026-11-23 spec: the spec was ingested.

## Alternatives rejected

- A `--scan-digest` flag: it would let an agent release a content-scan hold.
- A new exit code for "accepted, not started": callers would need to learn it.
- Changing the portals to answer 4xx: the write they made did happen.

## Risks

- A script that treated exit 0 as "the call was accepted" now sees 3 or 1.
- AIFactory answers `autoRestarted: false` with only "Plan approved" for an
  unexpected start error. The CLI cannot give a better reason than that.
- The reply shapes come from reading the portals' code, not from a live call.

## Verification

- O1, O2, O3: `shared/factory-cli/tests/test_portal_refusals.py`, a local mock
  serving each portal's reply shape; 15 of its cases fail on the old code.
- O4: review of the README section.
