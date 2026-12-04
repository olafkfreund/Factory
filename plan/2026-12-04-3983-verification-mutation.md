---
status: approved
approved_digest: ca38c2d1bf486abb
spec_digest: a7ed20c99924ebcc
issue: 3983
spec: spec/2026-12-04-3983-verification-mutation.md
tiers:
  1: "heavy — checker execution and failure attribution determine whether red evidence is valid"
  2: "heavy — concurrent proof replacement and the trusted CLI and MCP boundary"
reviewers:
  - claude (plan) # Check failure attribution, proof integrity and execution scope.
  - claude (diff) # Check the implementation and regression coverage against this plan.
files:
  - plan/2026-12-04-3983-verification-mutation.md
  - shared/factory-cli/factory_cli/verification.py
  - shared/factory-cli/factory_cli/verification_mutation.py
  - shared/factory-cli/factory_cli/__main__.py
  - shared/factory-cli/factory_cli/mcp_server.py
  - shared/factory-cli/tests/test_verification.py
  - shared/factory-cli/tests/test_factory_cli.py
  - shared/factory-cli/README.md
  - NOTICE
dependencies: []
---

# Plan: Prove that ledger checks catch defects

Add a report-only mutation pilot for the hub's seeded `approved-artifact-integrity` rule through `factory verify mutate <id> [--budget N] [--seed N]` and the bound stdio MCP tool `verify_mutate`. It runs locally from trusted checkouts. Hosted CI continues to validate ledger records as data.

## Steps

1. In `shared/factory-cli/factory_cli/verification.py:335-417` share the exact tracked snapshot and bounded process execution with the new `verification_mutation.py`. Preserve normal run's sampled and exhaustive outcomes. Use the existing shell-free command, scratch HOME/TMPDIR, absolute PATH, fixed locale, closed stdin, output read cap and timeout; classify launch failures and oversized reports as invalid. The pilot adapter requires the seeded ID, sampled level, canonical argv and coverage, and the named red path. Read the covered checker from the pinned commit and mutate only implementation AST nodes, excluding `_self_test`, report calls, the reporting helper and the CLI-only `main`, `_run_check` and `_run_approve` functions. Reserve the first slot for disabling the digest-mismatch branch in `check_one` when its exact AST match is present. For the remaining slots, sort candidates by SHA-256 of seed, path, source span and operator (break ties by those stable location keys) and take the sample without replacement. Accept integer budgets 1–32, default 16, and unsigned 32-bit integer seeds, default 0. Reject booleans and other types at the shared boundary. Cap checker processes at 5 seconds and the pilot at 60 seconds using a monotonic deadline that includes baseline, snapshot creation and compilation. Check time while producing snapshots and before starting each checker, and use the lesser of 5 seconds and the remaining time for its timeout. Candidate completion counts reflect attempted candidates; expose the requested budget and whether the deadline truncated the sample. In a fresh snapshot for each candidate, invert one comparison, remove one boolean operand, replace one guarded raise with a no-op, or set the matched digest-mismatch condition to `False` for the reserved pilot candidate. Splice only the selected AST span using byte offsets and compile before executing. Run an unmodified baseline first, requiring the six existing labels from `scripts/check_artifact_approvals.py:357`, including `any other edit is reported as changed`, and the exact successful `SelfTest` summary. Require stdout to be exactly the six case lines in order and one summary line, with no extras, with a summary consistent with the case count and a matching exit status. Reject baseline or candidate stderr output. Count a kill only when the digest assertion is the sole FAIL and exit is 1; all-pass exit 0 survives. Treat other failures, invalid syntax and incomplete reports as invalid, and count timeouts separately. Return counts, seed, budget, survivors' locations and a nullable killed/(killed+survived) score. Hold raw output internally and build red output from validated case lines only. Verify in `tests/test_verification.py` with deterministic selection, one-site changes, baseline, equivalent survivor, intended kill, unrelated/malformed output, syntax, timeout and deadline cases. Verify the real checker finishes the default sample without truncation in the local CLI test environment.
   Deps: none.
   Traps: Keep the live checkout, harness and reporter untouched. Capture a failing targeted test before implementation for the evidence gate.

2. In `verification.py:214-256,420-522`, use the existing per-worktree writer lock and pinned HEAD to validate committed and working evidence, rule and covered input before executing. Reject working differences including an untracked proof. Compare HEAD and index entries (path, mode and object ID) for covered paths, the ledger and red evidence before running and again under the lock. This catches staged changes even when working bytes match HEAD. Immediately before atomic replacement recheck HEAD, selected rule, covered input, proof and the same index entries. Read the proof path directly for this comparison, even when absent from the index. Validate that the proof parents are real directories. Create a missing `verify/red` under the validated `verify` directory only when a qualifying kill will be written. Prepare the temp file in the proof directory before the final recheck, preserving a pre-existing file's mode and using 0644 for a new record. Use the first qualifying kill to write the existing ID, argv, defect, exit and bounded canonical assertion output fields with tested commit, seed and explicit source span/operator for reproduction. Leave the proof byte-identical without a kill, and leave ledger and history updates to a normal `verify run` after the proof is committed. Wire the shared operation through `__main__.py:54-60` and its verify dispatch, and `mcp_server.py:184-202` without arbitrary command or cwd parameters. Use existing structured error conventions, document bounds, scoring and trusted local execution in the CLI README, and explain that publishing changed red evidence makes the row stale until a new green run. Document that the writer lock coordinates ledger writers and users should avoid editing these paths during the run. Update NOTICE to credit upstream `lib/mutate.mjs` at the existing pinned revision. Test both entry points and use a disposable Git checkout for a real checker mutation, verifying red compatibility, the stale-to-holds refresh, unchanged source and index, absent-proof generation, proof preservation, staged proof/ledger/coverage divergence, concurrent changes and unsafe paths. Run the CLI suite, artifact checks and diff check. Confirm the hosted workflow and check-only entry point still only validate ledger data.
   Deps: 1.
   Traps: The red file participates in the rule hash. Keep raw child output out of public errors and ledger history. Capture a failing proof or entry-point regression before wiring it.

## Tests

- `PYTHONPATH=shared/factory-cli python3 -m pytest -q shared/factory-cli/tests` passes, including the mutation cases and the real pilot in a disposable repo.
- `python3 -I scripts/check_artifact_approvals.py --slug 2026-12-04-3983-verification-mutation` and `git diff --check` pass. Record per-step evidence and review triage in this plan. This checkout has the artifact approval checker and no `scripts/check_plan_evidence.py`.
- Review scope and hosted data-only behavior before publication. CI is the merge gate.

## Rollback

Revert the feature PR. Existing compatible red proofs still work with the prior ledger. If a user restores an older proof, refresh green evidence against its rule hash using the normal run.

## Deviations

The final CLI and MCP dispatch use the mutation module’s shared operation directly. This removes the import cycle between the mutation adapter and the ledger core that CodeQL reported. This checkout’s artifact checker excludes only the Deviations section from the approval digest. Post-approval records are kept here to preserve the approved digest.

### Implementation evidence

- 1 red: `pytest -q shared/factory-cli/tests/test_verification.py -k mutation` → the attribution regression failed because the mutation module did not exist.
- 1: `pytest -q shared/factory-cli/tests/test_verification.py` → deterministic sampling, exact assertion attribution, invalid output and syntax, timeout and deadline regression checks pass.
- 1: `factory verify mutate approved-artifact-integrity` → a disposable full Factory checkout attempted all 16 candidates in the default budget, catching one mutation, with eight survivors, seven invalid outcomes and zero timeouts.
- 2 red: `pytest -q shared/factory-cli/tests/test_verification.py -k mutation` → argparse refused the new subcommand before the unsupported-rule guard was reached.
- 2: `factory verify run approved-artifact-integrity --note "Verified the real checker with generated red evidence"` → after committing the generated proof in the disposable checkout, the row moved from stale to holds, with the mutation leaving the index and covered source unchanged.
- 2: `ruff check shared/factory-cli` → passed.
- 2: `mypy --strict shared/factory-cli/factory_cli` → passed for 15 source files.

- 2: `pytest -q shared/factory-cli/tests` → all 112 tests passed after the implementation.
- 2: `pytest -q tests/test_artifact_gate.py tests/test_artifact_scope.py tests/test_gate_honesty.py tests/test_check_artifact_approvals.py` → all 184 tests passed.
- 2: `python3 -P -m factory_cli.verification check --root . --base-sha <base> --head-sha <head>` → the local hosted-equivalent ledger check passed.
- 2: Invoked the actual MCP server's tool in a disposable checkout. The seeded mutation was caught and a boolean budget was rejected.

### Diff review triage

- claude-diff r1: 4 findings
- claude-diff r1 F1 Deadline during the final candidate timeout could leave truncated false => fixed (track deadline cutoff independently of attempt count)
- claude-diff r1 F2 Tests omitted general one-site checks, survivor listing and MCP success => fixed (added assertions and invoked the actual MCP tool successfully in a disposable checkout)
- claude-diff r1 F3 Final proof recheck can leave an empty untracked evidence directory => rejected: the proof stays intact and removing the directory could interfere with another writer
- claude-diff r1 F4 Snapshot spooling increases temporary disk use => rejected: bound the Git subprocess deadline while keeping blob data off the process heap

## Evidence

## Review triage

- claude-plan r1: 10 findings
- claude-plan r1 F1 Staged proof or ledger bytes may differ while working files match HEAD => fixed (step 2 compares index entries before the run and before replacement)
- claude-plan r1 F2 Snapshot creation had no stated share of the pilot deadline => fixed (step 1 includes snapshot creation in the monotonic deadline and checks default runtime)
- claude-plan r1 F3 Extra output could pass an underspecified parser => fixed (step 1 requires exactly seven stdout lines and empty stderr)
- claude-plan r1 F4 Repeat proof writes can stale the green result => fixed (step 2 documents the refresh requirement)
- claude-plan r1 F5 Missing parent directory and new proof mode were unspecified => fixed (step 2 defines safe creation and 0644 mode)
- claude-plan r1 F6 Budget minimum and boolean input were unspecified => fixed (step 1 validates both arguments at the shared boundary)
- claude-plan r1 F7 Plan evidence command was unspecified => fixed (Tests names the artifact checker and records that the dedicated checker is absent; gate_evidence.py contains shared CLI helpers)
- claude-plan r1 F8 Advisory lock cannot stop external editors after recheck => fixed (step 2 moves the recheck immediately before replacement and documents the lock boundary)
- claude-plan r1 F9 CLI-only mutations would dilute the score => fixed (step 1 excludes the three CLI functions)
- claude-plan r1 F10 Seeded random sampling could vary by interpreter version => fixed (step 1 specifies stable ordering by SHA-256)
