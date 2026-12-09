---
status: approved
approved_digest: 40bc83819a0b4547
issue: 4013
author: olafkfreund
---

# Intent: name the non-required check that blocks a merge before calling gh pr merge

## Problem

`scripts/pr_review_merge.py merge` (#4011, #4012) waits only for the checks
that `gh pr checks --required` lists. A repository rule can also block a
merge on a check outside that list, such as CodeQL code-scanning results.
The tool does not see that block. It calls `gh pr merge`, GitHub refuses
with "the base branch policy prohibits the merge", and the operator has to
work out which check caused it. This happened on the tool's first live run,
on PR #4012 itself (a CodeQL false positive).

The tool already fails closed, so nothing merges that should not. The cost
is a wasted merge attempt and an error message that does not name the cause.

## Proposed outcome

- **O1.** When the required checks pass but GitHub still reports the PR's
  merge state as `BLOCKED`, `merge` refuses without calling `gh pr merge`,
  and the refusal names each check that has not passed, required or not.
- **O2.** When the merge state is not `BLOCKED` after the required checks
  pass, `merge` behaves as it does today: the existing tests still pass.

## Affected users and systems

- `scripts/pr_review_merge.py` and `tests/test_pr_review_merge.py` in Factory.
- Manager sessions that merge pull requests with this tool, in all five
  Factory repositories.

## Constraints

- Must stay fail-closed: a `BLOCKED` state with no failing check to name
  still refuses, with a message saying so.
- Must not add a dependency; `gh` is already the only external call.
- Must not change the approved #4011 plan; this work gets its own
  intent, spec and plan.

## Open questions

None. Decided by the owner on 2026-12-09: GitHub can report `BLOCKED` for a
short time after the checks finish, so the tool re-reads the merge state
for up to about a minute before it refuses.
