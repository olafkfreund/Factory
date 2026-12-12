---
status: approved
approved_digest: 9b38050aca1fad66
issue: 4020
author: olafkfreund
---

# Intent: nix run .#factory-cli starts the CLI

## Problem

`nix run .#factory-cli` fails with
`unable to execute .../bin/factory-cli: No such file or directory`. The
package `mkFactoryCli` in `flake.nix` installs the console script as
`bin/factory` (`shared/factory-cli/pyproject.toml`), and `nix run`
starts `bin/<pname>` unless the package names its main program. Only
`nix run .` works, through the flake's `apps.default`.

## Proposed outcome

- **O1.** `nix run .#factory-cli -- --help` prints the factory CLI help.

## Affected users and systems

Anyone who runs the CLI from the hub flake by package name. No service,
host or deployment changes.

## Constraints

No change to the package contents, the `apps` outputs or the CLI.

## Open questions

None.
