---
status: approved
approved_digest: e73dcbb74fc5d325
issue: 3983
author: olafkfreund
---

# Intent: Prove that ledger checks catch defects

## Problem

A passing check can miss the defect it claims to detect. The verification ledger records a failing control, but producing that evidence by hand takes time and can obscure which defects the check actually catches.

## Proposed outcome

An operator or agent can run a reproducible mutation check for an existing ledger property. Factory tries a bounded set of small Python source changes in a disposable copy, records evidence when the property's check detects a defect, and reports surviving mutations that would benefit from stronger tests. Both the Factory CLI and MCP server expose the result.

## Affected users and systems

Factory hub contributors and reviewers, Python checks tracked in the verification ledger, and agents using the Factory CLI and MCP server.

## Constraints

- Reuse the ledger and red-evidence format from #3982.
- Keep mutations in a disposable copy. Preserve the source checkout.
- Count assertion failures from the property's own check as kills. Report syntax errors, unrelated crashes and timeouts separately.
- Start with the Factory hub and report the mutation score without a merge threshold.

## Open questions

None for the hub pilot.
