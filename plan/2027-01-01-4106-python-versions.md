---
status: approved
approved_digest: 9e717d3e41b3ee38
spec_digest: 47b7c1bc3de414ce
issue: 4106
spec: spec/2027-01-01-4106-python-versions.md
tiers:
  1: "heavy - every generated environment comes from this function, and the consumers copy it"
reviewers:
  - codex (diff)
files:
  - intent/2027-01-01-4106-python-versions.md
  - spec/2027-01-01-4106-python-versions.md
  - plan/2027-01-01-4106-python-versions.md
  - scripts/nix_provisioner.py
  - tests/test_nix_provisioner_python.py
  - tests/test_nix_provisioner_committed.py
  - tests/test_nix_provisioner_language.py
dependencies: []
---

# Plan: Python versions of the generated environment

Approved decisions: versions are those of `_COMMITTED_TOOLS["python"]`; unset stays 3.13;
the minor picks the interpreter; another patch runs the pinned one and
`python_version_note(env)` names both; other minors, a bare `3` and ranges raise
`ProvisionError` naming 3.11, 3.12, 3.13, 3.14; 3.11 uses `pkgs.python311` plus a uv venv
with `UV_PYTHON_DOWNLOADS=never` and `|| exit 1`; no interpreter download; committed flake
unchanged.

## Done when

| Outcome | Proven by | When |
|---|---|---|
| O1 3.11 runs from the pin | `nix develop` of a generated 3.11 flake | pre-merge |
| O2 patch pin runs and is named | tests/test_nix_provisioner_python.py | pre-merge |
| O3 other values refused | same file | pre-merge |
| O4 no download, no other Python | same file | pre-merge |

## Steps

1. `scripts/nix_provisioner.py`: `_python_attr` (318), `_installed_python_hook` (563), `_python_toolchain` (584), new `python_version_note`, one log call in `generate_flake` (760), comment at `_PY_ATTR` (129) -> verify by the new tests, red first, and `pytest tests/test_nix_provisioner*.py`
   Deps: none
   Traps: do not touch `_LANG_ATTRS` or `_committed_flake`; the file must stay self-contained.
   Skills: none

## Tests

`pytest tests/test_nix_provisioner*.py`, the module self-check, ruff, and the O1 `nix develop` run.

## Rollback

Revert the commit, then re-copy into the consumers.

## Deviations

- Two existing tests, not in `files:`, asserted the removed download path and changed with the code:
  `tests/test_nix_provisioner_language.py` (3.9 is now refused) and
  `tests/test_nix_provisioner_committed.py` (golden text: 3.10 is refused, and only the 3.11 shell changed).
- `_PY_ATTR` stays (an existing test reads it); it now means the minors whose libraries come from Nix.
- Proof (here because the hub's approval digest covers `## Evidence`): tests red 16 failed, 75 passed;
  green 91 passed. `nix develop` of a generated 3.11 flake with `requests`: Python 3.11.15 from the
  store, 1 test passed. With a package that does not exist: exit 1, the command did not run.
- `python_version_note` takes `nixpkgs=` like `generate_flake`.
- codex r1: 4 findings
- codex r1 F1 `python: ""` silently gave 3.13 => fixed (`pytest tests/test_nix_provisioner*.py` → 101 passed)
- codex r1 F2 the note claimed the default pin's patch on another revision => fixed (same run)
- codex r1 F3 the note accepted what generate_flake refuses => fixed (same run)
- codex r1 F4 two changed tests were missing from `files:` => fixed (added; plan needs re-approval)

## Evidence

## Review triage
