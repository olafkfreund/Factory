---
status: draft
issue: 4091
spec: spec/2026-12-30-4091-reproducible-apps.md
tiers:
  1: "standard - a trial in the cluster that decides how the lock file comes back"
  2: "light - one optional field in the contract schema, with a test"
  3: "heavy - every generated environment comes from this function, and both portals copy it"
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
- With it, the flake holds the interpreter and the package manager only. Packages come
  from the language's lock file.
- Four systems: `x86_64-linux`, `aarch64-linux`, `x86_64-darwin`, `aarch64-darwin`.
- nixpkgs stays at `DEFAULT_NIXPKGS`, so `generate_lock` gives `flake.lock` without a network.
- Python, JavaScript/TypeScript, Go and Rust only. Another language is refused with
  `ProvisionError`, so nobody gets a flake that claims more than it locks.
- An interpreter version that the pinned nixpkgs does not carry is refused as well. Today
  uv or Go downloads it, and that download is not in any lock.

Nothing starts before the third proof run, Pulseboard, is finished.

## Done when

| Outcome | Proven by | When |
|---|---|---|
| O1 the pull request of a build has the flake and the locks | a real build after the AIFactory and PFactory plans | post-merge |
| O2 the environment evaluates for the four systems | tests/test_nix_provisioner_committed.py | pre-merge |
| O3 TFactory tests the committed files and stops on a bad lock | tests of the TFactory plan, and the real build | post-merge |
| O4 the report names commit, lock hashes and image digest | the report of the real build | post-merge |
| O5 the app and its tests run in the pinned container | `docker build` and the tests of the real build | post-merge |
| O6 one app passes on Linux x64, Linux ARM64 and macOS | the CI run of the real build | post-merge |

## Steps

1. Trial in the cluster: a check job of AIFactory's kind runs `uv lock` in the generated shell, for a copy of a small app → verify by the job's log and by `uv.lock` in the build's working copy
   Deps: none
   Traps: k3d-factory is production; one job, removed afterwards. If the job cannot write the file back, it prints the lock to its log and AIFactory writes it; record which way in this plan
   Skills: none
2. `apis/task-contract.schema.json:765` `provisioning`: optional boolean `committed`; `tests/test_task_contract_provenance.py` accepts it and refuses another type → verify by `pytest tests/test_task_contract_provenance.py`
   Deps: none
   Traps: the object has `additionalProperties: false`, so the portals' copies need the field before PFactory sends it
   Skills: none
3. `scripts/nix_provisioner.py` `Manifest`, `generate_flake`: `provisioning_committed` and the shell described above; new `tests/test_nix_provisioner_committed.py` → verify by `pytest tests/test_nix_provisioner_committed.py tests/test_nix_provisioner_attrs_eval.py tests/test_nix_provisioner_language.py tests/test_nix_provisioner_jest.py` and `python3 scripts/nix_provisioner.py`
   Deps: 2
   Traps: force the shell's derivation for each system, because reading only its name passes for a shell that cannot build; `UV_PYTHON_DOWNLOADS=never`, `GOTOOLCHAIN=local`; AIFactory and TFactory copy this file, their copies change in their own plans
   Skills: nix-language

## Post-merge

1. Write the plans for AIFactory, TFactory and PFactory, and copy the two files there.
2. After PFactory's part is live, build one app and prove O1 and O3 to O6 with it.

## Tests

The commands in the steps, then the whole test folder. A test compares the generated text
without the switch with the text from before the change.

## Rollback

Revert the commit. No contract has the field before PFactory sends it.

## Deviations

None yet.

## Evidence

## Review triage
