---
status: approved
issue: 3950
intent: intent/2026-11-29-3950-artifact-scope-halts.md
---

# Spec: out-of-plan files and undeclared dependencies

## Design

**Function** `scope_findings(plan_text, changed, workflow_diffs) ->
list[Finding]` in `scripts/artifact_scope.py`, stdlib only.

- **Plan files**: every backticked path in the plan's `## Steps` section
  and in any `## Deviation…` section (`` `[^`\s]+/[^`\s]*` `` or a bare
  filename with an extension), plus `files:` lists. Paths may be globs
  (`fnmatch`). Paths in prose outside those sections do not count.
- **Always allowed**: `intent/`, `spec/`, `plan/` files of the PR's own
  slug; `CHANGELOG.md`.
- **Out-of-plan**: a changed file (both sides of a rename) matching no
  plan path → finding `out-of-plan: <file>`.
- **Dependencies**: a changed file whose name is a manifest or lockfile
  (`flake.nix`, `flake.lock`, `pyproject.toml`, `uv.lock`,
  `poetry.lock`, `requirements*.txt`, `package.json`,
  `package-lock.json`, `pnpm-lock.yaml`, `yarn.lock`, `go.mod`,
  `go.sum`, `Cargo.toml`, `Cargo.lock`), or a `.github/workflows/` or
  `.github/actions/` file whose diff adds or removes a `uses:` line →
  finding `undeclared-dependency: <file>` unless the plan has a
  `## Dependencies` section that names that file (or says why). A
  dependency file is also checked for out-of-plan.
- Fix text in each finding: "add it to a step or a `## Deviations` entry
  in the plan, or revert it"; for dependencies "declare it under
  `## Dependencies`".

**Wiring** — `scripts/artifact_gate.py` (#3949) calls it for
implementation PRs after the approval check, passing the plan text from
the head tree, `git diff --name-status -M` and the workflow file diffs.
Mode is a constant in the base copy: `SCOPE_MODE = "report"` writes the
findings to the job summary and does not change the exit code;
`"block"` makes them failures. Flipping it is a one-line PR after the
soak.

**Soak** — two weeks in report mode from merge. False positives are
recorded on #3950 as they appear (PR, file, why it was legitimate).
Then flip to block, and file the AIFactory Phase B issue with the rate
and the function to port.

**Template** — the plan template gains an optional `## Dependencies`
section ("none" or one line per change with reason) and the rule "a
step line names every file it changes". Goes in the nixos_config PR.

## Alternatives rejected

- Parsing lockfile contents to find what changed: a changed lockfile
  without a declaration is enough to stop; parsing adds code for no
  better decision.
- Counting any path anywhere in the plan: prose mentions ("see
  `docs/x.md`") would whitelist files the plan never meant to change.
- Blocking from day one: unknown false-positive rate; existing plans do
  not all name every file.
- Running in AIFactory first: one place to tune, and this repo's PRs are
  the ones that carry `plan/` files.

## Risks

- Plans that describe files in prose only produce noise in report mode.
  That is the point of the soak; the template rule fixes new plans.
- Generated files (e.g. `committed output matches inputs` outputs) not
  named by a step: the plan must name them; report mode shows how often
  that bites.

## Verification

- `pytest tests/test_artifact_scope.py`: file in a step passes; file not
  in plan → out-of-plan; glob match passes; file only in a
  `## Deviations (…)` section passes; file only in prose outside Steps →
  out-of-plan; `uv.lock` change without `## Dependencies` →
  undeclared-dependency; with it → passes; workflow `uses:` SHA change
  without declaration → finding; workflow change with no `uses:` line
  changed → no dependency finding; rename counts both paths; own slug
  artifacts and `CHANGELOG.md` pass.
- `tests/test_artifact_gate.py` gains: report mode keeps exit 0 and
  writes the findings to the summary; block mode exits 1.
- Live: the gate's summary on the next real implementation PR lists its
  scope findings.
