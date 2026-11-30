---
status: approved
approved_digest: 25570c7949f367b0
issue: 3965
author: olafkfreund
---

# Intent: a dev shell that matches CI

## Problem

The Factory dev shell (`flake.nix` `devShells.default`, loaded by direnv
and nix-direnv) runs Python 3.13 while the CI jobs it should reproduce
(hub test suite, ruff + mypy ratchet) run 3.11. `mypy` and `pre-commit`
are not in the shell, so they resolve from the user profile under another
interpreter that lacks the shell's packages.
Local mypy runs then report errors CI does not (seen 2026-11-29). The
shell also lacks what CI installs for tests and type checks, and the
tools two gates need (`gitleaks`, `node` for `npx jscpd@4`). Its
`shellHook` prints a banner on every load, which lands in agent output.

## Outcome

Running a gate locally inside the shell gives the same answer CI gives,
with nothing taken from the user profile. Load time stays as it is
(cached 0.19 s, fresh evaluation 1.9 s).

## Affected

Anyone or any agent working in the Factory repo through direnv.

## Constraints

- One file, `flake.nix`; `flake.lock` unchanged (no new download of a
  different nixpkgs).
- No secrets in the flake; `.envrc` stays untracked and is out of scope.

## Open questions

None.
