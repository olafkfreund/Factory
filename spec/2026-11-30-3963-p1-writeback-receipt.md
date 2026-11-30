---
status: approved
approved_digest: c3091304b6981c21
intent_digest: a4673a650d4cd3d8
issue: 3963
intent: intent/2026-11-30-3963-p1-writeback-receipt.md
---

# Spec: recognize the P1 pre-merge receipt after verified test writeback

## Design

Keep the current pre-merge ancestry check in `scripts/e2e/run.py` when the AIFactory QA
revision and the final PR head match. When they differ, accept the pre-merge scope only if
all of these facts can be verified.

- The current scoped AIFactory QA evidence is approved, and its reviewed SHA is the
  source SHA of the scoped pre-merge TFactory spec. The source is strictly after the
  recorded PR base in the registered GitHub repository.
- That TFactory spec's terminal `status_json.git_writer` reports a successful real
  writeback. A skipped, dry-run or failed writeback is insufficient. Its commit SHA
  equals the final PR head recorded at S4.
- Read that exact commit from GitHub in the registered repository. Its only parent
  must be the approved QA SHA. Its complete changed-path list must contain only
  additions and match the nonempty, unique TFactory `committed_paths` list exactly.
  Every path must be a repository-relative Python test path under `tests/`, with a
  `test_*.py` or `*_test.py` filename. Reject unsafe paths and missing or incomplete
  GitHub evidence.

Use the existing scoped AIFactory, TFactory and GitHub reads. A failed writeback check
leaves the pre-merge scope invalid. Keep the repository, project, spec, correlation,
exact merge SHA and usage checks for both receipts. Preserve S1 through S5 and the X
receipt polling deadline. Retain the final PR head in the existing evidence and
capture the approved QA SHA and whether the writeback was verified. Keep raw service
payloads out of saved run evidence.

## Alternatives rejected

- Accept any descendant of the approved QA revision. An unrelated intervening commit
  would then satisfy the ancestry check.
- Trust the commit message, author or TFactory's claimed SHA alone. The independent
  parent and file-list checks bind the writeback record to the actual merged PR.
- Move the pre-merge receipt to the merge SHA. That would misstate the revision
  TFactory verified and collapse the distinction between the two receipts.

## Risks

This exception covers a single attested test-only child. Multiple unreviewed commits,
changed existing files and unverified writeback still fail the receipt scope check.
A partial commit file list cannot prove that every changed path was a test addition.

## Verification

- Replay the captured campaign `3939-p1-3961-20261130a`. The approved and tested
  source `19d942e` has one child `8704164`, and GitHub and TFactory agree on all six
  new test paths. Both scoped receipts and the work-item totals reconcile.
- Cover the existing equal-head case and reject wrong or unapproved QA evidence,
  a different tested source, a wrong or extra parent, a mismatched writeback SHA,
  skipped or simulated writeback, incomplete or duplicate file lists, source or
  workflow edits, modified or removed tests, and unsafe or unmatched paths.
- Keep negative cases for missing or mismatched receipts and run the Factory E2E
  unit suite and a dry run. After CI passes, run a fresh guarded P1 with the existing
  $15 cap. Require S1 through X to pass automatically. Record the result on #3963
  and #3939 and preserve the earlier red run.
