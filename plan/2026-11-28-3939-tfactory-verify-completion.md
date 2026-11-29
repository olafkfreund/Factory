---
status: approved
approved_digest: f3feea791e63a184
spec_digest: bef7c50567e56cde
issue: 3939
spec: spec/2026-11-28-3939-tfactory-verify-completion.md
coders:
  1: codex # The packed restore and queue handoff must survive restart and retry.
  2: codex # A single receipt selection must serve all three accounting views.
  3: codex # The E2E oracle must compare independently identified source records.
  4: codex # One deployment setting must reach the web process and its durable volume.
reviewers:
  - agy # Draft plan review checks the restore boundary, accounting semantics and release order.
  - agy # Fresh diff review checks the approved plan and the implementation from another provider.
---

# Plan for TFactory verify Job completion telemetry

TFactory publishes an authenticated completion event for each packed verify Job with successfully restored terminal evidence. It queues the envelope durably before recording restoration as complete. CFactory totals the latest measured terminal receipt for each TFactory spec on a work item. A registered P1 proves that the pre-merge and post-merge receipts reach the same correlation key and reconcile against each source record.

Implement on issue branches in isolated worktrees from each repository's current integration branch. The Factory plan belongs with the Factory proof. Link the intent, spec and plan in each implementation PR, and link all PRs from #3939. The manager owns integration and verification.

## Steps

1. **Queue packed Job completions from the TFactory control plane.** In `TFactory/apps/backend/agents/verify_dispatch.py:1622`, retain the durable terminal Job lookup and pass the packed restore a completion enqueue callback when the web relay and webhook are configured. In `verify_workspace.py:410`, verify the matching push-back marker, terminal archive `status.json`, and archive copy before invoking the callback. Build the envelope from that Job's unpacked spec with the existing verdict and correlation logic in `triager.py:828`. Keep the spec task identity, original event time and measured usage. Omit usage when the archive recorded none. Use a deterministic UUID derived from the durable Job ID for the envelope ID. A new Job ID produces a new event. A valid terminal failure can publish its failure verdict. Keep missing push-back, invalid terminal evidence and a failed copy from publishing success. Keep the current reaper, in-process notifier and already-restored markers.

   Use the existing `completion_outbox.py:219` enqueue and web relay. Add a narrow enqueue-if-absent path that preserves an existing entry's retry state. Write the restore marker after enqueue succeeds. Treat queue write errors as publication retry, outside the archive restore retry budget. An event already delivered before the marker was written can be sent again with the same ID. Use the current correlation refusal behavior and finish restoration when the builder cannot produce a key. The relay uses its existing webhook auth, retry and dead-letter logic. Keep the webhook URL and shared token out of the detached Job manifest.

   **Check** `pytest -q tests/test_verify_workspace.py tests/test_verify_dispatch.py tests/test_completion_outbox.py tests/test_triager_completion_webhook.py tests/test_web_completion_relay.py` in the TFactory backend environment. Exercise a fake authenticated sink, wrong or missing marker, missing or nonterminal archived status, failed copy, stable retry IDs, new Job IDs, missing and zero usage, and queue failure and replay around the marker. Confirm that a pending retry retains its backoff. Assert the Job environment omits the webhook settings and shared token.

2. **Aggregate distinct TFactory receipts in CFactory.** In `CFactory/apps/backend/cfactory/copilot/tools.py:46,95,128`, select usage-bearing TFactory terminal timeline events by task ID. Use the newest measured event by canonical event time, with timeline order as the tie-breaker. Ignore worker, progress, transient and usage-free events. The same task's cumulative receipt replaces its prior contribution, and different task IDs add. Reuse the selector for the token endpoint, overview cost and billing summary. Derive billing from event provider breakdowns or its worker data. Use the service slice's existing fallback only when no terminal usage receipts qualify. Keep the latest service state, other producers and response shapes. Reuse `store.py`'s event-ID deduplication without a migration.

   **Check** `pytest -q tests/test_tokens.py tests/test_copilot_tools.py tests/test_store.py` in the CFactory backend environment. Ingest 10 and 20 tokens with distinct costs under one key. Check two timeline entries, 30 tokens, and both costs in each applicable total. Verify duplicate event IDs, later cumulative snapshots, delayed older snapshots, missing or measured zero usage, provider and worker billing paths, fallback and isolation across keys.

3. **Require complete P1 reconciliation in Factory.** Update X in `scripts/e2e/run.py:295` and carry the needed P1 stage facts through `scripts/e2e/stages.py:575`. Reuse the registered TFactory project and the post-merge spec identity returned by S5. Resolve the pre-merge spec by the AIFactory task's spec suffix in the scoped TFactory task listing, then confirm the registered project, repo and correlation key. Require a source SHA equal to or an ancestor of the reviewed PR head in the registered GitHub repo. In both pilot records the pre-merge verifier's source was one commit behind the final reviewed PR head. Confirm the post-merge spec's source matches the exact merge SHA and that the two spec identities differ. Resolve event aliases only within the scoped project. Wait for both receipts within the existing X journey deadline, since restore completes before the async relay can deliver.

   Read each scoped spec via `scripts/e2e/services.py:143` and compare its usage to the selected CFactory terminal receipt by spec identity. Compare the CFactory work-item token and cost total to those two receipts plus the other measured producers. Retain the independent AIFactory cost check and current tolerances for metered amounts. Report missing receipts separately from amount mismatches, and require both for the P1 proof. Keep P5's no-build flow and the pilot's missing runtime model or provider reporting.

   **Check** `PYTHONPATH="$PWD" pytest -q tests/e2e/unit` and `python3 -m scripts.e2e.run --journey P1:cli:1 --dry-run`. Add scoped cases in `tests/e2e/unit/test_wiring.py` and `test_harness.py` for late delivery, two matching receipts, one missing receipt, wrong origin or revision, and a usage mismatch. Prove a matching partial subtotal cannot satisfy P1 X.

4. **Wire the existing relay in GitOps.** In `factory-gitops/apps/tfactory/manifests/manifests.yaml:470`, set `APP_COMPLETION_RELAY_ENABLED=true` on the TFactory web container. Reuse the configured completion URL and token references, and verify the web relay's outbox resolves onto the existing mounted data volume. Keep the in-process sender's separate outbox flag at its existing value. Use the usual image release and pin workflow. CFactory accounting can release first, followed by the TFactory code and web relay configuration.

   **Check** `kustomize build apps/tfactory/manifests`. Inspect the rendered web container's flags and volume without printing credentials. Validate the detached Job's separate environment through TFactory's manifest unit tests. No apply is required to validate the manifest.

5. **Verify the released path.** After the owner deploys the paired service releases and relay configuration, check the pinned revisions and run one existing guarded journey with `python3 -m scripts.e2e.run --journey P1:cli:1 --live --cap-usd 15 --campaign <unique-3939-campaign>`. Use the synthetic registered repo and scoped access. Confirm the service merge, five TFactory signals and a green hidden check on the merge SHA. Confirm two terminal event IDs, one shared correlation key, and separate pre-merge and exact merge-revision identities. Reconcile per-spec token and cost values against both TFactory source records and the CFactory total. Report verified and missing fields on #3939. Use the existing registry-only sweeper for test resources.

## Tests

Run each step's focused tests before handoff, then run `git diff --check` in every changed repository and the existing CI checks. The manager gets a fresh read-only diff review from Agy using this approved plan and the implementation diffs. Record review findings and the live P1 result separately. Offline checks cover the failure and retry paths. Live P1 establishes that the deployed receipt path works.

## Implementation notes

- Step 1 preserves a copied receipt on the control-plane volume when the outbox write fails. The next sweep retries its saved envelope if a newer Job has replaced the worker reference or the old spec has been removed. Pending and dead-lettered entries keep their state. The relay can repeat delivery with the same event ID after a restart.
- Step 2 also serializes concurrent event writes for the same work item with a row lock on PostgreSQL and an immediate transaction on SQLite. A local two-writer reproduction demonstrated that a read-modify-write race could drop one of the receipts before the rollup saw it. The timeline view orders delayed events by their original timestamp and keeps its latency nonnegative. No database migration is needed.
- Step 3 checks the pre-merge source is after the recorded PR base and lies on the reviewed head's ancestry. It registers the verified handoff spec and refuses an ambiguous listing. Both historical P1 handoffs satisfy this tighter range. The oracle accepts older source records with both token components and filters malformed receipts before selecting the newest one.
- Step 4 pairs the relay flag with the TFactory image that implements packed completion. Start the P1 proof after the release rollout has finished so both verification Jobs are observed by the new control plane.

## Rollback

Revert the web relay setting alongside the TFactory release if publication has to stop. Preserve queue files for diagnosis and replay. CFactory can roll back its read-side accounting without removing stored timeline events. Revert the Factory X changes if the services are rolled back. Keep the correlation-key fix already shipped in #3940 and retain the sanitized P1 evidence.
