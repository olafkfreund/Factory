---
status: draft
issue: 3950
spec: spec/2026-11-29-3950-artifact-scope-halts.md
coders:
  1: coder  # pure stdlib function
  2: coder  # its tests
  3: coder  # wiring into artifact_gate.py + gate tests
reviewers:
  - codex  # plan review (agent-team default)
  - codex  # diff review: a provider other than the implementer (coder = Claude)
---

# Plan: out-of-plan files and undeclared dependencies

## Approved decisions (from the spec)

- `scripts/artifact_scope.py`, stdlib, pure
  `scope_findings(plan_text: str, changed: list[Change],
  workflow_diffs: dict[str, str], slug: str) -> list[Finding]`, where
  `Change` is `(status, path, old_path | None)` from
  `git diff --name-status -M`.
- Plan files = backticked paths (containing `/` or a filename with an
  extension) and `files:` list items inside `## Steps` and any
  `## Deviation…` section (level-2 headings, outside fenced code — the
  same section rule as #3948). Globs via `fnmatch`. Prose elsewhere does
  not count.
- Always allowed: the PR's own `intent/ spec/ plan/<slug>.md`;
  `CHANGELOG.md`.
- `out-of-plan: <file>` for any changed path (both rename sides) not
  matched.
- `undeclared-dependency: <file>` for a changed manifest/lockfile
  (`flake.nix`, `flake.lock`, `pyproject.toml`, `uv.lock`,
  `poetry.lock`, `requirements*.txt`, `package.json`,
  `package-lock.json`, `pnpm-lock.yaml`, `yarn.lock`, `go.mod`,
  `go.sum`, `Cargo.toml`, `Cargo.lock`, matched on basename) or a
  `.github/workflows/` / `.github/actions/` file whose diff adds or
  removes a line matching `^[+-]\s*(-\s*)?uses:`, unless a
  `## Dependencies` section names the file.
- Fix text per finding as in the spec.
- `SCOPE_MODE = "report"` constant in the base copy of
  `artifact_gate.py`: findings go to the summary, exit code unchanged;
  `"block"` makes them failures. Flip after two weeks; false positives
  logged on #3950; then file the AIFactory Phase B issue.
- Template edits (`## Dependencies`, "a step names every file it
  changes") go in the nixos_config PR.

## Facts found while planning

- Depends on #3948 (section rule, `Finding`) and #3949
  (`artifact_gate.py`, its `run()` and summary). This branch is rebased
  on `main` after both merge; implementation starts only then. Reuse
  #3948's deviation-section splitter instead of a second copy (import
  it; if it is private, make it public in this PR).
- The spec's test list is carried into step 2 unchanged.

## Steps

1. `scripts/artifact_scope.py` (new): `plan_paths(plan_text) -> set[str]`,
   `dependency_files(changed, workflow_diffs) -> set[str]`,
   `declared(plan_text) -> set[str]` (paths named in `## Dependencies`),
   `scope_findings(...)`. Docstring states the two rules and the limit
   (only what the plan names, not what it means).
   → verify: step 2.
   Traps: ruff/mypy ratchet; no `shell=True`.

2. `tests/test_artifact_scope.py` (new): file in a step passes; not in
   plan → out-of-plan; glob passes; file only in a
   `## Deviations (recorded with the code)` section passes; file only in
   prose outside Steps → out-of-plan; a path inside a fenced block under
   Steps still counts (it is in Steps), a path in a fence outside Steps
   does not; `uv.lock` without `## Dependencies` → undeclared; with it →
   passes; workflow `uses:` SHA change undeclared → finding; workflow
   change without a `uses:` line → no dependency finding; rename counts
   both paths; own-slug artifacts and `CHANGELOG.md` pass.
   → verify: `pytest -q tests/test_artifact_scope.py`.

3. `scripts/artifact_gate.py`: for implementation PRs after the approval
   check, collect `git -C head diff --name-status -M -z base...head` and
   `git -C head diff base...head -- .github/workflows .github/actions`
   (per file), call `scope_findings`, append a "Scope (report only)"
   section to the summary; in `"block"` mode, findings set exit 1.
   `tests/test_artifact_gate.py`: report mode keeps exit 0 and lists
   findings; block mode (monkeypatched constant) exits 1.
   → verify: `pytest -q tests/test_artifact_gate.py tests/test_artifact_scope.py`.

## Tests

```bash
pytest -q tests/
ruff check scripts/ tests/ && ruff format --check scripts/ tests/
python scripts/ratchet_lint.py --tool mypy --base origin/main --package scripts,tests
```

Live: the gate summary of the next implementation PR shows a Scope
section. Soak log on #3950; flip PR after two weeks.

## Rollback

Revert the squash commit; the gate returns to approval checks only.
