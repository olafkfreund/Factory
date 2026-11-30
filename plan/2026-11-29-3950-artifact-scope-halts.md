---
status: approved
approved_digest: bed583f707104ff8
spec_digest: 9e5b33059e10d63a
issue: 3950
spec: spec/2026-11-29-3950-artifact-scope-halts.md
coders:
  1: coder  # pure stdlib module
  2: coder  # its tests
  3: coder  # wiring into artifact_gate.py + gate tests
reviewers:
  - codex  # plan review (agent-team default)
  - codex  # diff review: a provider other than the implementer (coder = Claude)
files:
  - scripts/artifact_scope.py
  - scripts/artifact_gate.py
  - scripts/check_artifact_approvals.py
  - tests/test_artifact_scope.py
  - tests/test_artifact_gate.py
  - docs/pipeline-and-guards.md
dependencies: []
---

# Plan: out-of-plan files and undeclared dependencies

## Approved decisions (from the spec, revised after plan review)

- Scope is **declared** in plan frontmatter: `files:` (repo-relative
  paths; `*`/`?` only in the last segment, `*` never crosses `/`; no
  `**`, no bare `*` segment, no leading `/` or `..`) and
  `dependencies:` (files whose dependency changes are intended). Both
  are inside the #3948 digest.
- Invalid entry → `bad-scope-entry`. No `files:` list → summary line
  "scope not declared; not checked", no findings.
- A deviation section may widen scope with its own `files:` list
  (`files:` line, then `- <path>` items), outside fenced code.
- Always allowed: own-slug `intent/ spec/ plan/` files, `CHANGELOG.md`.
- `out-of-plan: <file>` for any changed path (both rename sides) not
  matched.
- `undeclared-dependency: <file>` unless listed in `dependencies:`, for:
  manifest/lockfile basenames (`flake.nix`, `flake.lock`,
  `pyproject.toml`, `uv.lock`, `poetry.lock`, `requirements*.txt`,
  `package.json`, `package-lock.json`, `pnpm-lock.yaml`, `yarn.lock`,
  `go.mod`, `go.sum`, `Cargo.toml`, `Cargo.lock`); any `.hub-sha`;
  a `.github/workflows/` or `.github/actions/` file whose diff adds or
  removes a `uses:` line or a `HUB_SHA` line; any change under a
  directory containing a `.hub-sha`.
- `SCOPE_MODE = "report"` in the base copy of `artifact_gate.py`; flip
  to `"block"` after two weeks. Soak measure: each finding judged true /
  false on #3950; rate = false / judged, reported with counts before the
  flip; then the AIFactory Phase B issue.
- Template: `files:` and `dependencies:` lists, in the nixos_config PR.

## Plan review (Codex, herdr-team review member)

Five findings, all taken: unbounded globs (confirmed:
`fnmatch('scripts/e2e/stages.py', 'scripts/*.py')` is True); prose
inference gave mostly false alerts on three real plans; the dependency
rule missed `HUB_SHA` pins and vendored trees; the section-parser reuse
was unverified and lacked a fenced-heading test; the soak had no
defined measure. The first three changed the spec (revised before this
plan).

## Facts found while planning

- Depends on #3948 (`Finding`, the deviation-section splitter) and
  #3949 (`artifact_gate.py`). This branch is rebased on `main` after
  both merge. Step 1 reuses #3948's splitter; if it is private, it is
  made public in `scripts/check_artifact_approvals.py` (listed in
  `files:` above for that reason) with a fenced-heading regression test
  added to `tests/test_artifact_gate.py`'s neighbour,
  `tests/test_artifact_scope.py`.
- Glob matching: own matcher, not `fnmatch`: split both on `/`, require
  equal segment counts, compare earlier segments literally and the last
  with `fnmatch.fnmatchcase` (safe there: no `/` left in it).
- This plan declares its own `files:` and `dependencies: []` as the
  first user of the format.

## Steps

1. `scripts/artifact_scope.py` (new): `parse_scope(plan_text) ->
   Scope(files, dependencies, errors)` reading the frontmatter lists and
   deviation-section `files:` lists; `matches(entry, path) -> bool`;
   `dependency_paths(changed, diffs, head) -> set[str]`;
   `scope_findings(...)`. Docstring: the rules and the limit (it checks
   what the plan declares, not what it means).
   → verify: step 2.
   Traps: ruff/mypy ratchet; no `shell=True`; no YAML library (parse
   the two lists by line like #3948 does).

2. `tests/test_artifact_scope.py` (new): every case in the spec's
   Verification list, plus: a fake `## Deviations` heading inside a fence
   does not open a section; `files:` with an inline comment after a path.
   → verify: `pytest -q tests/test_artifact_scope.py`.

3. `scripts/artifact_gate.py`: for implementation PRs after the approval
   check, collect `git -C head diff --name-status -M -z base...head` and
   per-file diffs for `.github/workflows` and `.github/actions`, call
   `scope_findings`, append a "Scope (report only)" section to the
   summary; `"block"` mode makes findings exit 1.
   `tests/test_artifact_gate.py`: report mode exit 0 with findings
   listed; block mode (monkeypatched) exit 1; a plan without `files:`
   shows "not checked". `docs/pipeline-and-guards.md`: extend G18's row
   with one sentence on scope checks (report-only).
   → verify: `pytest -q tests/test_artifact_gate.py tests/test_artifact_scope.py`.

## Tests

```bash
pytest -q tests/
ruff check scripts/ tests/ && ruff format --check scripts/ tests/
python scripts/ratchet_lint.py --tool mypy --base origin/main --package scripts,tests
```

## Rollback

Revert the squash commit; the gate returns to approval checks only.
Plans that declared `files:` keep an inert list.

## Deviations

- Step 1: three helpers in `scripts/check_artifact_approvals.py` are public
  now: `_split` renamed to `split_frontmatter`, the inline comment strip
  extracted as `strip_comment`, and new `deviation_lines` (the section
  scanner became `_scan`, also returning which lines are code or comment).
  Hashing is unchanged.
- Step 1: `artifact_scope.changed_paths` (not in the plan) parses
  `git diff --name-status -M -z`, so the rename rule is tested in the pure
  module; step 3 should call it.
- Step 1: the signature is `scope_findings(plan_text, changed, diffs, head,
  slug)`; `head` is needed for the `.hub-sha` directory rule, which also
  counts a pin file the PR removes.
- Step 3: `diffs` needs an entry for every changed `.github/workflows/` and
  `.github/actions/` path, both rename sides included; a missing one raises
  `KeyError` rather than passing.
- Step 3: the per-file diffs also use `--literal-pathspecs` (a path is not a
  glob), `--no-renames` (both rename sides get a diff) and `--text` (a
  `.gitattributes` in the PR head cannot hide a pin change as binary).
- Diff review round 1: a changed line in a workflow or action file counts as
  a dependency change when it contains the word `uses`, an `@` or `HUB_SHA`
  (replaces "adds or removes a `uses:` or `HUB_SHA` line").
- Diff review round 1: git output for the scope check is decoded strictly. In
  report mode a scope-collection error adds "Scope (report only): unavailable"
  and keeps the approval verdict; in block mode it exits 2.
- Diff review round 1: the checker's comment scanner follows every `<!--` and
  `-->` on a line. No recorded digest changed.
- Manager: `HUB_SHA` is matched on word boundaries so `$GITHUB_SHA` is not a
  pin change (worker found it in `fides-change-gate.yml`); test added.
- Owner decision 2026-11-30 ("finish what is left. Approved continue"): the
  flip to `"block"` happens after one day, not two weeks. Soak evidence at
  the flip, judged on #3950: 11 gate runs; scope findings 0 (4 runs on plans
  declaring `files:`, 2 runs "not declared"), so the false-positive rate is
  0 of 0 judged and gives no evidence either way. Block mode only affects
  plans that declare `files:`. The same PR makes the gate a required check
  (#3949's follow-up), because both edit G18's row; that widens this plan's
  scope:
  `test_scope_sees_both_sides_of_a_workflow_rename_despite_head_attributes`
  relied on the report default; it now sets report mode itself.
  `tests/test_branch_protection_intent.py` pins Factory `main`'s contexts and
  gains the gate.
  files:
  - scripts/apply_branch_protection.sh
  - plan/2026-11-29-3949-artifact-pr-gate.md
  - tests/test_branch_protection_intent.py
