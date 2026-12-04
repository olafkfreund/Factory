---
status: approved
approved_digest: 319ec5226bba05b2
issue: 3982
author: olafkfreund
---

# Intent: Keep verification evidence current with the code it covers

## Problem

A successful check in a Factory plan can survive changes to its covered code. Reviewers have to work out which results still apply, and a missing or stale result can read as current verification.

## Proposed outcome

The Factory hub can record a property, the code it covers, and a check with its current result. Changing covered code makes its evidence stale. A pull request touching a tracked property fails if that result is stale, broken, or has no recorded failing run. Operators and agents can inspect coverage and run the same checks through the existing Factory CLI and MCP server.

## Affected users and systems

Factory hub contributors, reviewers, the artifact workflow, and agents using the Factory CLI and MCP server.

## Constraints

- Start with tracked properties in the hub's scripts/ and shared/ directories.
- Keep the property definition linked from its spec and the evidence linked from its plan.
- Do not expose the host environment to check commands. Hosted PR validation must treat ledger entries as data.
- Require structured confirmation before accepting an exhaustive result.
- Keep automated mutation, model checking, and product rollout in their follow-up issues.

## Open questions

None.
