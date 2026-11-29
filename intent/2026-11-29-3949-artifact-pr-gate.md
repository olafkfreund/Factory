---
status: approved
approved_digest: 32840cb39a387321
issue: 3949
author: olafkfreund
---

# Intent: a PR cannot land code without an approved plan

## Problem

The managed rules say no implementation edits until `plan/` is
approved, and that review checks the diff against `plan/`. No CI job
checks either. A PR can land code with a draft plan, no plan, or a plan
edited after approval, and every required check on `main` passes. A
plain workflow check would also be weak: the PR could edit the checker
or its rules and be judged by its own edited copy.

## Proposed outcome

Every PR to `main` gets a check that finds the plan the PR implements
and fails if that plan is not approved and intact (#3948's checker). The
checker and its rules always come from the base branch, so a PR cannot
loosen the gate it is judged by. Docs-only artifact PRs (the ones that
get a plan approved) and PRs a maintainer marks exempt pass, with the
reason in the job summary.

## Affected users and systems

- New workflow and a small script in this repo; uses
  `scripts/check_artifact_approvals.py` from #3948.
- Every PR author in this repo (agents and the owner).
- `scripts/apply_branch_protection.sh` (required checks table) and
  `branch-protection-drift.yml`, once the check is made required.

## Constraints

- `pull_request_target`, so the base branch's copy of the workflow runs
  (revised 2026-11-29 after the Codex plan review), with the PR head read as
  data only; read-only token, no secrets, SHA-pinned actions.
- PR body and branch name are untrusted: they reach the script through
  `env:` only and are matched with strict patterns.
- Managed-rule exemptions (typo, flake lock bump, one-line config) must
  have a way through that the PR author cannot grant themselves alone.
- Lands after #3948 is merged (the base branch must carry the checker).

## Open questions

None (owner approved the issue's recommendations, 2026-11-28).
