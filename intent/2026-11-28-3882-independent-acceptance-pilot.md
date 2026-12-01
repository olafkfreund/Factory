---
status: approved
approved_digest: 76d6bf4ff778a8d3
issue: 3882
author: olafkfreund
---

# Intent for the independent acceptance pilot

## Problem

The Factory end-to-end campaign checks that TFactory verifies the merge SHA and that a separate hidden suite passes. It does not measure whether designing acceptance tests before seeing the implementation catches additional failures, or how much time and cost that adds. A green result also needs enough evidence to explain which acceptance criteria were exercised on the tested revision.

## Proposed outcome

Run the current and pilot workflows on the same P1 and P5 fixtures with the same entry point and model configuration. Record the actual model used for each role. Show which acceptance criteria were covered, whether the evidence belongs to the tested revision, what each workflow caught, how often it needed a handback, and the elapsed time and measured cost. P1 should pass on its reference implementation, and P5 should stop because its criteria contradict each other. A stale result must never count as a pass.

The production P1 baseline on 2026-11-28 passed the hidden suite and the harness's cost reconciliation check. CFactory showed all three service states, but its timeline had no TFactory terminal event and the work item had no TFactory usage. Keep that gap visible under #3939 and report costs only for services with measured usage.

## Affected users and systems

Factory campaign operators and reviewers, the #3882 harness, PFactory's approved spec, TFactory's test generation and verification, and CFactory's evidence view.

## Constraints

Preserve the existing intent, spec, and plan approvals, signed handoff, and merge policy. Acceptance-test design can use the approved spec and base revision. The independent hidden suite stays outside the candidate repository. Use the existing test repo guard and campaign limits. An unmeasured cost or unrun check stays explicit in the results.

## Open questions

None for the intent. The spec will define the evidence required to call the pilot useful and how to handle a run with incomplete usage.
