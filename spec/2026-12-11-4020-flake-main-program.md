---
status: approved
approved_digest: 6d3ca51b6b8c6be5
intent_digest: 9b38050aca1fad66
issue: 4020
intent: intent/2026-12-11-4020-flake-main-program.md
---

# Spec: nix run .#factory-cli starts the CLI

## Design

Add `meta.mainProgram = "factory";` to the `buildPythonApplication`
attribute set in `mkFactoryCli` (`flake.nix`), after `doCheck = false;`.
`nix run` then starts `bin/factory`. The `apps.factory` program path
already names `bin/factory` and stays as it is.

## Alternatives rejected

- Rename the console script to `factory-cli`: breaks every documented
  `factory` command.
- Set `pname = "factory"`: changes the package name other tooling sees,
  for the same effect.

## Risks

None found: `meta.mainProgram` is metadata only.

## Verification

- O1: `nix run .#factory-cli -- --help` prints the usage line starting
  `usage: factory`.
