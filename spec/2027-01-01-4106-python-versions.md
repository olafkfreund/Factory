---
status: approved
approved_digest: 47b7c1bc3de414ce
intent_digest: 6a55fe65f2034340
issue: 4106
intent: intent/2027-01-01-4106-python-versions.md
---

# Spec: Python versions of the generated environment

## Design

All in `scripts/nix_provisioner.py`.

- The versions that work are `_COMMITTED_TOOLS["python"]` (3.11.15, 3.12.13, 3.13.13,
  3.14.4), a table a test already compares with the pin.
- `toolchain.python` unset: 3.13, as today.
- Set: it must be `major.minor` or `major.minor.patch` (`_checked_version`). The minor
  picks the interpreter. A minor the table lacks, a bare `3`, or a range such as
  `>=3.11` raises `ProvisionError` naming 3.11, 3.12, 3.13, 3.14.
- A patch other than the pinned one runs the pinned one. New
  `python_version_note(env) -> str | None` returns one line naming both;
  `generate_flake` logs it, and a consumer puts it into its check evidence.
- 3.12 to 3.14: `withPackages`, as today.
- 3.11 (its package set does not build some libraries, #1020): `pkgs.python311` and,
  when libraries are needed, `pkgs.uv`; the shellHook makes `.factory-venv` from
  `${pkgs.python311}/bin/python`, with `UV_PYTHON_DOWNLOADS=never` and `|| exit 1`.
- The download path of `_installed_python_hook` goes away.
- The committed flake (#4091) is not changed: it already has 3.11 and still refuses a
  patch pin, because it locks exact versions.

`pyproject.toml` `requires-python` is not read here; a consumer checks it against the
interpreter it runs.

## Alternatives rejected

- A loader (nix-ld) in the runner image: image change and an unpinned download.
- Refusing patch pins: blocks ordinary repositories.
- Using a near minor for 3.10: a silent other version.
- 3.15: a beta in the pin.

## Risks

On 3.11 a wheel that needs `libstdc++` or `libz` can fail to import, with a clear error.
Environments for versions outside the table that a host with a loader could build today
are now refused.

## Verification

- O1: `nix develop` of a generated 3.11 flake with `pytest`; `python -V` says 3.11.15 and the test passes.
- O2: unit test of the flake and of `python_version_note`.
- O3: unit test over 3.9, 3.10, 3.15, `3`, `>=3.11`.
- O4: unit test: no `uv venv --python <number>`; the hook sets `UV_PYTHON_DOWNLOADS=never` and exits on failure.
