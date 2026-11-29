---
status: approved
approved_digest: 31a0f524da196c46
issue: 3961
author: olafkfreund
---

# Intent: verify checked-in pytest evidence in P1

## Problem

The guarded P1 run on TFactory 0.14.13 stopped at S5 even though the service merged the PR
and the hidden suite passed on the exact merge revision. The harness required the same five
generated-test signals on every verdict row. All 19 generated rows contained the signals.
The checked-in suite reported 36 executed tests and zero failures on the merge revision,
but its execution evidence had a different shape. The automated oracle reported zero signals
and did not reach its telemetry check.

An independent scoped read-back of the same run reconciled both distinct TFactory terminal
receipts with their source counts and costs on one CFactory work item.

[Issue](https://github.com/olafkfreund/Factory/issues/3961) · [Live P1 PR](https://github.com/olafkfreund/e2e-20261129-P1-1795977951128153386/pull/2)

## Proposed outcome

P1 recognizes both supported verdict formats and reaches its existing telemetry check when all
required evidence is present. It still rejects a missing generated signal, missing or failing
required suite, wrong revision, or failed hidden check. A fresh guarded run proves the normal
service merge, exact-revision testing and both matching receipts through the unmodified gate
criteria.

## Affected users and systems

The Factory P1 end-to-end harness and its consumers. TFactory supplies generated verdict signals
and checked-in suite execution evidence. CFactory records usage receipts for reconciliation.

## Constraints

Preserve all five generated signals, the exact merge revision, the hidden suite, and both
independent receipt checks. A source-only report cannot satisfy the generated-test requirement.
Keep the original red run record and verify the change offline before another guarded attempt.

## Open questions

None.
