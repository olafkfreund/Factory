---
status: draft
issue: 3865
spec: spec/2026-12-25-3865-portal-refusals.md
tiers:
  1: "standard — new outcome rules in one file, with regression tests"
  2: "light — one README section"
reviewers:
  - agy (plan) # independent read before approval
  - agy (diff) # every task gets a diff review, by a provider other than the implementer
files:
  - intent/2026-12-25-3865-portal-refusals.md
  - spec/2026-12-25-3865-portal-refusals.md
  - plan/2026-12-25-3865-portal-refusals.md
  - shared/factory-cli/factory_cli/actions.py
  - shared/factory-cli/tests/test_portal_refusals.py
  - shared/factory-cli/README.md
dependencies: []
---

# Plan: `factory` must not say ok when a portal started nothing

The PR says `Refs #3865`: the single fleet login still waits for #3857.

## Decisions carried from the spec

Decided by the manager on the owner's pre-approval of 2026-12-23.

1. All rules live in `factory_cli/actions.py`; CLI and MCP share it. `_vendor` is not touched.
2. `approve af:` exits 3 when `autoRestarted` is false, `delegated` is not true and `status` is not `queued`, or when `delegated` is true and `copilotAssigned` is false. The portal's message is in the no-build output; both say not to approve again.
3. `retry af:` and `tf:`: `data.autoRestarted` false exits 3, unless `data.newStatus` is `queued`; `autoRestartError` is added when given. It also exits 3 when `data.reviewReason` is set and `newStatus` is not `queued` or `in_progress`, and names the reason.
4. `card run`: `stage.ok` false exits 1, or 3 when `stage.status_code` is 5xx, the reason starts with `dispatch failed: HTTP 0` (CFactory may add text), or the reason is `superseded: the stage changed while it was being dispatched`.
5. `card create` and `move` to `ready` that return `blocked` exit 3: the card is saved, do not create it again. A `ready` card with no tier is not sent and stays `ok`.
6. `approve` sends no `scan_digest`; a content-scan hold is released only on the task page.
7. `factory test` with `planner_scheduled: false` stays `ok` with its reason.

## Done when

| Outcome | Proven by | When |
|---|---|---|
| O1 approve is not ok when no build was started | `test_task_actions_report_what_started`, `test_task_action_names_the_portal_reason` | pre-merge |
| O2 retry reports the restart truthfully | `test_task_actions_report_what_started`, `test_task_action_names_the_portal_reason` | pre-merge |
| O3 card verbs are not ok when a dispatch was refused or failed | `test_card_run_reports_a_failed_dispatch`, `test_card_sent_to_ready_but_blocked_is_not_ok` | pre-merge |
| O4 the README lists the verbs and exit codes | review of `shared/factory-cli/README.md` | pre-merge |

## Steps

1. `shared/factory-cli/factory_cli/actions.py` and new `shared/factory-cli/tests/test_portal_refusals.py`: add the test first and see 16 cases fail. Add `_not_started` and `_card_failure` above `run_action`; replace the `retry af:` block at the end of `run_action` (about lines 194-203) with a call to `_not_started`; call `_card_failure` before the last return of `run_card`. Verify by `cd shared/factory-cli && python -m pytest tests -q`.
   Deps: none
   Traps: run tests with a temporary HOME. The test imports the mock helpers from `tests/test_factory_cli.py`.
   Skills: none
2. `shared/factory-cli/README.md`: add the section "`factory approve`, `reject`, `retry`, `archive` and `card`" before "Finish check", with decisions 2-6 in user terms. Verify by reading it against the decisions, and each usage line against `factory <verb> --help`.
   Deps: 1
   Traps: none
   Skills: none

## Tests

`cd shared/factory-cli && python -m pytest tests -q`: all pass.
`ruff check shared/factory-cli`, `ruff format --check shared/factory-cli` and `mypy --strict shared/factory-cli/factory_cli`: clean, as CI runs them.
`python3 -I scripts/check_artifact_approvals.py --slug 2026-12-25-3865-portal-refusals`: 0 findings.

## Rollback

Revert the merge commit. No data or configuration changes.

## Deviations

None yet.

## Evidence

## Review triage
