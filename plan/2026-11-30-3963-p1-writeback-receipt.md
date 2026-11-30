---
status: approved
approved_digest: f1fd4b95adf6522c
spec_digest: c3091304b6981c21
issue: 3963
spec: spec/2026-11-30-3963-p1-writeback-receipt.md
coders:
  1: codex # Implement the scoped immutable GitHub commit read.
  2: codex # Validate the writeback and retain distinct revision evidence.
  3: codex # Cover both receipt paths and refusal cases in the existing harness.
reviewers:
  - agy # Review the draft's trust boundaries, completeness and backward compatibility.
  - agy # Review the diff independently of the Codex implementer.
---

# Plan: recognize the P1 pre-merge receipt after verified test writeback

X verifies the pre-merge TFactory receipt against the scoped AIFactory QA
revision. Preserve the existing case where the final PR head equals that
revision. In the divergent case, require proof of a single direct child
that added exactly the tests reported as committed by that TFactory spec.
The post-merge receipt still has to name the exact merge SHA.

## Steps

1. **Read one immutable commit in the registered repository.** Add a narrow
   read beside `GitHub.is_ancestor` in `scripts/e2e/github.py:175`, using
   the existing authenticated GET client and the registered campaign repo.
   Require the existing `olafkfreund/` owner guard and a full 40-character
   lowercase hex SHA from S4 before the request. Use the JSON
   Get a commit response with explicit `per_page=100` and require the
   response SHA to equal the requested SHA. For changed files, require a
   nonempty list strictly below that page size. At or above the boundary
   refuse the proof rather than relying on a potentially partial page.
   Treat an unavailable commit, including HTTP 404 or 422, or a malformed
   response as missing proof. Fail closed on request errors.
   [GitHub Get a commit](https://docs.github.com/en/rest/commits/commits#get-a-commit)

   **Check** Extend the scoped GitHub tests in
   `tests/e2e/unit/test_wiring.py:1045` with the registered-repo GET, unsafe
   SHA, wrong returned SHA, unavailable commit and saturated file-list cases.

2. **Verify divergent heads at the pre-merge scope check.** In
   `scripts/e2e/run.py:165` and `:299`, carry scoped AIFactory
   `qaEvidence` from the usage read for the registered S3 task into X.
   Validate the QA evidence object before accessing fields. Keep the current
   equal-head ancestry check.
   For a divergent head, require `qaEvidence.status == "approved"` and
   `qaEvidence.reviewed_head` to equal the pre-merge TFactory source SHA.
   Check the source lies strictly after the recorded PR base in the
   registered repo. Only after the existing scoped spec checks, require a
   successful terminal source record with `status_json.status == "triaged"`
   and an object at `status_json.git_writer` reporting
   `ok is True`, `skipped is False`, `dry_run is False` and a
   `commit_sha` equal to the final PR head captured at S4. Compare the
   GitHub commit's sole parent with the approved SHA. Check local evidence
   before requesting the GitHub commit and complete all checks before
   registering the pre-merge spec.

   Require `committed_paths` and the GitHub filenames to be nonempty lists of
   unique strings. Check set equality after validating both, since ordering
   can differ. Each GitHub file row must be an object with
   `status == "added"` and a string `filename`. Paths must start with the exact
   `tests/` component and be repository-relative POSIX paths with no empty or dot segments,
   parent traversal, backslashes or NUL bytes, and end in a Python test
   filename matching `test_*.py` or `*_test.py`. A failed proof keeps
   `pre_merge` invalid, with no receipt accepted through the exception.

   Keep `reviewed_head` in the existing output as the final PR head.
   Add the scoped QA revision as `qa_reviewed_sha` when the QA status is
   approved and the SHA is valid. Add a boolean `writeback_verified` that is true only after the divergent
   proof succeeds. Add both keys to the stage allowlist in
   `scripts/e2e/evidence.py:47`. Keep raw QA, commit and writeback payloads
   out of the run evidence. Preserve the normal merge, S5, post-merge SHA,
   both receipt checks and X polling deadline.

   **Check** Use the existing scoped X regression in
   `tests/e2e/unit/test_wiring.py:1096` to verify the equal-head case and the
   newly accepted writeback case. Verify both diagnostic fields survive
   the evidence allowlist on pass and failure.

3. **Exercise the boundary and replay the captured run offline.** Extend
   `tests/e2e/unit/test_wiring.py:1096` and the stage evidence tests in
   `tests/e2e/unit/test_harness.py:816`. Cover wrong or unapproved QA,
   a different source, wrong or extra parent, wrong writeback commit SHA,
   nonterminal, skipped, failed or dry-run state, malformed or incomplete
   lists, duplicate, unsafe or unmatched paths, source and workflow edits,
   and modifications or removals. Keep negative cases for absent, late or
   mismatched receipts and verify the new branch still requires both.
   Replay campaign `3939-p1-3961-20261130a` from captured scoped inputs:
   approved and tested `19d942eb94029e781720fe8d106ed7c034f589d6`,
   single test-only child `870416460d37d8ae60b073d7bb9b005a9e0fc6d8`,
   exact merge `1d10bb0973d35f13c69be5a7f96c750c38425d26`. Require both
   receipts and the captured aggregate of 2,565,682 tokens and $9.359864.
   Preserve the original failed metadata.

   **Check** Run `PYTHONPATH="$PWD" pytest -q tests/e2e/unit`,
   `git diff --check`, the approved artifact digest check, and a P1 dry
   run with the evidence root outside the checkout.

4. **Verify a fresh guarded journey.** After independent diff review and
   required CI, integrate via the usual Factory PR. From the verified
   merged revision use
   `python3 -m scripts.e2e.run --journey P1:cli:1 --live --cap-usd 15`
   with a fresh campaign and external evidence root. Confirm S1 through X
   pass, the normal service merge and matching green GitHub and hidden
   checks, S5's generated and checked-in evidence, and two scoped,
   reconciled terminal TFactory receipts on one CFactory work item.
   Record the evidence on #3963 and #3939, retain the prior failed run and
   use the registry-only sweeper.

## Tests

Run the step checks and usual Factory PR checks. Keep #3939 open until the
guarded P1 passes X automatically.

## Plan review

Agy flagged the GitHub owner and error handling, the terminal-status check,
path types and order, and when to persist the approved revision. The steps
above cover those findings. The manager confirmed that `observe_p1_x` is
the sole caller of `p1_sources`, checked the allowlist and verified the six
files, direct parent and usage totals against the captured campaign.

## Rollback

Revert this Factory harness change through a PR. Preserve all campaign
metadata and receipts. The previous oracle will again reject a final PR
head that differs from the QA revision.
