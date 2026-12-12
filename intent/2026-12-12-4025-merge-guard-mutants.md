---
status: approved
approved_digest: 17fe49e859c49e88
issue: 4025
author: olafkfreund
---

# Intent: test the five merge-guard checks that no test covers, and send `gh issue reopen` to the provider's repository

## Problem

`scripts/pr_review_merge.py` (#4012, #4014) is the tool that stages a pull
request for review and merges only the reviewed head. A bug hunt changed one
guard at a time (22 single-guard mutants) and ran the 49 tests in
`tests/test_pr_review_merge.py`. Five mutants passed every test:

- line 128: the fetched PR head is not compared with the head GitHub reports;
- line 155: a head or base change during `stage` is not refused;
- line 378: `require_open` is not run again after `update-branch`;
- line 228: a verdict timestamp without a timezone is accepted;
- line 245: `>=` becomes `>` when the latest verdict is picked.

The code is correct at all five places. The gap is in the tests: someone
could remove any of these guards and the suite would stay green. The first
two are what make "review exactly what GitHub will merge" true.

The same hunt raised a suspicion about
`shared/factory-github/providers/github_provider.py`. It is confirmed:
`GitHubProvider.reopen_issue` runs `gh issue reopen <n>` through
`GHClient.run`, and `run` does not add `-R`. Only the client's own helper
methods add it, through `_add_repo_flag`. So `gh` picks the repository from
the working directory's git remote, not from the provider's `_repo`. A
provider built for one repository and run from a checkout of another reopens
an issue in the wrong one, or fails.

## Proposed outcome

- **O1.** A test fails if `stage` stops comparing the fetched PR head with
  the head GitHub reports (the line 128 mutant is killed).
- **O2.** A test fails if `stage` stops refusing a head or base that changed
  during staging (the line 155 mutant is killed).
- **O3.** A test fails if `merge` stops re-checking that the PR is open, out
  of draft and on the reviewed base after `update-branch` (the line 378
  mutant is killed).
- **O4.** A test fails if a verdict timestamp without a timezone is accepted
  (the line 228 mutant is killed).
- **O5.** A test fails if, of two verdicts with the same timestamp, the
  earlier comment wins (the line 245 mutant is killed).
- **O6.** `GitHubProvider.reopen_issue` passes `-R <the provider's repo>` to
  `gh issue reopen`, and a test asserts the exact arguments.

## Affected users and systems

- `tests/test_pr_review_merge.py` in Factory. `scripts/pr_review_merge.py`
  itself does not change.
- `shared/factory-github/providers/github_provider.py` and
  `tests/test_issue_reopen.py` in Factory.
- AIFactory, PFactory, TFactory and CFactory each carry a byte-exact copy of
  the provider under `apps/backend/runners/github/`. They get the `reopen`
  change when they next re-vendor from the hub; nothing in them changes here.
- Manager sessions that merge pull requests with the tool.

## Constraints

- Tests only for O1 to O5: no behaviour change in `pr_review_merge.py`.
- Each new test must pass on the current code and fail on its mutant. The
  mutation harness runs on a scratch copy, never in the repository.
- No existing test assertion changes, except the one in
  `tests/test_issue_reopen.py` that pins the `reopen` arguments.
- Out of scope: six other direct `GHClient.run` calls in the same provider
  also run without `-R` (`pr merge` twice, `pr close`, `issue create`,
  `issue close`, `label create`). They have the same weakness, but changing
  them alters merge and close behaviour in four services and needs its own
  issue.
- No deploy, cluster or secret change.

## Open questions

None.
