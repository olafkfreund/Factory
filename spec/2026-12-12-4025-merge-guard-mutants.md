---
status: approved
approved_digest: 43549971df9920b2
intent_digest: 17fe49e859c49e88
issue: 4025
intent: intent/2026-12-12-4025-merge-guard-mutants.md
---

# Spec: test the five merge-guard checks that no test covers, and send `gh issue reopen` to the provider's repository

## Design

Two independent parts.

### Part 1: five tests in `tests/test_pr_review_merge.py`

`scripts/pr_review_merge.py` does not change. Each test uses the existing
fixtures (`FakeGH`, `History`, `configure_merge`, `assert_refused`) and
drives the tool through `prm.main(...)`, as the existing tests do. Each one
sets up a case where only the guard under test can refuse, so that removing
the guard turns the refusal into a successful stage or merge.

1. **Fetched head (line 128).** `stage` with the `history` fixture. GitHub's
   first answer reports head `OTHER`, while the pull ref in the test origin
   holds `history.reviewed`. Every later answer (metadata, comments, checks)
   is registered and agrees with `OTHER`. Expect exit 1, the refusal
   "fetched PR head does not match GitHub", and no folder under
   `state/review`.
2. **Change during staging (line 155).** `stage` with the `history` fixture,
   in two cases: the metadata answer reports a different head, or a
   different base (`release`). Expect exit 1, "PR head or base changed
   during staging", and no folder under `state/review`.
3. **Re-check after `update-branch` (line 378).** `merge` where the first
   read says `BEHIND` and the read after `update-branch` says, in three
   cases, closed, draft, or base `release`. Expect exit 1, "must be open" or
   "PR base changed since review", exactly one `update-branch` call, no
   `checks` call and no `merge` call.
4. **Timestamp without a timezone (line 228).** `merge` where the only
   verdict comment has `createdAt` `2026-12-08T12:00:00`. Expect exit 1 and
   "no review verdict".
5. **Tie on the timestamp (line 245).** `merge` with two verdict comments
   that share one `createdAt`: `READY` first, `NOT READY` second. Expect
   exit 1 and "NOT READY": the later comment in GitHub's list wins.

A small helper builds the stage metadata answer, because tests 1 and 2 both
need it. The existing `test_stage_snapshot` keeps its own inline copy, so no
existing test is edited.

### Part 2: `reopen_issue` names its repository

In `shared/factory-github/providers/github_provider.py`,
`GitHubProvider.reopen_issue` changes its one call from
`gh.run(["issue", "reopen", str(n)])` to
`gh.run(["issue", "reopen", str(n), "-R", self._repo])`.

`tests/test_issue_reopen.py::test_gh_reopens_with_the_cli` then expects
`["issue", "reopen", "7", "-R", "acme/widgets"]`. That is the one existing
assertion that changes.

## Alternatives rejected

- **Make `GHClient.run` add `-R` to every command.** It would fix all
  direct calls at once, but `run` also carries `gh api` calls, which do not
  take `-R`. It changes every `gh` command in four services and is not a
  test-gap fix.
- **Call the client's private `_add_repo_flag` from the provider.** The
  tests inject a fake client that has only `run`; using a private method of
  the real client would break that seam.
- **Fix the six other direct calls without `-R` here** (`pr merge` twice,
  `pr close`, `issue create`, `issue close`, `label create`). Same weakness,
  but it changes merge and close behaviour, so it gets its own issue. The
  intent puts it out of scope.
- **Unit-test `parse_verdict` and `PullRequest.fetch` directly.** Shorter
  tests, but they would pass even if `merge` or `stage` stopped calling the
  guard. Driving `main` covers the wiring too.
- **Add the mutation harness to CI.** It takes about ten minutes per run
  for 22 mutants and lives outside the repository. Not asked for.

## Risks

- **A portal's copy of the provider differs from the hub until it
  re-vendors.** The drift gate compares a service against the hub commit it
  pins, so nothing fails at merge time. The services get the fix at their
  next pin bump.
- **A caller that relied on the working directory's repository.** With `-R`
  the issue is reopened in the provider's `_repo`, which is what every
  other `GitHubProvider` read already targets. `_repo` is a required field,
  so it is never empty.
- **Slower test suite.** Tests 1 and 2 build a real git history (three
  cases, about a second each). The other tests use the fake `gh` only.
- No host, deployment or service is touched.

## Verification

- O1: the new fetched-head test passes on `main`'s script and fails with the
  "skip fetched-head check" mutant applied in a scratch copy.
- O2: the new staging-change test passes, and fails with the "stage: skip
  head/base changed during staging" mutant.
- O3: the new `update-branch` test passes, and fails with the "skip re-check
  after update-branch" mutant.
- O4: the new timezone test passes, and fails with the "timezone-less
  verdict accepted" mutant.
- O5: the new tie test passes, and fails with the "latest verdict: >= to >"
  mutant.
- O6: `pytest -q tests/test_issue_reopen.py` passes with the new expected
  arguments, and the changed assertion fails before the provider change.
- All: the mutation harness reports 22 of 22 killed on a scratch copy;
  `pytest -q tests/` passes; the ruff and mypy ratchet on `scripts,tests`
  passes.
