---
status: draft
issue: 3882
spec: spec/2026-12-01-3882-pilot-runtime-receipts.md
coders:
  1: agy # Update the canonical schema and generated representations together.
  2: codex # Bind service receipts to actual execution and scoped readback.
  3: codex # Preserve and compare phase-scoped evidence fail closed.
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

Reference Factory `1e4facb`, AIFactory `a8a2394`, PFactory `6fdf1d6`, TFactory `5fd16bd6`, and CFactory `297c5bf`. Use the current approved target branch per repo. Factory's `files:` list applies only to the hub PR. The listed service seams are the scope for service-local artifacts. Each service change follows its own approved issue/PR workflow. Confirm the precise provider and readback paths in those plans before any service edits and return a Factory scope change for approval if required.

## Steps

1. **Define and generate the receipt type.** In Factory `apis/completion-events.asyncapi.yaml` (CompletionEvent schema), add the optional runtime list with bounded role, provider and model strings and explicit executed/unrun states. Prohibit identity fields on unrun entries. Update the Python and TypeScript templates in `scripts/gen_contracts.py:225,388`, run the generator, and commit the generated pair. Use the generated Python type in CFactory's vendored `apps/backend/cfactory/_contracts/factory_contracts/__init__.py` and explicitly carry runtime in the typed event in `apps/backend/cfactory/models.py:216`. Preserve it through persistence and timeline readback in `store.py` and test old and enriched receipt round-trips through `tests/test_event_ingest_idempotency.py` and `tests/test_store.py`. Roll out the consumer before enabling producer fields. Test with `python scripts/gen_contracts.py --check` and `python -m pytest -q tests/test_gen_contracts.py` at the hub, and the cited CFactory tests. Keep the shared generator as the source of truth.
2. **Capture identity where it is observed.** In PFactory start at `apps/backend/plan/service.py:108,2027,2051`, `plan/usage.py:61`, `plan/agent_api.py:173`, and `plan/completion.py:96`. Persist planning and review identity with the scoped session so a pre-emit P5 rejection can carry it without a work-item key. Record deterministic no-call paths as explicitly unrun. Verify with `tests/test_plan_usage.py` and `tests/test_plan_completion.py`. In AIFactory trace `apps/backend/agents/coder.py:1181` through `agents/token_attribution.py:138,611,671` and `apps/web-server/server/services/completion.py:600`. Carry the coding-phase provider with its served model, reuse scoped QA reviewer evidence, and expose both through the scoped task and terminal receipt. Verify `tests/test_token_attribution.py` and `apps/web-server/tests/test_completion_emitter.py`. In TFactory trace the verify execution result into scoped status and the receipt via `apps/backend/agents/triager.py:992`, the detached Job restoration and outbox in `agents/verify_dispatch.py:1690`, and task status aggregation at `apps/web-server/server/routes/tfactory_tasks.py:355`. Preserve each verification spec's actual identity and scope through restoration and outbox retry. Verify `tests/test_verify_dispatch.py` and `tests/test_completion_envelope.py`. Test one actual provider fallback at each capture seam. Service-local plan scope must name the directly connected provider runner or status adapter when the runtime values originate there.
3. **Read and compare scoped evidence in Factory.** In `scripts/e2e/run.py:639,706`, replace last-event and task-total identity heuristics with scoped reads. Verify the expected repo, execution ID, correlation key when applicable, and TFactory source SHA. Use scoped PFactory session evidence for P5, and keep TFactory pre- and post-merge roles separate. In `scripts/e2e/evidence.py`, retain only the allowlisted runtime fields. In `scripts/e2e/report.py:101,313`, deduplicate repeated observations, retain distinct identities, and emit reasons for missing, mixed, mismatched or unilateral runtime. Keep the current usage reconciliation and cost claims gates. Verify matching and rejected cases in `tests/e2e/unit/test_wiring.py` and `test_acceptance.py`: same identity, legacy absence, out-of-scope receipt, mixed/fallback, conflicting sources, deterministic unrun, unilateral shared role, and independent-only design. Include the P5 no-correlation and two-spec P1 cases.
4. **Review and sequence.** Verify generated output and land the additive relay/readback support before producer publication. Coordinate producer and final Factory reader changes using the service-local workflows. Partial rollout yields an inconclusive report for absent evidence. The manager checks service PR scopes, keeps the normal publish and deploy approvals, and runs the offline Factory regression suite. No credentials, raw diagnostics, production call or deployment is authorized here.

## Tests

- Factory `python scripts/gen_contracts.py --check`, `python -m pytest -q tests/test_gen_contracts.py tests/e2e/unit`, and a network-isolated four-arm dry run using `unshare --user --map-root-user --net python3 -m scripts.e2e.run --slice acceptance-pilot --dry-run --cap-usd 60 --campaign 3882-runtime-offline --evidence-root /tmp/factory-3882-runtime-offline`.
- Run the service tests in Steps 1 and 2 using their backend environments. Assert fixture receipts with matching identities round-trip, old receipts remain valid, and restored verification can report correct runtime on both scopes.
- Run pinned Ruff and mypy ratchets, `git diff --check`, the Factory artifact approval digest check, and the PR scope gate for the respective changes. Existing spend, confirmed stop, receipt and reconciliation tests must pass without changing their expectations.

## Rollback

Revert the Factory reader first, then producer fields, with the consumer and schema last. Old receipts remain readable. Preserve campaign evidence and leave budget enforcement intact.

## Deviations

None yet.
