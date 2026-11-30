---
status: approved
approved_digest: f5e34ed4fd040303
spec_digest: cd484d1656723197
issue: 3961
spec: spec/2026-11-29-3961-p1-source-suite-evidence.md
coders:
  1: codex # Wire pinned blob evidence and validate both verdict shapes in S5.
  2: codex # Enforce the new P1 check and retain its result in sanitized evidence.
  3: codex # Cover the live read-back and failure cases in the existing harness tests.
reviewers:
  - agy # Review this plan for fail-closed checks, exact-SHA binding and compatibility.
  - agy # Review the implementation diff independently of its Codex implementer.
---

# Plan: verify checked-in pytest evidence in P1

P1 S5 must require all five existing signals on every generated verdict and
separately verify the checked-in suite named by the P1 fixture. The completion
criteria still include a normal service merge, a green hidden suite on that same
merge SHA, and two reconciled TFactory terminal receipts in X.

## Steps

1. **Read both forms of evidence at S5.** In `scripts/e2e/run.py:528`, use the
   same scoped `Services.verdict` response to build P1 S5 read-back. A row with
   a `source_suite` key goes through suite validation even when its value is
   empty, null or malformed. A malformed verdict document or collection, or a non-object row,
   yields `signals: 0` and `source_suite_verified: false` so the S5 gate retains
   the red read-back. Require at least one generated row and a
   `signals_summary` object on each generated row with `coverage_delta_pct`,
   `stability`, `mutation`, `ci_parity` and `confidence`. Leave the current
   signal check for other journeys.

   P1 requires exactly one source-suite row for `tests/test_wordfreq.py`, the
   pytest file named at line 46 of the fixture spec. Require outer
   `verdict: accept`, the exact file in the outer `test_file` and inner
   `path`, the S5 merge SHA in `source_sha`, integer zero `returncode` and
   `failed`, and positive integer `executed`. Reject booleans for numeric
   fields. Require the inner `junit` field to name a relative POSIX XML file
   inside `findings/`. Reject absolute and directory-only paths, empty and
   dot segments, parent traversal, backslashes and NUL bytes. Compare
   `blob_sha256` with the SHA-256 of the Git blob bytes at the exact merge SHA
   and fixed suite path.
   Add the local blob read beside `scripts/e2e/github.py:328` and use the scoped
   `operations.workspace` that `scripts/e2e/stages.py:267,305` has already fetched
   for this SHA. Use `git --no-replace-objects cat-file blob <merge-sha>:tests/test_wordfreq.py`
   with a validated full hex SHA and literal arguments, without a shell or
   another remote fetch. A missing blob or Git lookup failure leaves suite
   verification false. Read the blob independently of the worktree file and
   TFactory's reported digest.

   **Check** Verify the read-back returns the generated signal count and a
   separate `source_suite_verified` boolean. Use a temporary Git repository
   to check that modifying the worktree file cannot alter the comparison.

2. **Require and retain the P1 suite result.** At `scripts/e2e/journey.py:238`,
   require `source_suite_verified is True` for P1 in addition to the current
   generated signal count, matching verdict/merge/hidden SHAs and green
   hidden suite. Keep X and the other projects' gates as they are. Add the
   single boolean to the stage evidence allowlist in
   `scripts/e2e/evidence.py:40`. Generate the flag from validation and keep raw
   service rows and paths out of the new saved evidence.

   **Check** A missing, false or malformed P1 suite result fails S5. A failed
   hidden suite or missing generated signal also fails. A valid result still
   reaches X, and sanitized output retains the boolean on success and failure.

3. **Add regression coverage at the harness seams.** Extend
   `tests/e2e/unit/test_wiring.py` near its S5 coverage at line 632 and
   `tests/e2e/unit/test_harness.py:740,881`. Cover a mixed report, a source-only
   or empty report, a generated row missing a signal, malformed rows, a
   missing, duplicate or unexpected suite, wrong path, SHA or digest, missing
   Git blob, unsafe JUnit references, failed or non-integer return codes or
   failure counts, absent, zero or non-integer executed-test counts, and
   booleans in numeric fields. Keep a non-P1 case with the old signal behavior
   and check red and green hidden suites. Use the captured run as the positive replay, with 19 generated
   verdicts carrying all five keys, 36 passing checked-in tests, and source
   revision `8188dc9d2c689e49ffb72f4400fe7d4334c56989` from the registered
   campaign `3939-p1-v01413-20261129a`. Verify the model-owned verdict rows
   still require every key even when the checked-in result passes.

   **Check** `PYTHONPATH="$PWD" pytest -q tests/e2e/unit` and
   `git diff --check`. Run the dry run with an evidence root outside the
   worktree and confirm it plans S1 through S5 and X.

4. **Verify the guarded journey.** After the implementation review and
   required CI, integrate the Factory harness PR through its normal checks.
   From the verified revision, use the existing
   `python3 -m scripts.e2e.run --journey P1:cli:1 --live --cap-usd 15` flow with a
   fresh campaign and an external evidence root. Confirm the normal service
   merge and matching green merge checks, the S5 source and generated
   evidence, the green hidden suite at the merge SHA, and the automatic X
   result with both matching TFactory receipts on one CFactory work item.
   Preserve the previous failed run record. Record the new evidence on
   Factory #3961 and #3939 and use the existing registry-only sweeper.

## Tests

Run the step checks and the approved artifact digest checker. Use the usual
Factory PR checks. Compare recorded live evidence for the new campaign with
the previous campaign and keep #3939 open until the automated run passes.

## Plan review

Agy's read-only review flagged JSON boolean and collection types, missing wire
field names, loss of diagnostics on malformed input, and the Git and JUnit
lookup details. The steps above cover those findings. The manager checked
the stage ordering in `stages.py:575–620` and `journey.py:82–98`, the captured
live source-suite row, and stage persistence in `evidence.py:81–90`.

## Rollback

Revert the Factory harness change through a PR. Preserve the campaign metadata
and both receipts. The reverted oracle rejects mixed verdicts again, so a
mixed-evidence P1 cannot be counted as an automated pass after rollback.
