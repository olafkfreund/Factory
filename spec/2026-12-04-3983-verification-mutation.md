---
status: approved
approved_digest: a7ed20c99924ebcc
intent_digest: e73dcbb74fc5d325
issue: 3983
intent: intent/2026-12-04-3983-verification-mutation.md
---

# Spec: Prove that ledger checks catch defects

## Design

- Add `factory verify mutate <id> [--budget N] [--seed N]` and the equivalent stdio MCP tool `verify_mutate` to the existing ledger interfaces. Use the same trusted repository selection, committed rule and coverage, and secret-free command environment as `verify run`. Reject dirty covered input, unknown property IDs, and properties whose failure protocol the pilot cannot interpret. Start with the seeded `approved-artifact-integrity` property and the hub's existing `SelfTest` output. Its expected assertion is the digest mismatch case named in the current red proof. The pilot knows that label independently of the proof file, so it can generate evidence when the file is absent.
- Run the unmodified committed checker first. A failing or incomplete baseline aborts the attempt. Enumerate a bounded, deterministic sample of single Python AST edits in covered implementation code, with stable path and source positions plus the supplied seed. Begin with comparison inversion, removing one boolean operand and replacing a guarded raise with a no-op. Leave the self-test harness, its assertions and the reporting helper outside mutation selection. Run each candidate in a fresh disposable snapshot and compile the modified source before starting the checker. The working tree's covered files and Git index stay intact.
- Count a kill only when the candidate compiles, the check exits with the hub reporter's assertion-failure status, and its complete report shows the expected assertion switching from PASS to FAIL. An unrelated failing label, missing cases, malformed summary, syntax error or crash is invalid. Timeouts have their own count. Count a survivor only when the same expected check cases ran and the check passed. Return the seed, outcome counts, survivors with file and line, and the score `killed / (killed + survived)`. Return no score when neither outcome was observed. The hub pilot reports the score without a merge threshold.
- Preserve the ledger's required red proof. When a kill qualifies, write a compatible `verify/red/<id>.txt` record with the command, mutation description, failure exit and bounded assertion report. Include the tested commit, seed and source location for reproduction. Recheck the selected property, covered input, working proof and HEAD under the existing writer lock before replacing evidence atomically. A run with no qualifying kill leaves any existing proof in place. Refreshing red evidence changes the rule hash, so `verify run` remains the existing way to record a fresh green result. Mutation scores and child process output do not go into the approval history. Update upstream attribution in NOTICE for the Python adaptation.
- Keep mutation execution local to the trusted CLI or stdio server. Hosted CI continues to validate committed ledger records as data. Keep command time and attempt budgets bounded, and return structured evidence or a clear error through both interfaces.

## Alternatives rejected

- Treat any nonzero exit or a timeout as a kill. That would accept broken syntax, crashes and unrelated infrastructure failures as evidence.
- Rewrite the active checkout and revert after each run. Interrupted runs could leave modified files or overwrite concurrent work.
- Set a score threshold in the pilot. The initial data is needed to choose a useful threshold.
- Port upstream's JavaScript token rewrites directly. Python's AST provides an explicit set of well-formed edit locations.

## Risks

A mutation can be equivalent to the original behavior, so surviving candidates need review. The pilot recognizes one assertion protocol and one property, and the score reflects the selected candidates and seed. Local check execution inherits ordinary user filesystem permissions, so use trusted checkouts.

## Verification

- Exercise deterministic selection under the same seed and budget and verify each candidate changes a single site. Run candidates on a fixture with a kill, a surviving equivalent edit, an unrelated failure, a malformed report, a syntax error and a timeout.
- Prove the real approval-checker pilot catches a seeded digest defect. Verify the recorded red proof is accepted by the existing ledger, a fresh green check updates the row to `holds`, and the mutation never changes the source checkout or index.
- Test CLI and MCP responses and verify that a failing baseline, exhausted budget, absent qualifying kill and concurrent checkout changes do not overwrite a valid proof. Confirm the hosted check remains data-only and the hub tests and artifact gate pass.
