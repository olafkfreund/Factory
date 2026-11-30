---
status: approved
approved_digest: 834f74e4d434f3f0
intent_digest: 25570c7949f367b0
issue: 3965
intent: intent/2026-11-30-3965-devshell-ci-parity.md
---

# Spec: dev shell CI parity

## Design

In `flake.nix` `devShells.default` (the `packages` and `apps` outputs are
unchanged):

1. `pythonEnv = pkgs.python311.withPackages` with the current `pyyaml`,
   `requests`, `mcp`, `pytest`, plus what the CI hub-test job installs
   (`pytest-asyncio`, `pydantic`, `jsonschema`, `httpx`) and what the
   ratchet job installs (`mypy`, `types-pyyaml`). Both jobs select Python
   3.11 (`.github/actions/setup-python-311`, `contracts.yml`).
2. Add `pkgs.nodejs_20` (the jscpd job runs `npx --yes jscpd@4` on Node
   20), `pkgs.gitleaks` (pre-commit hook) and `pkgs.pre-commit`.
3. Remove the `shellHook` banner.

Versions in the locked nixpkgs: python 3.11.15, mcp 1.27.0 (CI
`>=1.0,<3.0`), ruff 0.15.17 (CI pin 0.15.17), node 20.20.2, gitleaks
8.30.1 (pre-commit pin v8.30.1), mypy 1.20.1 (CI pin 1.18.2).

## Alternatives rejected

- Python 3.12: some jobs use it, but the two whose results a developer
  reproduces locally (hub tests, mypy ratchet) run 3.11.
- Pinning mypy 1.18.2 with an override: more code than a minor-version
  gap is worth; the ratchet is diff-scoped. Revisit if a local mypy
  result disagrees with CI.
- Updating `flake.lock`: a new nixpkgs closure for no parity gain.
- jscpd as a Nix package: CI runs `npx jscpd@4`; Node 20 matches CI.

## Risks

- First load after the change builds or downloads a new Python
  environment. Later loads are cached as before.
- mypy minor-version gap may surface a different finding; noted above.
- The gitleaks pre-commit hook is not the CI secret scan
  (`gitleaks-action`, `secret-scan.yml`); the shell supplies the binary,
  it does not reproduce that job.

## Verification

- Inside the shell, Python is 3.11 and `python3`, `pytest`, `mypy`,
  `ruff`, `gitleaks`, `node`, `npx`, `pre-commit` resolve to
  `/nix/store`; a check fails on the first mismatch.
- `devShells.<system>.default.drvPath` evaluates for all four systems.
- CI's full pytest command passes inside the shell.
- mypy on files that import PyYAML and use pytest decorators reports no
  missing-stub or untyped-decorator errors.
- jscpd report plus `scripts/check_jscpd_budget.py` pass inside the shell.
- `pre-commit run gitleaks --all-files` runs inside the shell.
- A warmed `direnv exec . true` that loads this flake stays under 0.5 s.
