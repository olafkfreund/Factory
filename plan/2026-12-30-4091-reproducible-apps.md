---
status: approved
approved_digest: b985658c1218213a
spec_digest: e5f15c36b774c940
issue: 4091
spec: spec/2026-12-30-4091-reproducible-apps.md
tiers:
  1: "light - one optional field in the contract schema, with a test"
  2: "heavy - every generated environment comes from this function, and both portals copy it"
reviewers:
  - codex (plan)   # checks the plan against the generator before code exists
  - codex (diff)   # the implementer's blind spots
files:
  - intent/2026-12-30-4091-reproducible-apps.md
  - spec/2026-12-30-4091-reproducible-apps.md
  - plan/2026-12-30-4091-reproducible-apps.md
  - apis/task-contract.schema.json
  - scripts/nix_provisioner.py
  - tests/test_nix_provisioner_committed.py
  - tests/test_task_contract_provenance.py
dependencies: []
---

# Plan: an app the Factory builds runs the same on any computer (contract and generator)

An app from the Factory gets its environment and lock files in its own repository. This
plan delivers the part that this repository owns: the switch in the contract and the
generator of `flake.nix`. AIFactory, TFactory and PFactory each get their own plan for the
same issue, in that order; PFactory's comes last because it turns the feature on.

Decisions from the spec:

- `environment.provisioning.committed: true` is the only switch. Without it the generated
  text stays byte for byte as it is today.
- With it, the flake holds the tools only: interpreter, package manager, the plan's system
  packages, and Playwright with its browsers for browser tests. App packages come from the
  language's lock file.
- Four systems: `x86_64-linux`, `aarch64-linux`, `x86_64-darwin`, `aarch64-darwin`.
- nixpkgs stays at `DEFAULT_NIXPKGS`, so `generate_lock` gives `flake.lock` without a network.
- Python, JavaScript/TypeScript, Go and Rust only. Another language is refused with
  `ProvisionError`, so nobody gets a flake that claims more than it locks.
- Versions are checked against a table of what the pinned nixpkgs has: Python 3.11.15,
  3.12.13, 3.13.13, 3.14.4; Node 22.22.3, 24.15.0; Rust 1.95.0; Go 1.25 and 1.26 (1.26.3).
  A minor version (Node: major) or the exact one is accepted. Anything else is refused with
  the possible ones, for all four languages. A test compares the table with nixpkgs.

Nothing starts before the third proof run, Pulseboard, is finished.

## Done when

| Outcome | Proven by | When |
|---|---|---|
| O1 the pull request of a build has the flake and the locks | AIFactory's tests for each language, and a real build | post-merge |
| O2 the environment evaluates for the four systems | tests/test_nix_provisioner_committed.py on a computer with Nix, nothing skipped | pre-merge |
| O3 TFactory tests the committed files and stops on a bad lock | TFactory's tests for each language, and the real build | post-merge |
| O4 the report names commit, lock hashes and image digest | TFactory's test on the report, and the report of the real build | post-merge |
| O5 the app and its tests run in the pinned container | `docker build`, the app and its tests on a computer without Nix | post-merge |
| O6 one app passes on Linux x64, Linux ARM64 and macOS | the CI run of the real build, with a browser started on Linux and macOS | post-merge |

## Steps

1. `apis/task-contract.schema.json:765` `provisioning`: optional boolean `committed`, and `true` only with `method: nix`; `tests/test_task_contract_provenance.py` accepts it, refuses another type and refuses `true` with the three other methods → verify by `pytest tests/test_task_contract_provenance.py`
   Deps: none
   Traps: the object has `additionalProperties: false`, so the portals' copies need the field before PFactory sends it
   Skills: none
2. `scripts/nix_provisioner.py` `Manifest`, `generate_flake`: `provisioning_committed` and the shell described above; new `tests/test_nix_provisioner_committed.py` → verify by `pytest tests/test_nix_provisioner_committed.py tests/test_nix_provisioner_attrs_eval.py tests/test_nix_provisioner_language.py tests/test_nix_provisioner_jest.py` and `python3 scripts/nix_provisioner.py`
   Deps: 1
   Traps: force the shell's derivation for every language and system with the generated lock and `--no-update-lock-file`, because reading only its name passes for a shell that cannot build; this repository's CI has no Nix and skips the evaluation, so the run on a computer with Nix goes into Evidence, with no skipped test; `UV_PYTHON_DOWNLOADS=never`, `GOTOOLCHAIN=local`; AIFactory and TFactory copy this file, their copies change in their own plans
   Skills: nix-language

## Post-merge

1. AIFactory's plan: copy the generator; `core/nix_env.py` writes flake and lock; the lock
   comes back over the job's whole output with its hash (`agents/gate_runner.py` keeps only
   4,000 characters); `gate_runner.py` runs the tools with their locked options. Tests: each
   language, a lock over 4,000 characters, a wrong hash, a missing and an outdated lock.
2. TFactory's plan: copy the generator and the schema; `materialize_flake` leaves committed
   files alone, also when `generated` is true; no `pip install -r` and no `npm install`
   instead of the locked install. Tests: each language with a missing, an untracked and an
   outdated lock, which stop before anything is generated or installed; the report's fields.
3. PFactory's plan: copy the schema and send `committed` for an empty repository.
4. After PFactory's part is live, build one app and prove O1 and O3 to O6 with it.

## Tests

The commands in the steps, then the whole test folder. A test compares the generated text
without the switch with the text from before the change.

## Rollback

Revert the commit. No contract has the field before PFactory sends it.

## Deviations

- The Python shell also has the C++ library and zlib on Linux. A real trial showed that numpy does not start without them.
- A toolchain entry for a tool outside the table (`poetry`) is refused as well, and `manifest_digest` differs with the switch, so no cache mixes the two shells.
- After the review: `committed` works with `DEFAULT_NIXPKGS` only, because no other pin has a lock. The app's Playwright package must be exactly `COMMITTED_PLAYWRIGHT` (1.60.0), the version of the shell's browsers. AIFactory's plan has to put that version in the app's lock file.

## Evidence

- 1: `pytest tests/test_task_contract_provenance.py` → passed, `committed: true` refused with the three other methods
- 2: `pytest tests/test_nix_provisioner_committed.py tests/test_nix_provisioner_attrs_eval.py tests/test_nix_provisioner_language.py tests/test_nix_provisioner_jest.py` on a computer with Nix → passed, 0 skipped; numpy and a real browser start from the app's own lock file
- 2: `python3 scripts/nix_provisioner.py` → self-tests passed
- 2 red: `uv sync --locked` and `import numpy` in the first version of the shell → ImportError: libstdc++.so.6: cannot open shared object file
- O2: `nix eval` of the derivation of 6 shells for 4 systems, with the generated lock and `--no-update-lock-file` → all evaluate

## Review triage

- codex-plan r1: 9 findings
- codex-plan r1 F1 [blocker] the trial touches the live cluster => fixed (spec/2026-12-30-4091-reproducible-apps.md)
- codex-plan r1 F2 [blocker] the packed copy can lose the lock => fixed (spec/2026-12-30-4091-reproducible-apps.md)
- codex-plan r1 F3 [blocker] browser and system tools have no source => fixed (spec/2026-12-30-4091-reproducible-apps.md)
- codex-plan r1 F4 [blocker] go mod verify does not find an outdated lock => fixed (spec/2026-12-30-4091-reproducible-apps.md)
- codex-plan r1 F5 [blocker] a skipped Nix test proves nothing => fixed (plan/2026-12-30-4091-reproducible-apps.md)
- codex-plan r1 F6 versions can be replaced silently => fixed (plan/2026-12-30-4091-reproducible-apps.md)
- codex-plan r1 F7 the field is accepted with other methods => fixed (plan/2026-12-30-4091-reproducible-apps.md)
- codex-plan r1 F8 the consumers' unlocked paths are not named => fixed (plan/2026-12-30-4091-reproducible-apps.md)
- codex-plan r1 F9 the table drops checks of the spec => fixed (plan/2026-12-30-4091-reproducible-apps.md)
- codex-diff r1: 6 findings
- codex-diff r1 F1 [blocker] another nixpkgs is accepted, without a lock => fixed (scripts/nix_provisioner.py)
- codex-diff r1 F2 [blocker] the app's Playwright can need other browsers than the shell has => fixed (scripts/nix_provisioner.py)
- codex-diff r1 F3 [blocker] a jest lane has no node => fixed (scripts/nix_provisioner.py)
- codex-diff r1 F4 [blocker] capitals in a nixpkgs name are lost => fixed (scripts/nix_provisioner.py)
- codex-diff r1 F5 [blocker] go as a system package may download another Go => fixed (scripts/nix_provisioner.py)
- codex-diff r1 F6 [blocker] 1.95 and 1.95.0 count as two versions => fixed (scripts/nix_provisioner.py)
