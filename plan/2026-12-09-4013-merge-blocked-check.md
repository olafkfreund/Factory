---
status: approved
approved_digest: 0cac1686af9e8bac
spec_digest: a47a442d73df73e1
issue: 4013
spec: spec/2026-12-09-4013-merge-blocked-check.md
tiers:
  1: "standard — new merge-gate logic in one script plus its tests (~80 lines); fail-closed, covered by the step's tests"
reviewers:
  - codex (plan) # agent-team default plan reviewer; the step is not light
  - codex (diff) # the manager (Claude) implements step 1, so the diff reviewer is another provider
files:
  - scripts/pr_review_merge.py
  - tests/test_pr_review_merge.py
  - plan/2026-12-09-4013-merge-blocked-check.md
dependencies: []
---

# Plan: name the non-required check that blocks a merge before calling gh pr merge

Everything needed is on this page. Factory, branch
`fix/4013-merge-blocked-check`, base `main`. The manager does the one
step in this session: it is sequential and small, so no handoff.

## Decisions carried from the spec

- **Where:** `merge()` in `scripts/pr_review_merge.py`. The read right
  after `wait_for_checks()` (line 353,
  `after_ci = pr.view("headRefOid,baseRefName")`, and its two refusals) is
  replaced by a call to a new helper, `wait_unblocked(pr, current, base)`.
- **The helper** reads `pr.view("headRefOid,baseRefName,mergeStateStatus")`.
  On every read it keeps the existing refusals, with the same text: "head
  moved during CI" and "PR base changed during CI".
- **Not `BLOCKED`:** return at once. `CLEAN`, `UNSTABLE`, `HAS_HOOKS` and
  `UNKNOWN` behave as today, and `BEHIND`/`DIRTY` are still refused by
  `gh pr merge --match-head-commit`.
- **`BLOCKED`:** read again every 10 seconds until
  `BLOCKED_GRACE_SECONDS = 60` have passed (owner decision). Return as
  soon as the state is not `BLOCKED`.
- **Still `BLOCKED`:** call the existing `pr.checks(required=False)` and
  take the names whose `bucket` is not `pass` or `skipping`, deduplicated
  and sorted. Raise `RefusalError`, never calling `gh pr merge`:
  - names found: `merge blocked by a base branch rule; checks not passing: <a>, <b>`;
  - none: `merge blocked by a base branch rule; no failing check reported (a required review or another rule may block it)`.
- **Kept as is:** no new flag, command or dependency; the #4011 plan is
  not edited.
- **Timing:** use the module's own `monotonic()` and `sleep()` (the tests
  patch them through the `Clock` fixture). Do not use `pause()`: it raises
  with a fixed reason when the deadline passes, and this path has to list
  the checks first.

## Done when

| Outcome | Proven by | When |
|---|---|---|
| O1 Required checks pass but the state stays BLOCKED: merge refuses without gh pr merge and names each check that has not passed | new tests in tests/test_pr_review_merge.py: CodeQL named, no-failing-check message, no merge call recorded | pre-merge |
| O2 Not BLOCKED after the required checks: merge behaves as today | pytest -q tests/test_pr_review_merge.py passes with every existing test's assertions unchanged; ruff and mypy --strict clean | pre-merge |

## Steps

1. `scripts/pr_review_merge.py` (constants near line 30, new helper above
   `merge()` at line 339, `merge()` lines 352-357) and
   `tests/test_pr_review_merge.py`: add `BLOCKED_GRACE_SECONDS = 60` and
   `wait_unblocked()` as described above. Replace the `after_ci` read and
   its two refusals in `merge()` with the helper call.
   Tests, written first and run red before the code change:
   - `test_blocked_names_non_required_checks`: the state stays `BLOCKED`
     and the full check list is, in this order: `zizmor` failing,
     `CodeQL` pending, `zizmor` failing again, `CI` passing and `docs`
     skipping. Expect exit non-zero, the complete refusal line
     `merge blocked by a base branch rule; checks not passing: CodeQL, zizmor`
     (sorted, deduplicated, passing and skipping left out),
     `gh.actions("merge") == []`, `clock.sleeps == [10] * 6`, and seven
     calls to `view(HEAD_BASE_STATE)` (the first read, five re-reads and
     the read at the deadline).
   - `test_blocked_without_failing_check`: `BLOCKED` with every check
     passing. Expect the "no failing check reported" refusal and no
     merge call.
   - `test_blocked_then_clean_merges`: `BLOCKED` on the first read, then
     `CLEAN`. Expect exit 0, one merge call and `clock.sleeps == [10]`.
   - `test_head_moves_while_blocked`: `BLOCKED`, then a different head.
     Expect "head moved during CI" and no merge call.
   Fixture edits to existing tests, with no assertion changed: add
   `HEAD_BASE_STATE = "headRefOid,baseRefName,mergeStateStatus"`. In
   `configure_merge()` (line 177) keep the `view(HEAD_BASE)` registration
   (the `final` read still uses it) and also register
   `view(HEAD_BASE_STATE)` with `info(current)` (its default
   `mergeStateStatus` is `CLEAN`). In `test_head_or_base_race`
   (lines 339-354): for `head` and `base`, register the changed response
   on `view(HEAD_BASE_STATE)` instead of `view(HEAD_BASE)`; for `final`,
   register `view(HEAD_BASE)` with `info(OTHER)` as its only response,
   because the `final` read is now the first `HEAD_BASE` call. FakeGH
   repeats the last response of a list, so one `BLOCKED` response covers
   every re-read.
   Collect check names with the existing `field(check, "name")`, so a
   malformed checks payload gets a controlled refusal.
   → verify by:
   ```bash
   pytest -q tests/test_pr_review_merge.py
   ruff check scripts/pr_review_merge.py tests/test_pr_review_merge.py
   ruff format --check scripts/pr_review_merge.py tests/test_pr_review_merge.py
   mypy --strict scripts/pr_review_merge.py tests/test_pr_review_merge.py
   ```
   Deps: none
   Traps:
   - FakeGH's `gh` fixture asserts every `gh` call was registered.
     Register each new `view` and `checks(required=False)` call in the
     tests, or teardown fails.
   - `checks(required=False)` uses `--json name,bucket,state`. Reuse it as
     it is; do not add a new argv shape.
   - `mypy --strict` must run where pytest is importable (the devshell or
     CI); outside it, mypy reports a missing `pytest` import.
   - The ruff/mypy ratchet on `scripts,tests` blocks every new error.
   - Write the `- 1:` Evidence line in the commit that finishes the step.
   - After the code change, run `graphify update .`; it is AST-only and
     costs no API calls.

## Tests

```bash
pytest -q tests/test_pr_review_merge.py
pytest -q tests/
python3 -I scripts/check_artifact_approvals.py --slug 2026-12-09-4013-merge-blocked-check
```

All pass, along with the ruff and `mypy --strict` checks from step 1.

## Post-merge

1. Optional: when the tool next meets a CodeQL-blocked PR, note the
   refusal text on #4013. Nothing blocks closing the issue, because both
   outcomes are proven pre-merge.

## Rollback

Revert the squash commit on `main`. The script goes back to the #4012
behaviour, where `gh pr merge` refuses a blocked PR. Nothing else
depends on the change.

## Deviations

None to the steps. Records kept here, because this repository's approval
check ignores only this section.

### Evidence

- 1: `pytest -q tests/test_pr_review_merge.py` → 48 passed (before the code change: 7 failed, 41 passed)
- 1: `ruff check` and `ruff format --check` on both files → all checks passed, 2 files already formatted
- 1: `mypy --strict scripts/pr_review_merge.py tests/test_pr_review_merge.py` (devshell) → no issues found in 2 source files
- O1: `pytest -q tests/test_pr_review_merge.py -k blocked` → test_blocked_names_non_required_checks, test_blocked_without_failing_check, test_blocked_then_clean_merges, test_head_moves_while_blocked pass
- O2: `pytest -q tests/` → 1709 passed, 1 skipped; existing test assertions unchanged (only gh fixture registrations moved)
- graphify: `graphify update .` ran; the rebuilt graphify-out/ is left uncommitted because it is outside this plan's `files:`
- 1: after diff review r1 F1, `pytest -q tests/test_pr_review_merge.py` → 49 passed (new test_blocked_wait_stops_at_grace_with_slow_reads: sleeps [10, 10, 10, 10, 10, 4] with 1 s reads); ruff and `mypy --strict` clean

### Review triage

- codex-diff r1: 1 finding
- codex-diff r1 F1 with slow GitHub reads the last 10 s sleep overran the 60 s grace (reads at 56 s then 67 s) => fixed (sleep capped at the remaining grace; slow-read test added)
- codex-diff r2: 1 finding
- codex-diff r2 F1 O2 pytest run not reproduced: the reviewer's sandbox had no usable temp dir; no code defect found => rejected: manager ran it (49 passed, 1709 in tests/) and CI runs it on the PR head

## Evidence

## Review triage

- codex-plan r1: 3 findings
- codex-plan r1 F1 [blocker] O1 test with one failing name and a substring match would pass an implementation that lists only the first failure or passing checks => fixed (plan step 1: two failing names, a duplicate, full refusal line)
- codex-plan r1 F2 the final race fixture must stay on HEAD_BASE with info(OTHER) as its only response, since the final read becomes the first HEAD_BASE call => fixed (plan step 1 fixture edits)
- codex-plan r1 F3 a 60-second sleep total does not prove the 10-second cadence => fixed (plan step 1: clock.sleeps == [10] * 6 and seven state reads)
