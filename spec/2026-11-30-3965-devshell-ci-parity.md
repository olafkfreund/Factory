---
status: draft
issue: 3965
intent: intent/2026-11-30-3965-devshell-ci-parity.md
---

# Spec: dev shell CI parity

## Design

In `flake.nix` `devShells.default`:

1. `pythonEnv = pkgs.python312.withPackages` with `pyyaml`, `requests`
   (scripts), `pytest`, `pytest-asyncio`, `pydantic`, `jsonschema`,
   `httpx` (the CI pytest job's installs), `mypy`, `types-pyyaml` (the
   ruff + mypy ratchet job's installs).
2. Add `pkgs.gitleaks` (pre-commit hook), `pkgs.nodejs` (jscpd clone
   budget runs `npx --yes jscpd@4`) and `pkgs.pre-commit`.
3. Remove the `shellHook` banner.

Versions in the locked nixpkgs: python 3.12.13, ruff 0.15.17 (CI pin
0.15.17), gitleaks 8.30.1 (pre-commit pin v8.30.1), mypy 1.20.1 (CI pin
1.18.2).

## Alternatives rejected

- Python 3.11: the mypy ratchet job, the one whose local results
  diverged, runs 3.12.
- Pinning mypy 1.18.2 with an override: more code than a one-minor
  version gap is worth; the ratchet is diff-scoped. Revisit if a local
  mypy result disagrees with CI.
- Updating `flake.lock`: would download a new nixpkgs closure for no
  parity gain.
- jscpd as a Nix package: CI runs `npx jscpd@4`; `nodejs` matches CI
  exactly.

## Risks

- First load after the change builds or downloads the new Python
  environment (a few hundred MB). Later loads are cached as before.
- mypy minor-version gap may surface a different finding; noted above.

## Verification

- `nix develop -c` reports Python 3.12 and resolves `python3`, `pytest`,
  `mypy`, `ruff`, `gitleaks`, `node`, `pre-commit` to `/nix/store`.
- The hub test suite passes inside the shell.
- mypy on `scripts/check_artifact_approvals.py` reports no
  missing-stub or untyped-decorator errors.
- `npx --yes jscpd@4 --config .jscpd.json .` and
  `pre-commit run gitleaks --all-files` run inside the shell.
- Cached `direnv exec . true` stays under 0.5 s.
