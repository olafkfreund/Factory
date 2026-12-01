---
status: approved
approved_digest: b41c11d64f2a5f02
intent_digest: f45ee7a2a82792fe
issue: 3882
intent: intent/2026-12-01-3882-pilot-runtime-receipts.md
---

# Spec — Record runtime identity for paired acceptance journeys

## Design

Add an optional runtime identity list to existing terminal completion receipts and to the scoped task or session readbacks used by the pilot. Each entry identifies a known execution role and the actual provider and model together. Reuse the receipt's correlation key, task or spec ID, and source revision where applicable. The hub's `shared/factory-contracts` owns the additive shape and CFactory's typed completion model explicitly preserves it through ingestion, persistence, and timeline retrieval. Leave token, cost, and legacy fields unchanged. A legacy receipt with no runtime list remains valid.

Populate identities where the service observes execution:

- PFactory records planning and plan review from their execution results or provider adapter and retains them on the scoped plan session. This supplies receipt evidence when P5 stops before emission and has no CFactory correlation key. A deterministic path with no provider call explicitly records the associated role as unrun.
- AIFactory attaches observed provider/model pairs to coding and review execution evidence. Existing QA reviewer evidence already has both values when present. The coding source needs phase-scoped provider attribution. Task-wide provider totals and requested phase models do not establish it.
- TFactory records identities on each verification spec's terminal receipt and status readback, including the detached Job restored by the normal receipt path. The pre-merge and post-merge specs stay distinct, and each identity must be bound to the matching spec and source revision.
- CFactory forwards the producer record intact. It does not derive providers from model names or select one from an aggregate.

In Factory's `scripts/e2e/run.py` and `report.py`, read the scoped execution evidence, deduplicate identical records, and retain distinct provider/model pairs. Compare shared roles only when each executed role has one unambiguous pair on both arms. Missing, conflicting, or multiple distinct pairs make the comparison inconclusive, with the observed identities retained for diagnosis. A role explicitly unrun in both arms needs no receipt. A role that ran on one side only is incomparable unless it is an experimental role such as the independent designer. Conflicting scoped sources remain visible and cannot produce a comparable verdict. Preserve the existing revision and usage gates.

## Alternatives rejected

- Infer the provider from the model name, task-wide usage, or the requested profile. These can hide an execution-time fallback.
- Treat the last service event or latest spec as the whole role's runtime identity. That can overwrite an earlier identity or collapse the two verification scopes.
- Require new fields on historical events or add a dedicated provenance service. Existing receipt and status paths can carry the data.

## Risks

During a partial rollout, some valid older events have no execution identity. The pilot reports those pairs as inconclusive. Runtime attribution must survive detached TFactory Job restoration, and CFactory needs explicit round-trip coverage because its typed usage model ignores unrecognized fields.

## Verification

- Verify producer capture on successful execution, fallback, and deterministic planning. Exercise identical repeated observations and two different actual identities in one role.
- Verify legacy and enriched receipt compatibility and CFactory round-trip persistence. Prove that a receipt for another task, spec, correlation key, or SHA cannot satisfy the matching role.
- Verify P5 scoped session readback without a correlation key, and independent P1 pre- and post-merge receipt lookup. Missing or different identity keeps the pair inconclusive. Existing budget, stop, and usage-reconciliation tests continue to pass.
