---
status: draft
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

## Approved decisions (from the spec)

- `python312.withPackages`: pyyaml, requests, pytest, pytest-asyncio,
  pydantic, jsonschema, httpx, mypy, types-pyyaml.
- Add `gitleaks`, `nodejs`, `pre-commit` to `packages`.
- Remove the `shellHook` banner.
- `flake.lock` unchanged; mypy 1.20.1 vs CI 1.18.2 accepted.
- `.envrc` out of scope.

## Steps

1. Edit `flake.nix` `devShells.default` as above; update the header
   comment to say the shell mirrors CI's Python tooling.

## Tests

Run from the worktree:

```bash
nix develop -c sh -c 'python3 --version; for t in python3 pytest mypy ruff gitleaks node pre-commit; do command -v $t; done'
nix develop -c python3 -m pytest -q tests
nix develop -c mypy scripts/check_artifact_approvals.py
nix develop -c npx --yes jscpd@4 --config .jscpd.json .
nix develop -c pre-commit run gitleaks --all-files
```

Then, in the worktree with direnv allowed, time a cached
`direnv exec . true` (target under 0.5 s). Each tool path must start
with `/nix/store`.

## Rollback

Revert the squash commit; nix-direnv rebuilds the old shell on the next
load.
