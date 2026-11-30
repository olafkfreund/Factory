---
status: approved
approved_digest: 88950c5a52d57be8
spec_digest: 3bb5454d81ea2f4c
issue: 3949
spec: spec/2026-11-29-3949-artifact-pr-gate.md
coders:
  1: coder  # stdlib script on top of the #3948 checker
  2: coder  # its tests
  3: coder  # workflow, reviewed line by line by the manager
  4: coder  # doc row
reviewers:
  - codex  # plan review (agent-team default)
  - codex  # diff review: a provider other than the implementer (coder = Claude)
files:
  - scripts/artifact_gate.py
  - tests/test_artifact_gate.py
  - .github/workflows/artifact-gate.yml
  - docs/pipeline-and-guards.md
dependencies:
  - .github/workflows/artifact-gate.yml  # new workflow pins actions/checkout by SHA
---

# Plan: base-branch artifact gate on PRs

## Approved decisions (from the spec, revised after plan review)

- **`pull_request_target`** to `main` (opened, synchronize, reopened,
  edited), so GitHub runs the base branch's copy of
  the workflow and a PR cannot replace the job behind the required
  check name. Job name exactly `artifact gate (base-branch rules)`;
  `permissions: contents: read`; no secrets;
  `timeout-minutes: 10`.
- Safe-`pull_request_target` rules: head checked out into `head/` as
  data only (`persist-credentials: false`, `fetch-depth: 0`); nothing
  from `head/` is executed, imported, sourced or installed; only base
  code runs, and it only runs `git` against `head/`; PR strings reach the
  script only through `env:`.
- Bootstrap: the PR adding the workflow gets no run (the base has no
  workflow yet). Stated in the PR.
- The script loads `check_artifact_approvals` by inserting
  `Path(__file__).resolve().parent` at `sys.path[0]` (with `-I` Python
  adds no script directory: confirmed by the review).
- Artifact path = `^(intent|spec|plan)/\d{4}-\d{2}-\d{2}-\d+-[a-z0-9-]+\.md$`
  and a regular file in head (or deleted). Other files in those folders
  are implementation files. Deleting an approved artifact is always a
  finding. Both rename sides are classified (`--name-status -M -z`).
- Classes in order: dependency bot (`dependabot[bot]` author) → pass;
  dependency-bot also requires every changed path to be a dependency
  file; mechanical exemption (only `flake.lock` modified as a regular
  file, or exactly one modified file with one added and one removed
  line, outside `scripts/`, `shared/`, `apis/`, `.github/workflows/`,
  not an artifact) → pass; no label exemption (revised after the diff
  review); artifact-only → approval check on every touched slug, drafts fine;
  implementation → slug required.
- Slug: head ref `^[a-z]+/(\d+)-[a-z0-9-]+$` gives issue `n`; every
  plan link in the body must name a `plan/*-<n>-*.md` slug and exactly
  one plan for `n` must exist in head. Ref without an issue → body must
  link exactly one plan. Conflicts or none → fail with the fix text.
- Implementation check: that plan is `approved` and the base checker
  reports no findings; every other touched slug is checked too.
- Summary to `$GITHUB_STEP_SUMMARY`, exit 0 / 1 / 2. Not required on day
  one; follow-up PR adds it to the Factory CHECKS row after a week.
- Guard row G18 incl. its limits (no proof of who approved, #611).

## Plan review (Codex, herdr-team review member)

Seven findings, all taken. Critical: under `pull_request` the PR
controls the YAML behind the required check name (confirmed; now
`pull_request_target`). High: `-I` adds no script directory (confirmed,
explicit insert); a body link to another issue's plan passed (now bound
to the branch's issue); classification by folder only (now canonical
names, deletions, renames); label presence survived pushes (now must be
newer than the head commit). Medium: no test of the entry point and
label projection; missing deviation-edit and Dependabot cases. Claims
"no PR template" (verified: `.github/` has none) and "REVIEWS=0" (the
Factory row, `apply_branch_protection.sh:214`) were checked by the
planner.

## Facts found while planning

- `check_artifact_approvals.check(root: Path, slug: str | None)
  -> list[Finding]` comes from #3948. This branch is rebased on `main`
  after #3948 merges; implementation starts only then.
- The workflow passes the author as `PR_AUTHOR`
  (`github.event.pull_request.user.login`). No API call and no token are
  needed.
- No PR template exists; nothing to edit there.

## Steps

1. `scripts/artifact_gate.py` (new). Docstring with Usage, Exit codes
   and the safe-`pull_request_target` rules. Functions:
   `changes(head, base_sha, head_sha) -> list[Change]`;
   `is_artifact(path, head) -> bool`; `classify(...) -> str`;
   `resolve_slug(body, head_ref, head) -> str` (raises `GateError` with
   the fix text); `run(env) -> tuple[int, list[str]]`; `main()`. Validate SHAs
   `^[0-9a-f]{40}$`, author =
   `^[A-Za-z0-9-]+(\[bot\])?$`; else exit 2. The body is only
   regex-searched; only matched slugs are echoed.
   → verify: step 2.
   Traps: ruff/mypy ratchet; subprocess with list args, never
   `shell=True` (security sinks gate).

2. `tests/test_artifact_gate.py` (new), temp git repos in `tmp_path`,
   every case in the spec's Verification list, plus: the entry-point
   test runs `python3 -I <base>/scripts/artifact_gate.py` in a
   subprocess where base and head carry different
   `check_artifact_approvals.py` copies (head's copy would pass
   everything) and asserts the base verdict.
   → verify: `pytest -q tests/test_artifact_gate.py`.

3. `.github/workflows/artifact-gate.yml` (new) per the decisions:
   checkout base SHA into `base/`, head SHA into `head/`, then one step
   `python3 -I base/scripts/artifact_gate.py` with env `PR_BODY`,
   `PR_AUTHOR`, `HEAD_REF`, `BASE_SHA`, `HEAD_SHA`, `HEAD_DIR=head`. Header comment: what it
   checks, why `pull_request_target` and the three safety rules, #3949.
   → verify: `actionlint .github/workflows/artifact-gate.yml`, and
   `grep -nE 'head/[^ ]*\.(py|sh)|run: *\./head|source head' .github/workflows/artifact-gate.yml`
   prints nothing.
   Traps: `${{ }}` only in `env:`, `with:` and `if:`; security-lint and
   CodeQL (actions) scan it; CodeQL may flag `pull_request_target` +
   checkout of head — if it does, the alert is dismissed with the three
   rules as the reason, not suppressed in code.

4. `docs/pipeline-and-guards.md`: row G18 after G17, stating what a
   green verdict certifies, that fork PRs get a red check, and that
   there is no label exemption.
   → verify: table column count unchanged.

## Tests

```bash
pytest -q tests/test_artifact_gate.py tests/
ruff check scripts/ tests/ && ruff format --check scripts/ tests/
python scripts/ratchet_lint.py --tool mypy --base origin/main --package scripts,tests
actionlint .github/workflows/artifact-gate.yml
```

Live: no run on this PR (bootstrap). The next PR after merge shows a
verdict; record it on #3949.

## Rollback

Revert the squash commit. Nothing is required yet.

## Deviations

- A one-line change to a canonically named artifact is not `mechanical`: it
  falls to `artifact`, so editing an approved file by one line is still checked.
- Manager decision: besides `flake.lock`-only, `mechanical` needs exactly one
  changed file with status M, one added and one removed line, outside the code
  folders. Two files, an added empty file or a mode-only change do not qualify.
- A symlinked artifact of a checked slug is a finding (the checker follows
  symlinks).
- `classify` also takes the head directory, and the end-to-end test copies
  `selftest_report.py` into `base/` with the two scripts.
- Not covered by the plan, left fail-closed: `actions/checkout` v7 refuses fork
  PR code under `pull_request_target` without `allow-unsafe-pr-checkout`, so
  fork PRs get a red check. Noted in the workflow header and row G18.
- Manager decision (diff review 1): the label exemption is removed (class,
  event fetch, `GITHUB_TOKEN`, `pull-requests: read`, `PR_LABELS`, `PR_NUMBER`,
  the `labeled`/`unlabeled` triggers and the `artifact:exempt` label), because
  a committer timestamp cannot prove push order. `.github/labels.yml` is unchanged.
- Manager decision (diff review 1): `dependency-bot` also needs every changed
  path to be a dependency file.
- Manager decision (diff review 1): `flake.lock` is mechanical only when
  modified and a regular file. The regular-file rule also covers the one-line
  case, so a retargeted symlink is not mechanical.
- Round-2 diff review (Codex) fix, by the manager: a dependency-bot PR's
  workflow/action changes count only when every changed line is a
  `uses:` pin (`uses_only()`); `.github/dependabot.yml` is no longer a
  dependency file. Review rounds capped at 2: covered by new tests, not a
  third review.
- Follow-up after the first live runs (manager): one issue may carry
  several plans (issue 3939 has two; PR #3959 got a false red). The
  branch's issue now selects its plans; with more than one, the PR body
  must link exactly one of them. The "no plan" message no longer tells
  the author to add a plan when one exists.
- Owner decision 2026-11-30: the gate became a required check on Factory
  `main` after one day instead of a week, in the #3950 block-mode PR (both
  edit G18). Evidence then: 11 runs, 9 pass, 2 failures, both the #3959
  false positive fixed by #3960; no wrong verdict since.
  Consequences accepted with it (diff review): fork PRs, which the head
  checkout refuses, can no longer merge until fork handling is decided;
  the owner is the only contributor, so none are expected. GitHub credits
  the check to the PR head commit (#3966: check run on head `e77dcfc`), so
  the required context matches. Rollback: drop the context from the
  Factory row and rerun `apply_branch_protection.sh --apply --repo Factory`.
