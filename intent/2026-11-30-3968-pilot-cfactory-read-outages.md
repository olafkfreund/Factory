---
status: approved
approved_digest: 36b1353ad826079b
issue: 3968
author: olafkfreund
---

# Keep acceptance-pilot guardrails working during CFactory read outages

## Problem

In the [paired P1/P5 CLI pilot](https://github.com/olafkfreund/Factory/issues/3882#issuecomment-7277097415), a CFactory work-item read returned HTTP 502 during P1 S5 while a detached TFactory job was active. The harness blocked further dispatch until the job reached a confirmed terminal state. The next attempt added bounded GET retries and passed the current P1 arm. The independent P1 arm hit another CFactory 502 during S3 and stopped before its acceptance suite could run.

Both work-item reads succeeded afterward. The underlying gateway failure is unverified. The harness lets an error on an observability read interrupt the same polling path that tracks registered tasks and spend.

## Proposed outcome

During a CFactory read outage, the paired harness can identify and monitor the registered AIFactory and TFactory work, preserve spend it has already observed, and enforce the remaining allocation wherever scoped source records support it. Missing spend stays explicit. If scope, budget enforcement, or a required stop cannot be confirmed, the harness blocks further dispatch.

Offline verification reproduces an outage in S3 with an active build and in S5 with an active detached verification job. It demonstrates recovery when scoped evidence is available, refusal when a required stop remains unconfirmed, and failure at X if the exact terminal receipts or reconciled totals remain unavailable. A recovered run passes X only after receipt reconciliation succeeds.

## Affected users and systems

Factory operators running the paired CLI acceptance pilot. The harness reads CFactory work items and exact receipts and uses scoped AIFactory and TFactory status and usage. The pilot implementation is currently on the local #3882 integration branch at `6c4258e`. The follow-up needs that behavior as its implementation baseline.

## Constraints

Preserve repository, project, task, and source-revision scope checks. Missing usage is never counted as measured zero. Keep the existing cap and deadline, keep mutation attempts single-shot, and preserve mandatory P1 receipt reconciliation at X. A detached TFactory job needs authoritative terminal evidence. Existing journey modes retain their result contracts.

This issue covers the outage behavior and offline verification. Runtime provider and model receipt gaps remain separate work under #3882. Live dispatch and deployment are outside this issue.

## Open questions

None for the intent. The spec will decide which source evidence is sufficient to keep enforcing the cap during an outage.
