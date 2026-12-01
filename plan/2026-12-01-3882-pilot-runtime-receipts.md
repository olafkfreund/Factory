---
status: approved
approved_digest: 49507a3a70a1a928
spec_digest: b41c11d64f2a5f02
issue: 3882
spec: spec/2026-12-01-3882-pilot-runtime-receipts.md
coders:
  1: codex # Update the canonical schema and generated representations together.
  2: codex # Preserve and compare phase-scoped evidence fail closed.
reviewers:
  - agy # Review the draft for producer attribution and rollout gaps.
  - agy # Review the final implementation independently of receipt logic.
files:
  - intent/2026-12-01-3882-pilot-runtime-receipts.md
  - spec/2026-12-01-3882-pilot-runtime-receipts.md
  - plan/2026-12-01-3882-pilot-runtime-receipts.md
  - apis/completion-events.asyncapi.yaml
  - scripts/gen_contracts.py
  - shared/factory-contracts/python/factory_contracts/__init__.py
  - shared/factory-contracts/ts/factory-contracts.ts
  - tests/test_gen_contracts.py
  - scripts/e2e/run.py
  - scripts/e2e/report.py
  - scripts/e2e/evidence.py
  - tests/e2e/unit/test_wiring.py
  - tests/e2e/unit/test_acceptance.py
dependencies: []
---

# Plan — Record runtime identity for paired acceptance journeys

Use an optional `runtime` list on the existing terminal receipt and scoped session or status response. An executed role entry holds its explicit role, provider and served model together. An explicitly unrun role holds its role and status, with no provider or model. Missing identity stays unknown. Use existing receipt ownership, correlation, task or spec ID, and revision binding. Keep all usage and rollup fields unchanged. Capture identity at the provider boundary and retain distinct observations. The comparison requires a unique, matching pair on each executed shared role. Any distinct fallback, unresolved execution identity, conflicting source, or unilateral execution leaves that pair inconclusive. Both arms may explicitly leave a role unrun. The independent designer remains an experimental role.

Reference Factory `1e4facb`, AIFactory `a8a2394`, PFactory `6fdf1d6`, TFactory `5fd16bd6`, and CFactory `297c5bf`. Use the current approved target branch per repo. Factory's `files:` list applies only to the hub PR. The service seams below inform separate service-local artifacts. Each service change follows its own approved issue/PR workflow. Confirm the precise provider and readback paths in those plans before any service edits and return a Factory scope change for approval if required.

## Steps

1. **Define and generate the receipt type.** In Factory `apis/completion-events.asyncapi.yaml`, add optional `CompletionEvent.runtime`, an array of up to 32 entries. An entry has `role` and `status`. Roles are `planning`, `plan_review`, `coding`, `code_review`, and `verification`. For `status: executed`, require `provider` (1–32 ASCII letters, digits, underscores or hyphens) and `model` (1–128 ASCII letters, digits, underscores, hyphens, dots or colons). For `status: unrun`, forbid both identity fields. The Factory reader maps each `verification` entry to the arm's pre- or post-merge role using the enclosing spec and source SHA. Update the Python and TypeScript templates in `scripts/gen_contracts.py:225,388` and regenerate both committed packages. Test optional-field compatibility, invalid entries, repeated and distinct valid identities with `tests/test_gen_contracts.py`.
2. **Read and compare scoped evidence in Factory.** In `scripts/e2e/run.py:639,706`, replace last-event and task-total identity heuristics with scoped reads. Verify the repo, task or spec, correlation key when applicable, and TFactory source SHA. Use the scoped PFactory session for P5 and keep TFactory's pre- and post-merge roles separate. In `scripts/e2e/evidence.py`, preserve allowlisted identities with their source and scope, keeping service readback and relay records distinct. Discard wrong-scope records, reject malformed records as incomplete evidence with a fixed diagnostic, and never record malformed payloads. In `scripts/e2e/report.py:101,313`, deduplicate identical observations and retain distinct pairs. An executed/unrun conflict or conflicting identities across sources makes the affected role inconclusive. Keep usage reconciliation and cost gates intact. Add Factory wiring and report cases for each wrong task, spec, correlation key and source SHA independently, plus conflicting scoped sources, malformed entries, mixed/fallback, deterministic unrun, unilateral shared roles, and independent-only design.
3. **Sequence the hub changes with the service handoffs.** Publish the additive canonical schema and generated outputs before service re-vendoring. Keep the Factory reader opt-in and require the service readback paths below to be available before live pilot evidence is claimed. Test the reader against legacy and enriched fixtures. Older or partially rolled-out receipts remain valid and yield incomplete identity. No credentials, raw provider diagnostics, production call or deployment is authorized by this plan.

## Service-local handoffs

These are coordination items. Each service needs its own approved implementation artifacts before edits or publication.

- **CFactory first.** In `apps/backend/cfactory/_contracts/factory_contracts/__init__.py`, vendor the generated canonical type. Preserve the optional field explicitly in `apps/backend/cfactory/models.py:216` and through the existing `store.py` timeline path. Run `python -m pytest -q tests/test_event_ingest_idempotency.py tests/test_store.py`. Assert round-trip preservation, no model-name or aggregate derivation, and compatibility with older data.
- **PFactory.** Start at `apps/backend/plan/service.py:108,2027,2051`, `plan/usage.py:61`, `plan/agent_api.py:173`, and `plan/completion.py:96`. Record actual planning and review execution pairs, scoped session readback for pre-emit P5 and explicit unrun for deterministic no-call paths. Run `python -m pytest -q tests/test_plan_usage.py tests/test_plan_completion.py`. Exercise duplicate observations, distinct actual identities and a provider fallback.
- **AIFactory.** Trace `apps/backend/agents/coder.py:1181` through `agents/token_attribution.py:138,611,671` and `apps/web-server/server/services/completion.py:600`. Pair the coding provider and model at execution, reuse scoped QA reviewer evidence, and expose both through scoped task and terminal readback. Run `python -m pytest -q tests/test_token_attribution.py apps/web-server/tests/test_completion_emitter.py`. Exercise duplicate observations, distinct actual identities and a provider fallback.
- **TFactory.** Trace verify execution into scoped status and receipt via `apps/backend/agents/triager.py:992`, detached Job restoration and outbox in `agents/verify_dispatch.py:1690`, and `apps/web-server/server/routes/tfactory_tasks.py:355`. Verify separate spec and SHA bindings through restoration and outbox retry. Run `python -m pytest -q tests/test_verify_dispatch.py tests/test_completion_envelope.py`. Exercise repeated and distinct actual identities and a provider fallback.

## Tests

- Factory `python scripts/gen_contracts.py --check`, `python -m pytest -q tests/test_gen_contracts.py tests/e2e/unit`, and a network-isolated four-arm dry run using `unshare --user --map-root-user --net python3 -m scripts.e2e.run --slice acceptance-pilot --dry-run --cap-usd 60 --campaign 3882-runtime-offline --evidence-root /tmp/factory-3882-runtime-offline`.
- Run the service tests in Steps 1 and 2 using their backend environments. Assert fixture receipts with matching identities round-trip, old receipts remain valid, and restored verification can report correct runtime on both scopes.
- Factory pinned tools: `ruff format --check scripts tests`, `python3 scripts/ratchet_lint.py --base origin/main --package scripts,tests`, `python3 scripts/ratchet_lint.py --tool mypy --base origin/main --package scripts,tests`, `git diff --check origin/main...HEAD`, `python3 -I scripts/check_artifact_approvals.py --slug 2026-12-01-3882-pilot-runtime-receipts` and `env BASE_SHA="$(git rev-parse origin/main)" HEAD_SHA="$(git rev-parse HEAD)" HEAD_DIR="$PWD" HEAD_REF="$(git branch --show-current)" PR_AUTHOR=olafkfreund PR_BODY="$(cat "$PR_BODY_FILE")" python3 -I scripts/artifact_gate.py`. Existing spend, confirmed stop, receipt and reconciliation tests must pass without changing their expectations.

## Rollback

Revert the Factory reader first, then producer fields, with the consumer and schema last. Old receipts remain readable. Preserve campaign evidence and leave budget enforcement intact.

## Draft review

Gemini 4 Neon Medium confirmed the fail-closed comparison requirement. It found scope, schema, conflict handling, verification and reviewer independence gaps. The hub steps now stay within the declared files, service edits require separate gates, and the wire shape and negative tests are explicit. The final reviewer differs from the hub implementer. The review did not inspect source or execute tests.

## Deviations

None yet.
