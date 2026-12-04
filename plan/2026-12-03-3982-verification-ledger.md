---
status: draft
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
dependencies: []
---

# Plan: Keep verification evidence current with the code it covers

Pilot the ledger for tracked properties in the hub's scripts and shared code. Keep one implementation in the existing Python CLI package. The manager implements the sequential steps. Product rollout, automated mutation and model checking are follow-ups.

## Steps

1. Implement ledger parsing, hashing, lookup and validation in `shared/factory-cli/factory_cli/verification.py`, with fixtures in `shared/factory-cli/tests/test_verification.py`. Use strict TSV headers. Ledger columns are id, kind, property, covers, covers_hash, command, level, red, status, checked_at and commit. Encode covers and command as arrays of strings. History records id, rule hash, coverage hash, checked commit, UTC timestamp, result and note. Hash canonical rule fields, including the red-evidence path and bytes, separately from the full SHA-256 coverage hash. Length-frame sorted, deduplicated repository-relative paths and regular-file bytes. Resolve files and directory prefixes against Git-tracked paths and refuse an empty match, symlinks, traversal, Git metadata, and ledger self-coverage. Inspect the working tree for local status, including edits and deletions, and commit trees for CI. Match coverage on component boundaries and return NO RULE for an uncovered path. Accept red evidence only when its tracked record names the same property and argument vector, documents the failing case and shows a positive nonzero exit. A row holds only when its hash, definition and latest matching history entry agree and the row has red evidence. Never report a malformed row as passing. Check with temporary Git repositories and the initial failing regression for a stale edit.
   Deps: none.
   Traps: Git filenames are NUL-separated. Read only regular repository files and reject links in any path component. Use literal paths for Git lookup and include removed files when comparing commits.
2. Wire status, cover and run into `shared/factory-cli/factory_cli/__main__.py:51,193` and `mcp_server.py:177`. Resolve the checkout from the invocation directory and bind the MCP server to its startup directory. Local run takes an existing property ID and meaningful note. It takes the rule and covered files from an immutable commit and refuses a conflicting local edit to the rule, red proof or coverage. Materialize that commit in a temporary checkout with no live Git directory or untracked files. Use a shell-free argument vector, a bounded timeout, closed stdin, temporary HOME and TMPDIR, and an explicit minimal environment with an absolute tool search path and fixed locale. Restrict execution to trusted checkouts and document ordinary process permissions. Keep raw child output out of responses and ledger records. Accept exhaustive only for a successfully parsed JSON object whose exhaustive field is the literal boolean true, with zero exit and no timeout. Record broken runs, then verify HEAD, the selected rule and covered bytes again under a per-worktree writer lock before recording results. Append and flush history before atomically replacing the ledger. If the two records disagree after an interrupted write, refuse to report the proof as current and allow a rerun to repair it. Update the CLI README and test the public CLI and MCP entry points, environment canary, literal arguments, timeout, exhaustive false/missing/malformed values and a concurrent checkout change.
   Deps: 1.
   Traps: Do not accept arbitrary cwd, command or environment arguments from MCP. Use the existing CLI error and MCP JSON formatting paths. Preserve a nonzero check result through both entry points.
3. Add `.github/workflows/verification-ledger.yml` for hub PRs using a read-only token, no stored credentials and checkout without credential persistence. Run the same Python module's check-only entry point against immutable base and head commits. Select changed scripts/shared paths plus ledger and red-proof changes. Compare both base and head coverage, with rename detection disabled to catch deletion and relocation. Check affected rows, reject removal of a base rule and require base history to remain an exact prefix of head history. Leave uncovered paths nonblocking. The CI entry point never runs a row command. Seed one real property for `scripts/check_artifact_approvals.py` and its self-test support files, with the spec reference discoverable from the tracked red proof and this linked plan. In a temporary copy, plant a defect in artifact digest validation and record the existing self-test's nonzero exit. Run the same command on the intact committed checker and use the new CLI to record the proof. Add the MIT attribution and license text in NOTICE using upstream revision `b147169877c1f0036d773163e085feeeb9616174`. Run targeted tests, workflow lint and the artifact checker. Verify the hosted workflow and required CI before merge.
   Deps: 1, 2.
   Traps: The new check is introduced without changing branch protection. Use the PR event's exact base and head SHAs. Validate affected history and malformed rows even if Git lists no path under an individual property's coverage.

## Tests

- `PYTHONPATH=shared/factory-cli python3 -m pytest -q shared/factory-cli/tests` in the existing CLI test environment. Cover stale edits, covered additions and deletions, symlinks and traversal, changed commands, rewritten history, removed rows, broken results and missing red evidence. Show unrelated and uncovered changes are nonblocking.
- In temporary Git fixtures, show that a passed check and note advance the recorded commit and hash together. Exercise interrupted or conflicting updates and reject bounded, absent or malformed exhaustive output. Ensure a canary credential is absent and check arguments remain literal.
- `python3 -I scripts/check_artifact_approvals.py --self-test` on the intact source and on the isolated failing fixture. Use the ledger status and check entry points to verify the seeded evidence. Record the exact commands and outputs.
- `actionlint .github/workflows/verification-ledger.yml`, repository lint/type checks on changed Python, artifact approval and plan-evidence checks where available, and `git diff --check`. Verify the PR workflow read permissions and prove the check-only route does not invoke a recorded command.

## Rollback

Revert this pilot as one PR. The existing artifact and CI gates continue to govern changes. Preserve any recorded evidence before an intentional ledger retirement.

## Deviations

None yet.

## Evidence

## Review triage
