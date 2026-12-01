---
status: approved
approved_digest: f45ee7a2a82792fe
issue: 3882
author: olafkfreund
---

# Intent — Record runtime identity for paired acceptance journeys

## Problem

A paired acceptance report needs the provider and model that actually ran each shared role. The December 1 P1 control had model names but missing provider identity for the coder and TFactory, while PFactory's runtime was unknown. Task-level provider totals cannot establish which provider ran an individual phase. [December 1 campaign evidence](https://github.com/olafkfreund/Factory/issues/3882#issuecomment-7306466801)

## Proposed outcome

For each executed shared role, the paired report can identify the provider and model from evidence tied to the actual execution. Pre-merge and post-merge verification have separate evidence. A model or provider fallback is visible, and the report keeps a pair inconclusive when identity is missing or differs between arms. An expected stop records which roles never ran.

## Affected users and systems

Pilot operators, the Factory harness and shared event contracts, PFactory planning, AIFactory coding and review, TFactory verification, and CFactory receipt storage and readback.

## Constraints

Preserve existing receipt compatibility and correlation, budget reconciliation, and expected-stop behavior. Keep credentials, prompts, and raw provider diagnostics out of receipts and reports. Use the existing task and completion evidence paths where they can carry execution identity.

## Open questions

Determine which producer already emits evidence at the required phase or spec scope and which producers need to add it. The spec should document how a role with multiple actual runtime identities is reported.
