---
status: approved
approved_digest: d43ad5a5baa7cc4a
spec_digest: 0e99c65301674544
issue: 3982
spec: spec/2026-12-03-3982-verification-ledger.md
tiers:
  1: "heavy — evidence integrity, filesystem boundaries, and concurrent writes"
  2: "heavy — local command execution and an MCP trust boundary"
  3: "heavy — CI enforcement on pull-request data and seeded evidence"
reviewers:
  - claude (plan) # Check evidence semantics and the execution boundary.
  - claude (diff) # Compare the final behavior and tests to the approved plan.
files:
  - shared/factory-cli/factory_cli/verification.py
  - shared/factory-cli/factory_cli/__main__.py
  - shared/factory-cli/factory_cli/mcp_server.py
  - shared/factory-cli/tests/test_verification.py
  - shared/factory-cli/README.md
  - .github/workflows/verification-ledger.yml
  - verify/ledger.tsv
  - verify/history.tsv
  - verify/red/approved-artifact-integrity.txt
  - NOTICE
  - plan/2026-12-03-3982-verification-ledger.md
dependencies:
  - .github/workflows/verification-ledger.yml
---

# Plan: Keep verification evidence current with the code it covers

Pilot the ledger for tracked properties in the hub's scripts and shared code. Keep one implementation in the existing Python CLI package. The manager implements the sequential steps. Product rollout, automated mutation and model checking are follow-ups.

## Steps

1. Implement ledger parsing, hashing, lookup and validation in `shared/factory-cli/factory_cli/verification.py`, with fixtures in `shared/factory-cli/tests/test_verification.py`. Use strict TSV headers. Ledger columns are id, kind, property, covers, covers_hash, command, level, red, status, checked_at and commit. Encode covers and command as arrays of strings. History records id, rule hash, coverage hash, checked commit, UTC timestamp, result and note. Hash canonical rule fields, including the red-evidence path and bytes, separately from the full SHA-256 coverage hash. Length-frame sorted, deduplicated repository-relative paths and regular-file bytes. Resolve files and directory prefixes against Git-tracked paths and refuse an empty match, symlinks, traversal, Git metadata, and ledger self-coverage. Inspect the working tree for local status, including edits and deletions, and commit trees for CI. The coverage hash binds paths and bytes. An executable-bit-only change leaves it unchanged, per the approved hash definition. Reject Gitlinks within coverage. Match coverage on component boundaries and return NO RULE for an uncovered path. Accept red evidence only when its tracked record names the same property and argument vector, documents the failing case and shows a positive nonzero exit. Store one JSON object with id, command, defect, exit and output, with exit an integer greater than zero and both defect and output nonempty. A row holds only when its hash, definition and latest history entry for that ID agree and the row has red evidence. A new row uses status unchecked and blank run metadata. It is readable locally and blocks an affected PR until checked. Never report a malformed row as passing. Check with temporary Git repositories and the initial failing regression for a stale edit. Implement and test an internal CI adapter invoked as `python3 -m factory_cli.verification check --root <head> --base-sha <sha> --head-sha <sha>`. It accepts full commit IDs and only reads Git objects.
   Deps: none.
   Traps: Git filenames are NUL-separated. Read only regular repository files and reject links in any path component. Use literal paths for Git lookup and include removed files when comparing commits.
2. Wire status, cover and run into `shared/factory-cli/factory_cli/__main__.py:51,193` and `mcp_server.py:177`. Resolve the checkout from the invocation directory and bind the MCP server to its startup directory. Local run takes an existing property ID and meaningful note. It takes the rule and covered files from an immutable commit and refuses a conflicting local edit to the rule, red proof or coverage. Materialize tracked objects using Git ls-tree and cat-file in a temporary checkout with no live Git directory, untracked files or archive attribute transformations. Preserve regular-file executability and safe in-tree symlinks outside coverage. Refuse submodules and links that escape the snapshot. Use a shell-free argument vector, a 60-second timeout, closed stdin, temporary HOME and TMPDIR, and an explicit minimal environment with an absolute tool search path and fixed locale. Restrict execution to trusted checkouts and document ordinary process permissions. Keep raw child output out of responses and ledger records. Accept exhaustive only for a successfully parsed JSON object whose exhaustive field is the literal boolean true, with zero exit and no timeout. Record broken runs, then verify HEAD, the selected rule and covered bytes again under a per-worktree writer lock before recording results. Append and flush history before atomically replacing the ledger. If the two records disagree after an interrupted write, refuse to report the proof as current and allow a rerun to repair it. Update the CLI README and test the public CLI and MCP entry points, environment canary, literal arguments, timeout, exhaustive false/missing/malformed values and a concurrent checkout change.
   Deps: 1.
   Traps: Do not accept arbitrary cwd, command or environment arguments from MCP. Use the existing CLI error and MCP JSON formatting paths. Preserve a nonzero check result through both entry points.
3. Add `.github/workflows/verification-ledger.yml` using the same pull_request_target trust boundary as artifact-gate.yml. Check out base and head separately with a read-only token, no stored secrets, no persisted checkout credentials and full head history. Run only the base's module via its own PYTHONPATH outside the head checkout. Pass exact event commit IDs through env variables, with no expression interpolation in shell. The head is data only. On the introducing PR the base module is absent. Emit a clear bootstrap notice and use the existing contracts workflow's tests as integration evidence for that PR. Select changed scripts/shared paths plus ledger and red-proof changes. Use git merge-base of the exact event commits as the comparison point, with rename detection disabled. Select affected rows using both fork-point and head coverage. Require fork-point history to be an exact prefix of PR history. If the base tip has appended history, allow an unrelated PR with no ledger edits and otherwise require syncing the branch before proposing new ledger history. Check affected rows, reject removal of a base rule and reject rewritten history. Leave uncovered paths nonblocking. The CI entry point never runs a row command. Seed one real property for `scripts/check_artifact_approvals.py` and `scripts/selftest_report.py`, with the spec reference discoverable from the tracked red proof and this linked plan. In a temporary copy, plant a defect in artifact digest validation and record the existing self-test's nonzero exit. Run the same command on the intact committed checker and use the new CLI to record the proof. Add the MIT attribution and license text in NOTICE for the ledger design adapted from [DeadInternetStudios/100x-engineer-skill](https://github.com/DeadInternetStudios/100x-engineer-skill), using revision `b147169877c1f0036d773163e085feeeb9616174`. Run targeted tests, workflow lint and the artifact checker. Verify the hosted workflow and required CI before merge.
   Deps: 1, 2.
   Traps: The new check is introduced without changing branch protection. Use the PR event's exact base and head SHAs. Keep the workflow trigger unfiltered. Select affected scope within the checker and validate ledger data even if Git lists no path under an individual property's coverage. Test an advanced base tip with distinct history and unrelated code changes.

## Tests

- `PYTHONPATH=shared/factory-cli python3 -m pytest -q shared/factory-cli/tests` in the existing CLI test environment. Cover stale edits, covered additions and deletions, symlinks and traversal, changed commands, rewritten history, removed rows, broken results and missing red evidence. Show unrelated and uncovered changes are nonblocking.
- In temporary Git fixtures, show that a passed check and note advance the recorded commit and hash together. Exercise interrupted or conflicting updates and reject bounded, absent or malformed exhaustive output. Ensure a canary credential is absent and check arguments remain literal.
- `python3 -I scripts/check_artifact_approvals.py --self-test` on the intact source and on the isolated failing fixture. Use the ledger status and check entry points to verify the seeded evidence. Record the exact commands and outputs.
- `actionlint .github/workflows/verification-ledger.yml`, repository lint/type checks on changed Python, artifact approval and plan-evidence checks where available, and `git diff --check`. Verify the PR workflow read permissions and prove the check-only route does not invoke a recorded command.

## Rollback

Revert this pilot as one PR. The existing artifact and CI gates continue to govern changes. Preserve any recorded evidence before an intentional ledger retirement.

## Deviations

The existing MCP registration test asserts the complete tool set. Include its
expectation update so adding the three ledger tools preserves that regression check.
Unchecked TSV fields may use a dash to represent absent run metadata without trailing tabs.

The workflow fetches the PR's Git objects into the trusted base repository
instead of creating a second working tree. It verifies both event SHAs before
validation. This addresses CodeQL alert 118 on the original PR-head checkout.


files:
  - shared/factory-cli/tests/test_factory_cli.py


### Implementation evidence

The installed approval checker hashes the top-level Evidence and Review triage
sections. The implementation records are in this digest-exempt section.

- 1: a39a935
- 1: `pytest -q shared/factory-cli/tests/test_verification.py` → 16 tests passed, including stale edits, Gitlinks, rule removal, malformed proofs and unrelated changes.
- 1 red: `check_pr(repo, base, head)` on the fixture with a changed covered file → pilot-check: stale.
- 2: `pytest -q shared/factory-cli/tests/test_verification.py` → the canary was absent, argv reached the check literally, and timeout and interrupted-write tests passed.
- 2 red: `verify run pilot-check` on the fixture with a nonzero child exit → exit 1 and status broken.
- 3: [Pilot history](../verify/history.tsv) records the successful committed run, and [red proof](../verify/red/approved-artifact-integrity.txt) records the failing control.
- 3: `python3 -I scripts/check_artifact_approvals.py --self-test` → PASSED on the intact source. The same command in an isolated copy with the digest comparison disabled exited 1 and reported FAIL any other edit is reported as changed.
- 3 red: `python3 -I scripts/check_artifact_approvals.py --self-test` on the disabled comparison → exit 1, one failed assertion.
- 3: `python3 -P -m factory_cli.verification check --root . --base-sha <base> --head-sha <head>` → Verification ledger passed for the seeded branch.
- 3: `actionlint .github/workflows/verification-ledger.yml` → passed. The existing artifact gate flags the new workflow's checkout pins as an undeclared dependency.

### Implementation review triage

- claude-diff r1: 7 findings
- claude-diff r1 F1 Missing plan links and explicit results for pilot proof => fixed (local evidence above links both recorded runs)
- claude-diff r1 F2 Hosted CI had not run at review time => deferred: #3982
- claude-diff r1 F3 Missing regression cases for interrupted updates, unchecked rows, Gitlinks, uncovered pilot paths and malformed proof => fixed (test_verification.py)
- claude-diff r1 F4 Rules outside pilot paths could be accepted silently => fixed (parser enforces the pilot scope)
- claude-diff r1 F5 Head-tree validation does not prove the resulting merge tree => rejected: read-only exact-head validation and history synchronization are the approved design
- claude-diff r1 F6 Directory queries can miss descendant coverage => fixed (cover checks both directions)
- claude-diff r1 F7 Atomic replacement changes ledger permissions => fixed (preserve existing mode)

## Evidence

## Review triage

- claude-plan r1: 9 findings
- claude-plan r1 F1 [blocker] CI trust boundary was unspecified => fixed (step 3 runs only base code under the existing read-only pull_request_target pattern)
- claude-plan r1 F2 [blocker] The event base tip is not the fork point => fixed (step 3 uses full history and specifies the merge-base and base-tip history rules)
- claude-plan r1 F3 Check-only entry point was unspecified => fixed (step 1 owns and tests its module command)
- claude-plan r1 F4 Red proof format and initial row state were unspecified => fixed (step 1 defines both)
- claude-plan r1 F5 Snapshot export attributes and Gitlinks were unspecified => fixed (steps 1 and 2 reject unsupported trees and require exact tracked bytes)
- claude-plan r1 F6 Coverage hash ignores mode-only changes => rejected: the approved spec defines the hash over paths and bytes, and the plan states that limit explicitly
- claude-plan r1 F7 Latest matching history was ambiguous => fixed (step 1 requires the last event for the property to match)
- claude-plan r1 F8 Upstream attribution was incomplete => fixed (step 3 names the upstream repository, adaptation and revision)
- claude-plan r1 F9 Timeout and workflow path filter were unspecified => fixed (steps 2 and 3 set the timeout and unfiltered trigger)
