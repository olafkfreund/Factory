---
status: approved
approved_digest: 1f2dd0046545cf80
spec_digest: 43549971df9920b2
issue: 4025
spec: spec/2026-12-12-4025-merge-guard-mutants.md
tiers:
  1: "light — three test functions and one helper in one test file (about 50 lines); checked by pytest and two named mutants"
  2: "light — three test functions in the same test file (about 40 lines); checked by pytest and three named mutants"
  3: "standard — one-line behaviour change in the shared GitHub provider that four services vendor, with a regression test"
reviewers:
  - claude (plan) # step 3 is standard, so the plan gets a review; in this batch the manager (Opus) reviews
  - claude (diff) # the manager (Opus) reviews the diff; the implementer is a separate Fable session
files:
  - plan/2026-12-12-4025-merge-guard-mutants.md
  - tests/test_pr_review_merge.py
  - shared/factory-github/providers/github_provider.py
  - tests/test_issue_reopen.py
dependencies: []
---

# Plan: test the five merge-guard checks that no test covers, and send `gh issue reopen` to the provider's repository

Everything needed is on this page. Factory, branch
`test/4025-merge-guard-mutants`, base `main`. One session does the three
steps in order; nothing is handed off.

## Decisions carried from the spec

- **`scripts/pr_review_merge.py` does not change.** Steps 1 and 2 add tests
  only, in `tests/test_pr_review_merge.py`.
- **Every new test drives `prm.main(...)`** with the existing fixtures
  (`FakeGH`, `History`, `configure_merge`, `assert_refused`). No direct
  unit test of `parse_verdict` or `PullRequest.fetch`: the wiring must be
  covered too.
- **Each test isolates its guard.** Every `gh` answer after the guard is
  registered and consistent, so that without the guard the tool would
  stage or merge successfully. That is what makes the mutant fail the test.
- **No existing test is edited** in `tests/test_pr_review_merge.py`. The
  new stage tests get their own metadata helper.
- **`reopen_issue`** passes `"-R", self._repo` in its own argument list. It
  does not call the client's private `_add_repo_flag`, and `GHClient.run`
  is not changed.
- **Out of scope:** the six other direct `GHClient.run` calls without `-R`
  in the same provider (`pr merge` twice, `pr close`, `issue create`,
  `issue close`, `label create`), and adding the mutation harness to CI.

The five mutants, as exact text replacements in
`scripts/pr_review_merge.py` (each pattern occurs once):

| Name | Replace | With |
|---|---|---|
| fetched head (line 128) | `if git(clone, "rev-parse", self.review_ref).strip().decode() != expected:` | `if False:` |
| staging change (line 155) | `if head(metadata) != reviewed or field(metadata, "baseRefName") != base:` | `if False:` |
| re-check (line 378) | the `require_open(info, verdict.base)` line that follows `output(pr.gh("update-branch"))` and `info = pr.view(MERGE_FIELDS)` | nothing (delete the line) |
| timezone (line 228) | `if created.tzinfo is None:` | `if False:` |
| tie (line 245) | `candidate.created >= latest.created` | `candidate.created > latest.created` |

## Done when

| Outcome | Proven by | When |
|---|---|---|
| O1 A test fails if stage stops comparing the fetched PR head with the head GitHub reports | test_stage_refuses_fetched_head_that_differs_from_github passes on the real script and fails with the fetched-head mutant | pre-merge |
| O2 A test fails if stage stops refusing a head or base that changed during staging | test_stage_refuses_head_or_base_change_during_staging passes and fails with the staging-change mutant | pre-merge |
| O3 A test fails if merge stops re-checking the PR after update-branch | test_merge_rechecks_the_pr_after_update_branch passes and fails with the re-check mutant | pre-merge |
| O4 A test fails if a verdict timestamp without a timezone is accepted | test_verdict_timestamp_without_timezone_is_ignored passes and fails with the timezone mutant | pre-merge |
| O5 A test fails if the earlier of two verdicts with the same timestamp wins | test_later_comment_wins_when_verdict_timestamps_tie passes and fails with the tie mutant | pre-merge |
| O6 GitHubProvider.reopen_issue passes -R with the provider's repo to gh issue reopen | tests/test_issue_reopen.py asserts the exact arguments; the assertion fails before the provider change | pre-merge |

## Steps

1. `tests/test_pr_review_merge.py`, after `test_stage_stops_before_fetch`
   (ends near line 625): add the helpers and the two stage tests below,
   as written.

   ```python
   def _stage_metadata(head: str, base: str = "main") -> dict[str, object]:
       return {
           "title": "PR title",
           "body": "PR body",
           "author": {"login": "contributor"},
           "headRefOid": head,
           "baseRefName": base,
           "files": [{"path": "reviewed.txt"}],
       }


   def _assert_nothing_staged(gh: FakeGH) -> None:
       assert not (gh.root / "state" / "review").exists()


   def test_stage_refuses_fetched_head_that_differs_from_github(
       gh: FakeGH, history: History, capsys: pytest.CaptureFixture[str]
   ) -> None:
       # GitHub reports OTHER; the pull ref in origin holds history.reviewed.
       gh.json(view(STAGE_FIELDS), info(OTHER))
       # Everything after the fetch agrees with OTHER, so only the fetched-head check can refuse.
       gh.json(view(METADATA), _stage_metadata(OTHER))
       gh.json(view("comments"), {"comments": []})
       gh.json(checks(required=False), [])
       assert prm.main(["stage", REPO, NUMBER, "--clone", str(history.clone)]) == 1
       assert_refused(gh, capsys, "fetched PR head does not match GitHub")
       _assert_nothing_staged(gh)


   @pytest.mark.parametrize(
       ("head", "base"), [(OTHER, "main"), (None, "release")], ids=["head", "base"]
   )
   def test_stage_refuses_head_or_base_change_during_staging(
       gh: FakeGH,
       history: History,
       capsys: pytest.CaptureFixture[str],
       head: str | None,
       base: str,
   ) -> None:
       gh.json(view(STAGE_FIELDS), info(history.reviewed))
       gh.json(view(METADATA), _stage_metadata(head or history.reviewed, base))
       gh.json(view("comments"), {"comments": []})
       gh.json(checks(required=False), [])
       assert prm.main(["stage", REPO, NUMBER, "--clone", str(history.clone)]) == 1
       assert_refused(gh, capsys, "PR head or base changed during staging")
       _assert_nothing_staged(gh)
   ```

   → verify by: `pytest -q tests/test_pr_review_merge.py` passes (52
   tests), then the mutant check below for "fetched head" and "staging
   change": each must make at least one test fail.
   Deps: none
   Traps:
   - Red first. Before adding the tests, apply each of the two mutants to a
     scratch copy and record that the 49 existing tests still pass
     (`- 1 red:` is not required for a light step, but the Evidence line
     must show survived before and killed after).
   - Never mutate the file in the repository or the worktree. Copy
     `scripts/pr_review_merge.py` and `tests/test_pr_review_merge.py` to a
     scratch directory with the same `scripts/` and `tests/` layout and run
     there with `PYTHONPATH=<scratch>/scripts`.
   - The harness `/tmp/claude-1000/s/923992629301/scratchpad/hunt-tests/mutate.py <scratch> <python>`
     runs all 22 mutants and takes about ten minutes. It is outside the
     repository and may be gone; the table above is enough to apply a
     mutant by hand with one text replacement.
   - `FakeGH`'s teardown asserts that every `gh` call was registered. The
     answers registered after the guard are there for the mutant run; on
     the real script they are never requested, which is allowed.
   - New test functions need `-> None` and typed arguments (the mypy
     ratchet on `scripts,tests` is strict).

2. `tests/test_pr_review_merge.py`: add the three merge tests below, as
   written. Put the first after `test_rejects_unmergeable_state` (ends near
   line 442) and the other two after `test_verdict_refusals` (ends near
   line 321).

   ```python
   @pytest.mark.parametrize(
       ("after_update", "reason"),
       [
           (info(HEAD, state="CLOSED"), "must be open"),
           (info(HEAD, isDraft=True), "must be open"),
           (info(HEAD, "release"), "PR base changed since review"),
       ],
       ids=["closed", "draft", "base"],
   )
   def test_merge_rechecks_the_pr_after_update_branch(
       gh: FakeGH, capsys: pytest.CaptureFixture[str], after_update: dict[str, object], reason: str
   ) -> None:
       configure_merge(gh)
       gh.json(view(MERGE_FIELDS), info(HEAD, mergeStateStatus="BEHIND"), after_update)
       gh.respond(call("update-branch"), (0, "updated\n", ""))
       assert prm.main(merge_args(gh)) == 1
       assert_refused(gh, capsys, reason)
       assert gh.actions("update-branch") == [call("update-branch")]
       assert gh.actions("checks") == []


   def test_verdict_timestamp_without_timezone_is_ignored(
       gh: FakeGH, capsys: pytest.CaptureFixture[str]
   ) -> None:
       configure_merge(gh)
       gh.json(view("comments"), {"comments": [comment(HEAD, created="2026-12-08T12:00:00")]})
       assert prm.main(merge_args(gh)) == 1
       assert_refused(gh, capsys, "no review verdict")


   def test_later_comment_wins_when_verdict_timestamps_tie(
       gh: FakeGH, capsys: pytest.CaptureFixture[str]
   ) -> None:
       configure_merge(gh)
       tied = [comment(HEAD, id="first"), comment(HEAD, id="second", review="NOT READY")]
       gh.json(view("comments"), {"comments": tied})
       assert prm.main(merge_args(gh)) == 1
       assert_refused(gh, capsys, "NOT READY")
   ```

   → verify by: `pytest -q tests/test_pr_review_merge.py` passes (57
   tests), then the mutant check for "re-check", "timezone" and "tie":
   each must make at least one test fail.
   Deps: 1 (same file; the test count assumes step 1 is in)
   Traps:
   - Same scratch-copy rule as step 1.
   - `assert_refused` already asserts that no `gh pr merge` call was made;
     that is the assertion the three mutants break.
   - `info(HEAD, "release")` passes the base as the second positional
     argument; `info`'s first two parameters are positional-only.
   - Finish with `ruff check`, `ruff format --check` and the ratchet (see
     Tests). Do not run `ruff format` over other files.

3. `shared/factory-github/providers/github_provider.py`, `reopen_issue`
   (line 373): change
   `await gh.run(["issue", "reopen", str(n)])` to
   `await gh.run(["issue", "reopen", str(n), "-R", self._repo])`.
   `tests/test_issue_reopen.py`, `test_gh_reopens_with_the_cli` (line 67):
   change the expected calls to
   `[["issue", "reopen", "7", "-R", "acme/widgets"]]`.
   Change the test first and run it red, then the provider.
   → verify by, in an environment that has `httpx` (the module starts with
   `importorskip("httpx")`, so without it every test is skipped and proves
   nothing):
   ```bash
   uv run --no-project --with pytest --with pytest-asyncio --with httpx --with "pydantic>=2" pytest -q tests/test_issue_reopen.py
   ```
   After the test edit alone: 2 failed. After the provider edit: 11 passed.
   No test may be skipped in either run.
   Deps: none
   Traps:
   - Change only `reopen_issue`. `close_issue`, about 15 lines above, has
     the same shape and stays as it is (out of scope, Factory#4027).
   - The parametrised test also covers the failing-`gh` case; the expected
     arguments are the same in both.
   - AIFactory, PFactory, TFactory and CFactory vendor this file
     byte-exact. Do not touch them; their drift gates compare against the
     hub commit they pin.
   - After the code change run `graphify update .`. `graphify-out/` is not
     in `files:`, so leave its changes uncommitted.

## Post-merge

1. Nothing to deploy. The portals receive the `reopen_issue` change at
   their next re-vendor from the hub; no action is needed for this issue.
2. Factory#4027 tracks the six other direct `GHClient.run` calls
   without `-R` in `GitHubProvider` (`pr merge` twice, `pr close`,
   `issue create`, `issue close`, `label create`).

## Tests

```bash
pytest -q tests/test_pr_review_merge.py
uv run --no-project --with pytest --with pytest-asyncio --with httpx --with "pydantic>=2" pytest -q tests/test_issue_reopen.py
pytest -q tests/ shared/factory-common/tests/ shared/factory-sandbox/tests/ shared/factory-cli/tests/ scripts/benchmarks/
ruff check tests/test_pr_review_merge.py tests/test_issue_reopen.py shared/factory-github/providers/github_provider.py
ruff format --check scripts tests
python scripts/ratchet_lint.py --base origin/main --package scripts,tests
python scripts/ratchet_lint.py --tool mypy --base origin/main --package scripts,tests
python3 -I scripts/check_artifact_approvals.py --slug 2026-12-12-4025-merge-guard-mutants
```

All pass, and the `test_issue_reopen.py` run skips nothing (11 passed). On
this machine
`tests/e2e/unit/test_acceptance.py::test_sandboxed_pytest_reports_real_starter_and_reference`
fails on `main` too (a local sandbox limit); it is not part of this change.

Mutant check, on a scratch copy only:

```bash
M=$(mktemp -d) && mkdir -p "$M/scripts" "$M/tests"
cp scripts/pr_review_merge.py "$M/scripts/" && cp tests/test_pr_review_merge.py "$M/tests/"
python3 /tmp/claude-1000/s/923992629301/scratchpad/hunt-tests/mutate.py "$M" "$(command -v python3)"
```

Expected: 22 lines, all `KILLED`. Before this change five say `SURVIVED`.

## Rollback

Revert the squash commit on `main`. The tests go back to 49, and
`reopen_issue` again lets `gh` pick the repository from the working
directory. Nothing else depends on the change.

## Deviations

None yet.

### Evidence

The mutant runs apply one text replacement from the plan's table to a
scratch copy of `scripts/pr_review_merge.py` and run
`pytest -q tests/test_pr_review_merge.py` there.

- 1: `pytest -q tests/test_pr_review_merge.py` → 52 passed
- 1: `pytest -q tests/test_pr_review_merge.py` on the scratch copy with the fetched-head mutant, before the new tests → 49 passed (survived); after → 1 failed, 51 passed (test_stage_refuses_fetched_head_that_differs_from_github)
- 1: the same with the staging-change mutant, before → 49 passed (survived); after → 2 failed, 50 passed (test_stage_refuses_head_or_base_change_during_staging, head and base)
- O1: `pytest -q tests/test_pr_review_merge.py -k fetched_head` → 1 passed on the real script; fails with the fetched-head mutant
- O2: `pytest -q tests/test_pr_review_merge.py -k change_during_staging` → 2 passed on the real script; both fail with the staging-change mutant
- 2: `pytest -q tests/test_pr_review_merge.py` → 57 passed
- 2: `pytest -q tests/test_pr_review_merge.py` on the scratch copy with the re-check mutant, before the new tests → 52 passed (survived); after → 3 failed, 54 passed (test_merge_rechecks_the_pr_after_update_branch: closed, draft, base)
- 2: the same with the timezone mutant, before → 52 passed (survived); after → 1 failed, 56 passed (test_verdict_timestamp_without_timezone_is_ignored)
- 2: the same with the tie mutant, before → 52 passed (survived); after → 1 failed, 56 passed (test_later_comment_wins_when_verdict_timestamps_tie)
- O3: `pytest -q tests/test_pr_review_merge.py -k rechecks_the_pr_after_update_branch` → 3 passed on the real script; all fail with the re-check mutant
- O4: `pytest -q tests/test_pr_review_merge.py -k without_timezone` → 1 passed on the real script; fails with the timezone mutant
- O5: `pytest -q tests/test_pr_review_merge.py -k timestamps_tie` → 1 passed on the real script; fails with the tie mutant
- 3 red: `uv run --no-project --with pytest --with pytest-asyncio --with httpx --with "pydantic>=2" pytest -q tests/test_issue_reopen.py` after the test edit alone → 2 failed, 9 passed (test_gh_reopens_with_the_cli, both cases), none skipped
- 3: the same command after the provider edit → 11 passed, none skipped
- O6: `uv run --no-project --with pytest --with pytest-asyncio --with httpx --with "pydantic>=2" pytest -q tests/test_issue_reopen.py` → 11 passed; test_gh_reopens_with_the_cli asserts `["issue", "reopen", "7", "-R", "acme/widgets"]`
- all: `python3 mutate.py <scratch copy> <python>` (the 22-mutant harness, on a scratch copy holding the five new tests) → 22 KILLED, 0 SURVIVED
- all: `pytest -q tests/ shared/factory-common/tests/ shared/factory-sandbox/tests/ shared/factory-cli/tests/ scripts/benchmarks/` → 2170 passed, 2 skipped, 1 failed (test_sandboxed_pytest_reports_real_starter_and_reference, the local sandbox limit named under Tests)
- all: `python scripts/ratchet_lint.py --base origin/main --package scripts,tests` with and without `--tool mypy` → PASSED both; `ruff format --check scripts tests` → 185 files already formatted
- graphify: `graphify update .` ran; `graphify-out/` is left uncommitted because it is outside `files:`

### Review triage

- claude-plan r1: 4 findings
- claude-plan r1 F1 tests/test_issue_reopen.py skips without httpx, so step 3's red check could show a skip instead of a failure => fixed (plan step 3 and Tests name the uv environment and require no skips)
- claude-plan r1 F2 environment-only remark => rejected: about the reviewer's environment, not the plan
- claude-plan r1 F3 step 3 could be tiered light => rejected: four services vendor the file, so standard stays
- claude-plan r1 F4 close_issue is about 15 lines above reopen_issue, not two => fixed (plan step 3 trap)
- claude-diff r1: 0 findings
