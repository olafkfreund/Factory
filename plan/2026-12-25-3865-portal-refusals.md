---
status: approved
approved_digest: 694a85b3d838bade
spec_digest: f1731546c9d75776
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
2. `approve af:` exits 3 when `autoRestarted` is false, `delegated` is not true and `status` is not `queued`, or when `delegated` is true and `copilotAssigned` is false. All of these are top-level keys of the reply; the portal's message is the top-level `message` and is in the no-build output. Both outputs say not to approve again.
3. `retry af:` and `tf:`: `data.autoRestarted` false exits 3, unless `data.newStatus` is `queued`; `data.autoRestartError` is added when given. It also exits 3 when `data.reviewReason` (AIFactory only) is set and `data.newStatus` is not `queued` or `in_progress`, and names the reason.
4. `card run`: `stage.ok` false exits 1, or 3 when `stage.status_code` is 5xx, `stage.reason` starts with `dispatch failed: HTTP 0` (CFactory may add text), or `stage.reason` is `superseded: the stage changed while it was being dispatched`. The output names `stage.reason`. CFactory sends that `superseded` reason both before and after the upstream call, so exit 3 means the upstream may or may not have the stage.
5. `card create` and `move` to `ready` that return the top-level `status` `blocked` exit 3 and name the top-level `card_key`: the write happened, so do not repeat the command. A `ready` card with no tier is not sent and stays `ok`. Known limit, not fixed: when CFactory refuses the send without blocking the card (a stop still in flight, or another send of the same stage), `move` to `ready` returns `ready` and reads as `ok`; the reply does not tell it apart from a card already dispatched.
6. `approve` sends no `scan_digest`; a content-scan hold is released only on the task page.
7. `factory test` with `planner_scheduled: false` stays `ok` with its reason.

## Portal replies

Read from each portal's `origin/dev` on 2026-12-25.

| Call | Reply fields |
|---|---|
| AIFactory `approve-plan` | top level: `success`, `task_id`, `message`, `autoRestarted`, `delegated`, `copilotAssigned`; `status: "queued"` only when the task keeps a queued place |
| AIFactory `recover` | `success`, `data.{task_id, message, newStatus, reviewReason, autoRestarted, autoRestartError, recovered}`; a queued task answers `data.newStatus: "queued"` |
| TFactory `recover` | `success`, `data.{task_id, message, newStatus, autoRestarted, autoRestartError}`; no `reviewReason` |
| CFactory `cfactory_run_card` | `stage.{dispatched, ok, status_code, reason}`, `card`, `dispatch_receipt`; a refusal with nothing queued is a tool error |
| CFactory `cfactory_create_card`, `cfactory_move_card` | the card at top level (`card_key`, `status`, ...) and `dispatch_receipt` |

## Done when

Each test below runs on both the command line and the MCP tool.

| Outcome | Proven by | When |
|---|---|---|
| O1 approve is not ok when no build was started | `test_task_actions_report_what_started`, `test_task_action_names_the_portal_reason` | pre-merge |
| O2 retry reports the restart truthfully | `test_task_actions_report_what_started`, `test_task_action_names_the_portal_reason` | pre-merge |
| O3 card verbs are not ok when a dispatch was refused or failed | `test_card_run_reports_a_failed_dispatch`, `test_card_sent_to_ready_but_blocked_is_not_ok` | pre-merge |
| O4 the README lists the verbs and exit codes | review of `shared/factory-cli/README.md` | pre-merge |

## Steps

1. `shared/factory-cli/factory_cli/actions.py` and new `shared/factory-cli/tests/test_portal_refusals.py`: add the test first. Its 26 cases each run through the command line (`main`) and through the MCP tool (`handle_factory_action`, `handle_factory_card`), 52 in all; see 28 fail (the same 14 on each). Add `_not_started` and `_card_failure` above `run_action`; replace the `retry af:` block at the end of `run_action` (about lines 194-203) with a call to `_not_started`; call `_card_failure` before the last return of `run_card`. Verify by `cd shared/factory-cli && python -m pytest tests -q`.
   Deps: none
   Traps: run tests with a temporary HOME. The test imports the mock helpers with `from test_factory_cli import ...`, as `test_finish.py` imports `test_verification`: CI runs pytest from the repo root, which has its own `tests/`.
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

- 1 red: `pytest shared/factory-cli/tests/test_portal_refusals.py` with main's actions.py → 32 failed, 20 passed
- 1: `pytest shared/factory-cli/tests/test_portal_refusals.py` → 52 passed
- 1: `pytest shared/factory-cli/tests` → 328 passed
- 2: shared/factory-cli/README.md
- O1: `pytest shared/factory-cli/tests/test_portal_refusals.py` → passed within the 52
- O2: `pytest shared/factory-cli/tests/test_portal_refusals.py` → passed within the 52
- O3: `pytest shared/factory-cli/tests/test_portal_refusals.py` → passed within the 52
- O4: shared/factory-cli/README.md

## Review triage

- agy-plan r1: 5 findings
- agy-plan r1 F1 [blocker] plan did not name the portal reply fields => fixed (plan/2026-12-25-3865-portal-refusals.md: decisions 2, 4, 5 and new '## Portal replies' table, read from each portal's origin/dev)
- agy-plan r1 F2 failing-case count 16 in plan, 15 in spec => fixed (spec/2026-12-25-3865-portal-refusals.md and plan step 1: 28 of 52 fail on old code, 14 of 26 per surface; both numbers measured)
- agy-plan r1 F3 CLI/MCP parity not asserted by any test => fixed (shared/factory-cli/tests/test_portal_refusals.py: every case runs through main and through the MCP handler)
- agy-plan r1 F4 test import style could collide with root tests/ => fixed (shared/factory-cli/tests/test_portal_refusals.py now uses 'from test_factory_cli import', as test_finish.py does; plan step 1 says why. No actual collision was seen: the old import also collected in the full CI path set)
- agy-plan r1 F5 typo 'the reason is starts with' => fixed (spec/2026-12-25-3865-portal-refusals.md)
- agy-diff r1: 2 findings
- agy-diff r1 F1 the reason test passes on the old code in 4 of 6 runs because it ignores the exit code => fixed (shared/factory-cli/tests/test_portal_refusals.py: it now checks the exit code too; all 6 fail on the old code)
- agy-diff r1 F2 the card key and the "Do not approve again" advice are not tested => fixed (shared/factory-cli/tests/test_portal_refusals.py)
