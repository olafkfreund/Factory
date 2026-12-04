---
status: draft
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

1. In `shared/factory-cli/factory_cli/verification.py:335-417` share the exact tracked snapshot and bounded process execution with the new `verification_mutation.py`. Preserve normal run's sampled and exhaustive outcomes. Use the existing shell-free command, scratch HOME/TMPDIR, absolute PATH, fixed locale, closed stdin, output read cap and timeout; classify launch failures and oversized reports as invalid. The pilot adapter requires the seeded ID, sampled level, canonical argv and coverage, and the named red path. Read the covered checker from the pinned commit and mutate only implementation AST nodes, excluding `_self_test`, report calls and the reporting helper. Sort candidate locations and operators before taking a seeded sample without replacement. Use default and maximum budgets of 16 and 32 candidates, validate a nonnegative 32-bit seed defaulting to 0, and cap each check at 5 seconds and the pilot at 60 seconds. Candidate completion counts reflect attempted candidates; expose the requested budget and whether the deadline truncated the sample. In a fresh snapshot for each candidate, invert one comparison, remove one boolean operand or replace one guarded raise with a no-op; splice only the selected AST span using byte offsets and compile before executing. Run an unmodified baseline first, requiring the six existing labels from `scripts/check_artifact_approvals.py:357`, including `any other edit is reported as changed`, and the exact successful `SelfTest` summary. For a candidate require the same labels in order, the summary consistent with the case count, and a matching exit status. Count a kill only when the digest assertion is the sole FAIL and exit is 1; all-pass exit 0 survives. Treat other failures, invalid syntax and incomplete reports as invalid, and count timeouts separately. Return counts, seed, budget, survivors' locations and a nullable killed/(killed+survived) score. Hold raw output internally and build red output from validated case lines only. Verify in `tests/test_verification.py` with deterministic selection, one-site changes, baseline, equivalent survivor, intended kill, unrelated/malformed output, syntax, timeout and deadline cases.
   Deps: none.
   Traps: Keep the live checkout, harness and reporter untouched. Capture a failing targeted test before implementation for the evidence gate.

2. In `verification.py:214-256,420-522`, use the existing per-worktree writer lock and pinned HEAD to validate committed and working evidence, rule and covered input before executing. Reject working differences including an untracked proof and staged covered changes even when working bytes match HEAD. Immediately before writing compare HEAD, selected rule, covered input and proof again under the lock. Read the proof path directly for this comparison, even when absent from the index. Validate regular parents, write into a temp file in the proof directory and atomically replace the proof, preserving a pre-existing file's mode. Use the first qualifying kill to write the existing ID, argv, defect, exit and bounded canonical assertion output fields with tested commit, seed and explicit source span/operator for reproduction. Leave the proof byte-identical without a kill, and leave ledger and history updates to a normal `verify run` after the proof is committed. Wire the shared operation through `__main__.py:54-60` and its verify dispatch, and `mcp_server.py:184-202` without arbitrary command or cwd parameters. Use existing structured error conventions, document bounds, scoring and trusted local execution in the CLI README, and update NOTICE to credit upstream `lib/mutate.mjs` at the existing pinned revision. Test both entry points and use a disposable Git checkout for a real checker mutation, verifying red compatibility, the stale-to-holds refresh, unchanged source and index, absent-proof generation, proof preservation, concurrent changes and unsafe paths. Run the CLI suite, artifact checks and diff check. Confirm the hosted workflow and check-only entry point still only validate ledger data.
   Deps: 1.
   Traps: The red file participates in the rule hash. Keep raw child output out of public errors and ledger history. Capture a failing proof or entry-point regression before wiring it.

## Tests

- `PYTHONPATH=shared/factory-cli python3 -m pytest -q shared/factory-cli/tests` passes, including the mutation cases and the real pilot in a disposable repo.
- `python3 -I scripts/check_artifact_approvals.py --slug 2026-12-04-3983-verification-mutation`, the plan evidence checker, and `git diff --check` pass.
- Review scope and hosted data-only behavior before publication. CI is the merge gate.

## Rollback

Revert the feature PR. Existing compatible red proofs still work with the prior ledger. If a user restores an older proof, refresh green evidence against its rule hash using the normal run.

## Deviations

None yet.

## Evidence

## Review triage
