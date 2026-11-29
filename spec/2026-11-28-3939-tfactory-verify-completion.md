---
status: approved
approved_digest: bef7c50567e56cde
intent_digest: f9038e958339bbda
issue: 3939
intent: intent/2026-11-28-3939-tfactory-verify-completion.md
---

# Spec for TFactory verify Job completion telemetry

## Design

### Publish from the control plane

- TFactory's packed workspace restore in `apps/backend/agents/verify_dispatch.py` and `verify_workspace.py` owns publication. Require the dispatched Job's durable terminal row and the matching push-back marker. Require a terminal `status.json` from that archive and a successful copy of the evidence. Build the event from the checked archive for that Job so an older or newer run's files cannot enter the envelope. Preserve each spec's correlation key and task identity, so the pre-merge and post-merge specs appear as distinct events on the same CFactory work item.
- Reuse the completion envelope and verdict checks in `apps/backend/agents/triager.py`. Give the event a deterministic ID derived from the durable Job ID. A real redispatch has its own Job ID. A terminal failure in a valid restored archive can publish its failure outcome. Missing push-back, invalid terminal evidence, and failed restores cannot publish success. Keep existing reaper failure handling and in-process verification behavior.
- Enqueue through `apps/backend/agents/completion_outbox.py` after evidence is copied and before recording restore completion for telemetry-enabled dispatches. The successful restore marker is written only after the event has been durably accepted by the outbox. A queue-write failure leaves the dispatch eligible for retry and is recorded separately from archive restore failure. A retry for an already queued ID preserves its backoff. If the relay delivered the event before a restart could record restore completion, the repeated delivery carries the same ID. CFactory's existing event-ID deduplication absorbs it. Correlation refusal retains the existing no-send behavior and allows restoration to finish.
- Use TFactory's existing control-plane relay and webhook authentication. Enable the relay on the web process wherever this publication path is enabled. Delivery failures follow the existing retries and dead-letter handling. Detached Jobs continue to run without the shared webhook credential. Preserve an absent usage block as absent and a measured zero as zero. Existing restored markers retain their meaning and require no event backfill.

### Count distinct TFactory specs in CFactory

- Use the existing WorkItem event timeline in `apps/backend/cfactory/store.py` and the read-side totals in `apps/backend/cfactory/copilot/tools.py`. For TFactory, group usage-bearing terminal events by task ID within the work item and use the latest measured snapshot per task by event time. TFactory status usage accumulates for a spec, so repeated terminal snapshots for the same task replace its contribution. Distinct spec IDs contribute separately. Events without usage, transient events and worker events contribute no terminal measurements.
- Use the same selected receipts for the token endpoint, overview cost and billing summary. Preserve the latest service slice for status and live readback, and use its existing usage fallback when an item has no qualifying terminal receipts. Keep the other producers' accounting and the existing API shapes. Derive TFactory billing breakdowns from the selected receipts' documented breakdowns or worker data when available.
- Update Factory's E2E X reconciliation in `scripts/e2e/run.py` to account for the same set of TFactory runs. For the registered P1 proof, require both scoped terminal receipts and reconcile each against its TFactory source record, then reconcile the CFactory work-item total against those two receipts and the other measured producers. Report an absent receipt as missing even if the observed subtotal reconciles. Leave the separate shared-role model and provider coverage gap visible in the pilot report.

## Alternatives rejected

- **Forward webhook settings and the shared credential to Jobs.** A Job runs candidate verification and has a different trust boundary from the control plane. The control plane already has the archive, durable Job ID, credential and relay.
- **Send one best-effort webhook after recording restore.** A crash or webhook outage would lose the only publication attempt.
- **Sum every timeline event or attach the accumulated total to the latest service slice.** The former double-counts cumulative snapshots. The latter assigns several specs' spend to a single task and breaks consumers that reconcile usage per task.

## Risks

- **Crash or outage at the restore boundary.** Test the interval between copying evidence and durable enqueue, and between enqueue and recording restore completion. Keep evidence validity, restoration and webhook delivery observable separately.
- **Older deployments and events.** Deploy the CFactory read-side change and TFactory relay setup before claiming the fix works live. Older items with only snapshot data keep their fallback. Both services keep the existing event contract and correlation rules.

## Verification

- **TFactory.** Test matching-Job restore and authenticated relay against a fake sink with nonzero source usage. Cover retry after enqueue failure, repeated delivery with the same ID, distinct Job IDs, missing usage, and incorrect or missing push-back and terminal evidence. Confirm the Job manifest omits the webhook credentials and existing in-process completion tests pass.
- **CFactory.** Ingest distinct terminal specs with 10 and 20 tokens and distinct costs under one key. Assert two timeline entries and a 30-token rollup. Redeliver an event and assert the same counts. Send an older same-task sample out of order, a later cumulative sample, and a missing-usage event. Check work-item totals, overview cost, billing breakdowns, legacy fallback and isolation between correlation keys.
- **Factory.** Test X with both receipts, with a receipt missing and with a mismatched amount. After the service releases and relay configuration are live, run a registered P1 journey. Confirm pre-merge and exact merge-revision specs deliver separate terminal events to one correlation key. Reconcile their token and cost receipts to both TFactory records and the CFactory work-item total. Record the evidence on #3939.
