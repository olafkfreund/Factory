---
status: approved
approved_digest: a47a442d73df73e1
intent_digest: 40bc83819a0b4547
issue: 4013
intent: intent/2026-12-09-4013-merge-blocked-check.md
---

# Spec: name the non-required check that blocks a merge before calling gh pr merge

## Design

One change to `merge()` in `scripts/pr_review_merge.py`, between the
existing required-checks wait and the reviewed-head check.

1. Today `merge()` reads `pr.view("headRefOid,baseRefName")` after
   `wait_for_checks()` returns. A new helper, `wait_unblocked(pr, current,
   base)`, takes its place. It reads `headRefOid,baseRefName,mergeStateStatus`
   and keeps the existing refusals: "head moved during CI" and "PR base
   changed during CI".
2. If `mergeStateStatus` is not `BLOCKED`, the helper returns and `merge()`
   goes on as today. `CLEAN`, `UNSTABLE` (a non-required check failed but
   GitHub allows the merge), `HAS_HOOKS` and `UNKNOWN` all keep today's
   behaviour. `BEHIND` and `DIRTY` were handled before the CI wait, and if
   they appear again, `gh pr merge --match-head-commit` still refuses them.
3. If it is `BLOCKED`, the helper reads it again every 10 seconds for up to
   60 seconds (new constant `BLOCKED_GRACE_SECONDS = 60`, owner decision in
   the intent). It applies the same head and base checks on each read. As
   soon as the state is no longer `BLOCKED`, it returns.
4. Still `BLOCKED` after the grace period: it calls the existing
   `pr.checks(required=False)` (all checks, with `name,bucket,state`) and
   collects the names whose bucket is not `pass` or `skipping`, sorted and
   without duplicates. It raises `RefusalError` and never reaches
   `gh pr merge`:
   - with names: `merge blocked by a base branch rule; checks not passing: CodeQL, ...`
   - without names: `merge blocked by a base branch rule; no failing check
     reported (a required review or another rule may block it)`.

The tool exits non-zero with the message, as for every other `RefusalError`.
No new command, flag or dependency is added.

Tests go in `tests/test_pr_review_merge.py` and use the existing `FakeGH`
and `Clock` fixtures, so the 60-second wait runs instantly.

## Alternatives rejected

- **Add CodeQL to each repository's required checks.** That is a setting in
  each repository, it misses any other rule-based block, and it makes a
  CodeQL false positive block every merge outright.
- **Parse the error from `gh pr merge` after it is refused.** The merge is
  still attempted, and GitHub's message ("base branch policy prohibits the
  merge") does not name the check, so the tool would have to read the
  checks afterwards anyway.
- **Query the rulesets and code-scanning APIs to work out which rule
  blocks.** More calls and more code. Listing the checks that have not
  passed answers the operator's question with a call the tool already
  makes.
- **Refuse on the first `BLOCKED` read.** The owner chose to re-read,
  because GitHub can report `BLOCKED` for a moment after the checks finish.
- **Edit the approved #4011 plan.** That plan is locked to its approval
  commit. A separate intent, spec and plan keeps that audit trail intact.

## Risks

- **An admin bypass that would have let the merge through is now
  refused.** If a ruleset lets the owner bypass a rule, GitHub can report
  `BLOCKED` while `gh pr merge` would still succeed. The tool then refuses
  where it merged before. This is the fail-closed direction the intent
  asks for, and the message says what blocks. The #4012 run shows that
  GitHub refused the merge there, so the Factory repositories do not
  bypass this rule today.
- **GitHub takes more than 60 seconds to update the state.** The result is
  a false refusal; running `merge` again is safe.
- **A slower merge.** A `BLOCKED` PR now waits up to 60 seconds before the
  refusal. A PR that is not blocked costs one extra field in a read that
  already happens.
- No host, deployment or service is affected: this is an operator script.

## Verification

- O1: new tests in `tests/test_pr_review_merge.py`:
  - required checks pass, the state stays `BLOCKED`, and a non-required
    `CodeQL` check fails: `merge` exits with the refusal naming `CodeQL`,
    and FakeGH records no `gh pr merge` call;
  - the same with no failing check: the "no failing check reported"
    message, and no merge call;
  - `BLOCKED` on the first read, then `CLEAN` within the grace period: the
    PR merges;
  - the head moves while the state is `BLOCKED`: "head moved during CI".
- O2: `python3 -m pytest tests/test_pr_review_merge.py` passes with every
  existing test unchanged, and the repository's ruff and mypy checks pass.
