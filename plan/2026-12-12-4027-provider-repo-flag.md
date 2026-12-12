---
status: approved
approved_digest: c56982897125e137
spec_digest: 1c75800dbe68b833
issue: 4027
spec: spec/2026-12-12-4027-provider-repo-flag.md
tiers:
  1: "standard — seven one-line changes to merge, close and create calls in the shared GitHub provider that four services vendor, with one regression test per call"
reviewers:
  - claude (plan) # the step is standard, so the plan gets a review; in this batch the manager (Opus) reviews
  - claude (diff) # the manager (Opus) reviews the diff; the implementer is a separate Fable session
files:
  - plan/2026-12-12-4027-provider-repo-flag.md
  - shared/factory-github/providers/github_provider.py
  - tests/test_github_provider_repo_flag.py
dependencies: []
---

# Plan: GitHubProvider's direct gh calls act on the provider's repository

Everything needed is on this page. Factory, branch
`fix/4027-provider-repo-flag`, base `main`. One session does the one step;
nothing is handed off.

## Decisions carried from the spec

- **Where:** `shared/factory-github/providers/github_provider.py`, the
  seven direct `self._gh_client.run(...)` calls in `merge_pr`,
  `enable_auto_merge`, `close_pr`, `create_issue`, `close_issue`,
  `create_label` and `list_labels`.
- **What:** each command gets `"-R", self._repo` as its last two
  arguments, inline, the shape #4028 gives `reopen_issue`. No helper
  method, no call to the client's private `_add_repo_flag`.
- **Unchanged:** `GHClient.run`, the two `gh api graphql` calls, every
  existing flag and its order, the error handling and the return values.
- **Test:** a new file `tests/test_github_provider_repo_flag.py`, one
  parametrised test with one case per method, asserting the exact argument
  list. It uses `asyncio.run` and a fake client with only `run`, so it
  needs no `httpx` and no pytest plugin and cannot be skipped.
- **Out of scope:** the five `GHClient` `issue_*` helpers without `-R` and
  the `gh api` helpers that use the `{owner}/{repo}` placeholder
  (Factory#4029).
- **Portals:** AIFactory, PFactory, TFactory and CFactory re-vendor the
  file after the merge; that is outcome O3 and is post-merge.

## Done when

| Outcome | Proven by | When |
|---|---|---|
| O1 Each of the seven calls passes -R with the provider's repo, and one test per call asserts the exact arguments | tests/test_github_provider_repo_flag.py: seven cases, all failing before the provider change and passing after | pre-merge |
| O2 Nothing else about the seven methods changes | the seven expected argument lists hold every existing flag in order; tests/test_issue_reopen.py, tests/test_provider_comments.py and tests/test_provider_protocol_split.py pass unchanged; the hub pytest command passes | pre-merge |
| O3 AIFactory, PFactory, TFactory and CFactory carry the changed file and their drift gates pass | each portal's re-vendor pull request shows factory-github drift green against the new hub commit | post-merge |

## Steps

1. Create `tests/test_github_provider_repo_flag.py` with the content
   below, as written, and run it: all seven cases must fail. Then make the
   seven edits in `shared/factory-github/providers/github_provider.py`
   (line numbers are from `main` at `97991187`):

   - `merge_pr` (line 207): `cmd.append("--yes")` becomes
     `cmd.extend(["--yes", "-R", self._repo])`.
   - `close_pr` (line 224): `["pr", "close", str(pr_number)]` becomes
     `["pr", "close", str(pr_number), "-R", self._repo]`.
   - `enable_auto_merge` (after line 246, the last `cmd.append("--squash")`
     of the `if`/`elif`/`else`, before `try:`): add
     `cmd.extend(["-R", self._repo])`.
   - `create_issue` (before line 342,
     `result = await self._gh_client.run(cmd)`): add
     `cmd.extend(["-R", self._repo])`.
   - `close_issue` (line 361): `["issue", "close", str(n)]` becomes
     `["issue", "close", str(n), "-R", self._repo]`.
   - `create_label` (after line 513, `cmd.append("--force")`): add
     `cmd.extend(["-R", self._repo])`.
   - `list_labels` (lines 519-526): add `"-R",` and `self._repo,` as the
     last two items of the argument list, after
     `"name,color,description",`.

   The test file:

   ```python
   """GitHubProvider names its repository on every direct gh call (Factory#4027)."""

   from __future__ import annotations

   import asyncio
   from collections.abc import Callable, Coroutine
   from types import SimpleNamespace
   from typing import Any

   import pytest

   # tests/conftest.py puts shared/factory-github on sys.path.
   from providers.github_provider import GitHubProvider
   from providers.protocol import LabelData

   REPO = "acme/widgets"
   ISSUE_URL = "https://github.com/acme/widgets/issues/9\n"


   class _FakeGh:
       def __init__(self) -> None:
           self.calls: list[list[str]] = []

       async def run(self, args: list[str]) -> Any:
           self.calls.append(args)
           return SimpleNamespace(stdout=ISSUE_URL if args[:2] == ["issue", "create"] else "[]")


   Call = Callable[[GitHubProvider], Coroutine[Any, Any, object]]

   CASES: list[tuple[str, Call, list[str]]] = [
       (
           "merge_pr",
           lambda p: p.merge_pr(7, "squash", "Release"),
           ["pr", "merge", "7", "--squash", "--subject", "Release", "--yes"],
       ),
       ("close_pr", lambda p: p.close_pr(7), ["pr", "close", "7"]),
       (
           "enable_auto_merge",
           lambda p: p.enable_auto_merge(7),
           ["pr", "merge", "7", "--auto", "--squash"],
       ),
       (
           "create_issue",
           lambda p: p.create_issue("Title", "Body", ["bug"], ["octocat"]),
           [
               *["issue", "create", "--title", "Title", "--body", "Body"],
               *["--label", "bug", "--assignee", "octocat"],
           ],
       ),
       ("close_issue", lambda p: p.close_issue("7"), ["issue", "close", "7"]),
       (
           "create_label",
           lambda p: p.create_label(LabelData(name="bug", color="ff0000", description="Broken")),
           ["label", "create", "bug", "--color", "ff0000", "--description", "Broken", "--force"],
       ),
       (
           "list_labels",
           lambda p: p.list_labels(),
           ["label", "list", "--json", "name,color,description"],
       ),
   ]


   @pytest.mark.parametrize(("call", "args"), [case[1:] for case in CASES], ids=[c[0] for c in CASES])
   def test_direct_gh_call_names_the_provider_repository(
       monkeypatch: pytest.MonkeyPatch, call: Call, args: list[str]
   ) -> None:
       async def fetched(_self: GitHubProvider, number: str) -> str:
           return number  # create_issue reads the new issue back; that read is not under test

       monkeypatch.setattr(GitHubProvider, "fetch_issue", fetched)
       gh = _FakeGh()
       asyncio.run(call(GitHubProvider(_repo=REPO, _gh_client=gh)))
       assert gh.calls == [[*args, "-R", REPO]]
   ```

   → verify by:
   ```bash
   uv run --no-project --with pytest --with pytest-asyncio --with httpx --with "pydantic>=2" pytest -q tests/test_github_provider_repo_flag.py tests/test_issue_reopen.py tests/test_provider_comments.py tests/test_provider_protocol_split.py
   ```
   Expected after the test file alone: 7 failed, all in the new file.
   Expected after the provider edits: no failure and no skip (65 passed on
   `main` at `97991187`).
   Deps: none
   Traps:
   - Red first, and record it as `- 1 red:`. A case that passes before the
     provider edit means its expected list is wrong.
   - Rebase onto `origin/main` before the first push if #4028 has merged.
     #4028 changes only `reopen_issue` and `tests/test_issue_reopen.py`;
     leave `reopen_issue` exactly as #4028 wrote it. After the first push,
     merge `origin/main` instead; never force-push.
   - Do not change `close_pr`'s or `close_issue`'s comment path; the
     comment goes through `add_comment`, which is a client helper.
   - Do not reformat the file. `ruff check` on it reports seven findings
     that are already on `main`, and the portals vendor it byte-exact, so
     an unrelated formatting change would spread to four repositories.
   - The new test needs `-> None` and typed arguments; the mypy ratchet on
     `scripts,tests` is strict. Run that ratchet where pytest is importable,
     for example
     `uv run --python 3.11 --with 'mypy==1.18.2' --with types-PyYAML --with 'pydantic>=2' --with pytest python scripts/ratchet_lint.py --tool mypy --base origin/main --package scripts,tests`.
     The system mypy cannot see pytest and reports a false
     `untyped-decorator` error on the parametrised test.
   - After the code change run `graphify update .`. `graphify-out/` is not
     in `files:`, so leave its changes uncommitted.
   - The PR says `Refs #4027`, not `Closes`, because O3 is post-merge.

## Post-merge

1. In each of AIFactory, PFactory, TFactory and CFactory, one pull request
   against `dev`: copy `shared/factory-github/providers/github_provider.py`
   from the hub at the merge commit, byte for byte, over
   `apps/backend/runners/github/providers/github_provider.py`, and set the
   pinned hub commit in `.github/workflows/factory-github-drift.yml` to the
   merge commit. If the portal's copy of other files in the layer is
   behind the hub, the drift gate names them; re-vendor those too in the
   same pull request. O3 is proven when all four drift gates are green.
2. Post the O3 line as a checklist on #4027 and close the issue when it is
   ticked.

## Tests

```bash
uv run --no-project --with pytest --with pytest-asyncio --with httpx --with "pydantic>=2" pytest -q tests/test_github_provider_repo_flag.py tests/test_issue_reopen.py tests/test_provider_comments.py tests/test_provider_protocol_split.py
pytest -q tests/ shared/factory-common/tests/ shared/factory-sandbox/tests/ shared/factory-cli/tests/ scripts/benchmarks/
ruff check tests/test_github_provider_repo_flag.py
ruff format --check scripts tests
python scripts/ratchet_lint.py --base origin/main --package scripts,tests
python scripts/ratchet_lint.py --tool mypy --base origin/main --package scripts,tests
python3 scripts/check_factory_github_drift.py --self-test
python3 -I scripts/check_artifact_approvals.py --slug 2026-12-12-4027-provider-repo-flag
```

All pass, with no skipped test in the first command. On this machine
`tests/e2e/unit/test_acceptance.py::test_sandboxed_pytest_reports_real_starter_and_reference`
fails on `main` too (a local sandbox limit); it is not part of this change.

## Rollback

Revert the squash commit on `main`. The seven calls again let `gh` pick
the repository from the working directory. A portal that has already
re-vendored reverts its own re-vendor pull request and pin.

## Deviations

None yet.

### Evidence

- 1 red: `uv run --no-project --with pytest --with pytest-asyncio --with httpx --with "pydantic>=2" pytest -q tests/test_github_provider_repo_flag.py tests/test_issue_reopen.py tests/test_provider_comments.py tests/test_provider_protocol_split.py` with the test file added and the provider untouched → 7 failed, 58 passed; the seven failures are the seven cases of test_direct_gh_call_names_the_provider_repository
- 1: the same command after the seven provider edits → 65 passed, none skipped
- O1: `pytest -q tests/test_github_provider_repo_flag.py` → 7 passed (merge_pr, close_pr, enable_auto_merge, create_issue, close_issue, create_label, list_labels)
- O2: `pytest -q tests/ shared/factory-common/tests/ shared/factory-sandbox/tests/ shared/factory-cli/tests/ scripts/benchmarks/` → 2207 passed, 2 skipped, 1 failed (test_sandboxed_pytest_reports_real_starter_and_reference, the local sandbox limit named under Tests)
- O2: `python3 scripts/check_factory_github_drift.py --self-test` → SELF-TEST OK
- 1: `python scripts/ratchet_lint.py --base origin/main --package scripts,tests` with and without `--tool mypy`, in the uv environment the Trap names → PASSED both; `ruff format --check scripts tests` → 187 files already formatted
- graphify: `graphify update .` ran; `graphify-out/` is left uncommitted because it is outside `files:`

### Review triage

- claude-plan r1: 4 findings
- claude-plan r1 F1 the system mypy reports a false untyped-decorator error on the new test => fixed (plan step 1 Trap names an environment with pytest for the mypy ratchet)
- claude-plan r1 F2 the reopen_issue shape comes from #4028, not #4025 => fixed (plan Decisions wording)
- claude-plan r1 F3 close_issue takes an IssueRef, so the case should pass "7" => fixed (plan step 1 test)
- claude-plan r1 F4 tier confirmation: standard stays => rejected: a confirmation, nothing to change
- claude-diff r1: 1 finding
- claude-diff r1 F1 graphify-out/ has uncommitted changes in the worktree => rejected: left uncommitted as the plan's Trap says; not in the PR
