---
status: approved
approved_digest: f9038e958339bbda
issue: 3939
author: olafkfreund
---

# Intent for TFactory verify Job completion telemetry

## Problem

TFactory restores terminal verdicts from detached verify Jobs, but CFactory can show a triaged polling status without a terminal TFactory event or usage for the same correlated work item. This makes a successful verification look incomplete and leaves campaign cost totals incomplete.

This happened on the P1 runs documented in #3882. The deployed TFactory configuration enables detached verify Jobs and configures the completion webhook on the web process. A local manifest build from the deployed TFactory revision showed that the detached Job inherits neither the completion webhook setting nor the shared API credential. The registered P1 pre-merge and post-merge spec records still have their own nonzero usage, while CFactory has no terminal TFactory events or usage for either correlated item. The job-side notifier requires the webhook setting, and the control-plane restore path restores the status and verdict without a terminal publication step.

CFactory has a second gap once events arrive: it keeps both terminal events in the timeline but uses the latest TFactory usage slice for the rollup. In a local store, two distinct terminal runs with 10 and 20 tokens produced two timeline entries and a 20-token total.

## Proposed outcome

For each detached verify Job whose terminal evidence is restored, CFactory receives a terminal TFactory event and the associated usage under the registered correlation key. Consumers can distinguish the pre-merge and post-merge verification runs. Retrying publication cannot duplicate timeline entries or spending, and a failed restore cannot publish a successful verdict. A P1 live check proves both TFactory terminal events and their usage arrive and can be reconciled under the same work item.

## Affected users and systems

TFactory verify Jobs and workspace restoration, CFactory timeline and token rollups, and Factory campaign operators using #3882.

## Constraints

Keep the shared CFactory webhook credential in the control plane. Preserve existing correlation validation, verdict handling, and in-process verification. Treat missing usage as missing and preserve the distinction between an event delivery failure and a verification failure. Use registered test resources for live proof.

## Open questions

None for intent review. The spec must identify the authoritative handoff between a restored terminal record and retryable publication, including duplicate and restore-failure handling.
