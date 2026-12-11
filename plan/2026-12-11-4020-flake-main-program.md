---
status: approved
approved_digest: 8aa9fbed79069fc2
spec_digest: 6d3ca51b6b8c6be5
issue: 4020
spec: spec/2026-12-11-4020-flake-main-program.md
coders:
  1: agy # owner rule (2026-12-11): agy and Codex implement, Claude manages
tiers:
  1: "light — one metadata line in flake.nix, checked by nix run"
reviewers:
  - codex (diff) # a provider other than the implementer (agy); all steps light, so no plan review
files:
  - flake.nix
  - intent/2026-12-11-4020-flake-main-program.md
  - spec/2026-12-11-4020-flake-main-program.md
  - plan/2026-12-11-4020-flake-main-program.md
dependencies:
  - flake.nix # the gate counts flake.nix as a dependency file; no input or lock changes
---

# Plan: nix run .#factory-cli starts the CLI

Factory, branch `fix/flake-mainprogram`, base `main`.

## Decisions carried from the spec

- Add `meta.mainProgram = "factory";` in `mkFactoryCli` in
  `flake.nix`, after `doCheck = false;`. Nothing else changes.

## Done when

| Outcome | Proven by | When |
|---|---|---|
| O1 nix run .#factory-cli -- --help prints the factory CLI help | nix run .#factory-cli -- --help | pre-merge |

## Steps

1. `flake.nix` (`mkFactoryCli`, after `doCheck = false;`): add
   `meta.mainProgram = "factory";` → verify by
   `nix run .#factory-cli -- --help`.
   Deps: none
   Traps: none

## Post-merge

None.

## Tests

`nix run .#factory-cli -- --help` prints `usage: factory`.

## Rollback

Revert the commit.

## Deviations

None yet.

## Evidence

- 1: 19411e2fa6b9
- O1: `nix run .#factory-cli -- --help` → usage: factory [-h] {submit,test,status,verify,project,approve,reject,retry,archive,card,doctor,mcp,mcp-config} ...

## Review triage

- codex-diff r1: 0 findings
