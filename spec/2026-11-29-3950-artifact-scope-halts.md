---
status: approved
approved_digest: 9e5b33059e10d63a
intent_digest: 99e25448ea0e0c52
issue: 3950
intent: intent/2026-11-29-3950-artifact-scope-halts.md
---

# Spec: out-of-plan files and undeclared dependencies

## Design

Revised after the Codex plan review (2026-11-29): inferring files from
plan prose flagged planned edits in all three sampled plans (bare
filenames, brace lists, directory names) and let `*/*` authorise the
whole repo. The plan now **declares** its scope.

**Declaration** — two optional plan frontmatter lists, covered by the
#3948 digest (editing them after approval voids the approval):

```yaml
files:          # repo-relative paths this plan may change
  - scripts/artifact_scope.py
  - tests/test_artifact_scope*.py
dependencies:   # manifests, lockfiles, pins this plan may change, with why
  - flake.lock  # nixpkgs bump for ruff 0.15
```

- Paths are repo-relative. A glob may use `*` and `?` in the **last
  segment only**; `*` never crosses `/`; no `**`, no `*` segment on its
  own, no leading `/` or `..`. Invalid entries are findings
  (`bad-scope-entry`), never silently widened.
- A plan with no `files:` list gets one summary line "scope not
  declared; not checked" and no findings. Old plans are therefore never
  flagged; new plans opt in through the template.
- Deviation sections may add paths in the same syntax under a line
  `files:` followed by `- <path>` items (so recorded deviations widen
  scope explicitly).

**Function** `scope_findings(plan, changed, diffs, slug) ->
list[Finding]` in `scripts/artifact_scope.py`, stdlib only.

- **Always allowed**: the PR's own `intent/ spec/ plan/<slug>.md`;
  `CHANGELOG.md`.
- **Out-of-plan**: a changed path (both rename sides) matching no
  `files:` entry → `out-of-plan: <file>`.
- **Dependency changes**, each needing a `dependencies:` entry naming
  the file → else `undeclared-dependency: <file>`:
  - manifest or lockfile basenames: `flake.nix`, `flake.lock`,
    `pyproject.toml`, `uv.lock`, `poetry.lock`, `requirements*.txt`,
    `package.json`, `package-lock.json`, `pnpm-lock.yaml`, `yarn.lock`,
    `go.mod`, `go.sum`, `Cargo.toml`, `Cargo.lock`;
  - any `.hub-sha` file (a vendored-standards pin);
  - a `.github/workflows/` or `.github/actions/` file whose diff adds or
    removes a `uses:` line or a line setting `HUB_SHA`;
  - any change under a directory that contains a `.hub-sha` file (a
    vendored copy; edits belong in the hub).
- Fix text per finding: "add it to the plan's `files:` (or a deviation's
  `files:`) or revert it"; for dependencies "declare it under
  `dependencies:`".

**Measure** — during the soak each finding on a real PR is judged on
#3950 as *true* (change really was outside the plan) or *false* (the
plan meant it). The false-positive rate is false / all judged findings,
reported with both counts before the flip to block.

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

**Template** — the plan template gains the `files:` and
`dependencies:` frontmatter lists. Goes in the nixos_config PR.

## Alternatives rejected

- Parsing lockfile contents to find what changed: a changed lockfile
  without a declaration is enough to stop; parsing adds code for no
  better decision.
- Inferring files from step prose (first version): mostly false alerts
  on real plans, and unbounded globs (plan review).
- Counting any path anywhere in the plan: prose mentions would
  whitelist files the plan never meant to change.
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

- `pytest tests/test_artifact_scope.py`: declared file passes; undeclared
  → out-of-plan; last-segment glob passes; `*`, `**`, `*/*`, `../x`,
  `/x` entries → bad-scope-entry; `scripts/*.py` does not match
  `scripts/e2e/stages.py`; deviation `files:` widens scope; no `files:`
  → not checked, no findings; `uv.lock` change without `dependencies:`
  → undeclared; with it → passes; `.hub-sha` change → dependency;
  workflow `uses:` SHA change and `HUB_SHA` change → dependency;
  workflow change with neither → none; change under a vendored
  directory → dependency; composite action under `.github/actions/`
  with a `uses:` change → dependency; rename counts both paths; own-slug
  artifacts and `CHANGELOG.md` pass; a fake `files:` inside a fenced
  block in a deviation section is ignored.
- `tests/test_artifact_gate.py`: report mode keeps exit 0 and lists
  findings; block mode exits 1.
- Live: the next implementation PR with a `files:` list shows a Scope
  section; soak counts posted on #3950.
