---
status: approved
approved_digest: 6a55fe65f2034340
issue: 4106
author: olafkfreund
---

# Intent: a generated environment runs the Python it was asked for, or says why not

## Problem

For a Python version outside 3.12, 3.13 and 3.14, the generated shell asks `uv` to
download an interpreter. It cannot start in the runner image, and a failing shellHook
does not stop `nix develop`, so the checks go on with another Python.

## Proposed outcome

- **O1.** A generated environment for Python 3.11 runs Python 3.11 from the pin, with its packages.
- **O2.** An exact patch pin whose minor is in the pin (3.12.4) runs the pinned patch (3.12.13), and the asked and used versions are named.
- **O3.** Any other minor (3.9, 3.10, 3.15) and any malformed value (a range, a bare "3") is refused with the versions that work.
- **O4.** No generated environment downloads an interpreter or goes on with another one.

## Affected users and systems

AIFactory's final checks (AIFactory #2649) and every other consumer of
`scripts/nix_provisioner.py`.

## Constraints

The file is copied byte for byte into consumers. The pin does not move. Nothing for Rust
(another open change edits `_LANG_ATTRS["rust"]` and `_committed_flake`).

## Open questions

None. TFactory hosts that can download a Python today lose that path.
