---
status: approved
approved_digest: cd484d1656723197
intent_digest: 31a0f524da196c46
issue: 3961
intent: intent/2026-11-29-3961-p1-source-suite-evidence.md
---

# Spec: verify checked-in pytest evidence in P1

## Design

In the live S5 read-back in `scripts/e2e/run.py`, apply the existing five-signal check to
the P1 generated verdict rows. Require at least one generated verdict and all five keys on
every generated row. A row with a `source_suite` field must pass the source-suite checks,
including when its value is empty or malformed. Reject a report with a missing, duplicate,
or unexpected suite row. The P1 fixture explicitly names one required suite,
`tests/test_wordfreq.py`.

Require that suite row to report an `accept` verdict, the expected file at both row and
suite level, and the exact S5 merge SHA. Require a zero integer exit code, a positive
integer executed-test count, and zero integer failures. Compare the reported SHA-256
digest with the Git blob bytes at the merge revision, using the guarded checkout that
`scripts/e2e/stages.py` already fetches for S5. Read the object by revision and constant
path so generated files or worktree changes cannot alter the comparison. Require a
repository-relative JUnit evidence reference under `findings/` and reject traversal.

Emit a separate suite-validation result in S5 evidence so a failed or missing suite is
distinguishable from missing generated signals. In `scripts/e2e/journey.py`, require both
checks for P1 alongside the existing exact-SHA and green hidden-suite conditions. Keep the
existing behavior for other journeys and the separate X reconciliation of both receipts.

## Alternatives rejected

- Count checked-in verdicts toward the five-signal requirement. Their execution evidence
  contains no generated-test stability or mutation fields.
- Ignore the checked-in row after checking the generated rows. That would let the journey
  pass with a missing or failed required suite.

## Risks

A malformed row could hide a missing generated signal or make missing execution look like
success. Validate both evidence formats and fail S5 when either format is incomplete. The
P1 suite name comes from the fixture spec and must be updated if that requirement changes.

## Verification

- Replay the captured mixed evidence. The 19 generated verdicts retain all five signals
  and the checked-in suite's 36 passing tests and digest match the merge revision.
- Reject missing generated rows or signals, source-only reports, absent or duplicate suite
  rows, wrong paths or SHAs, wrong blob digests, malformed JUnit references, nonzero exit
  codes or failure counts, and absent or zero executed-test counts. A red hidden suite still
  fails S5. Existing non-P1 and X cases keep their behavior.
- Run the Factory E2E unit suite and a dry run. After CI passes, run a fresh guarded P1
  attempt with the existing $15 cap and require S1 through S5 and X to pass automatically.
  Record the result on #3961 and #3939 and retain the earlier red run as recorded.
