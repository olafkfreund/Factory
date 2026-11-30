---
status: approved
approved_digest: 6619c157d3dfdbea
spec_digest: 834f74e4d434f3f0
issue: 3965
spec: spec/2026-11-30-3965-devshell-ci-parity.md
files:
  - flake.nix
  - intent/2026-11-30-3965-devshell-ci-parity.md
  - spec/2026-11-30-3965-devshell-ci-parity.md
  - plan/2026-11-30-3965-devshell-ci-parity.md
dependencies:
  - flake.nix
coders:
  1: manager  # one file, a few lines; below the handoff threshold
reviewers:
  - codex  # plan review (agent-team default)
  - codex  # diff review, fresh, under the reviewer contract (implementer is Claude)
---

# Plan: dev shell CI parity

## Decisions carried from the spec

- `python311.withPackages`: pyyaml, requests, mcp, pytest (kept),
  pytest-asyncio, pydantic, jsonschema, httpx, mypy, types-pyyaml.
- Add `nodejs_20`, `gitleaks`, `pre-commit` to `packages`.
- Remove the `shellHook` banner; `packages`/`apps` outputs unchanged.
- `flake.lock` unchanged; mypy 1.20.1 vs CI 1.18.2 accepted.
- `.envrc` out of scope.

## Steps

1. Edit `flake.nix` `devShells.default` as above; update its comment to
   say the Python set mirrors the CI hub-test and ratchet jobs.

## Tests

From the worktree:

```bash
for s in x86_64-linux aarch64-linux aarch64-darwin x86_64-darwin; do
  nix eval --raw ".#devShells.$s.default.drvPath" >/dev/null || exit 1
done
nix develop -c sh -ec '
  python3 -c "import sys; assert sys.version_info[:2] == (3, 11), sys.version"
  for t in python3 pytest mypy ruff gitleaks node npx pre-commit; do
    p=$(command -v "$t"); case "$p" in /nix/store/*) ;; *) echo "BAD $t: $p"; exit 1;; esac
  done
  python3 -c "import yaml, requests, mcp, pytest_asyncio, pydantic, jsonschema, httpx"'
nix develop -c pytest -q tests/ shared/factory-common/tests/ shared/factory-sandbox/tests/ shared/factory-cli/tests/ scripts/benchmarks/
nix develop -c mypy scripts/check_chart_vs_gitops.py tests/test_check_artifact_approvals.py
nix develop -c sh -ec 'npx --yes jscpd@4 --config .jscpd.json . && python3 scripts/check_jscpd_budget.py'
nix develop -c pre-commit run gitleaks --all-files
```

The mypy step passes when it shows no `import-untyped` (PyYAML) and no
`untyped-decorator` (pytest) errors; other pre-existing findings are
recorded, not fixed here.

Timing: write a scratch `.envrc` containing only `use flake` in the
worktree (gitignored), `direnv allow`, check `direnv exec . sh -c 'command -v mypy'`
returns a `/nix/store` path (so the flake loaded), run it once to warm,
then time `direnv exec . true` (target under 0.5 s). Remove the scratch
`.envrc` afterwards.

## Rollback

Revert the squash commit; nix-direnv rebuilds the old shell on the next
load.

## Deviations

- Step 1, Python 3.12 instead of 3.11. In the locked nixpkgs,
  `python311.withPackages` fails to evaluate: `httpx` (needed directly and by
  `mcp`) requires `sphinx-9.1.0 not supported for interpreter python3.11`.
  3.12 is the nearest version that builds; it is the spec's rejected
  alternative, now taken for this reason. The `flake.nix` comment says so.
  The Tests smoke check therefore asserts `(3, 12)`, not `(3, 11)`; the
  tool-path and import checks are unchanged. The interpreter still differs
  from CI's 3.11; the shell matches CI's packages, not its runtime.
- Step 1, `nodejs_22` instead of `nodejs_20`. nixpkgs refuses to evaluate
  `nodejs-20.20.2` because it is marked insecure (end of life). 22 is the
  nearest supported LTS; `npx jscpd@4` and `check_jscpd_budget.py` pass on
  it (31 clones, budget 31).
