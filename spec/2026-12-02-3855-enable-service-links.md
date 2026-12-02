---
status: approved
approved_digest: 5c4d10ffd9e24fbe
intent_digest: eaa32dfd49726fe7
issue: 3855
intent: intent/2026-12-02-3855-enable-service-links.md
---

# Spec: build Job pods from the hub job_dispatch.py get no service-link env

## Design

1. **Hub canonical.** In `scripts/job_dispatch.py` `build_job_manifest`, add
   `"enableServiceLinks": False` to `pod_spec`, next to `restartPolicy` and
   `automountServiceAccountToken`, with a one-line comment naming
   TFactory#1625. Every Job this function returns then has no service-link
   variables. `KUBERNETES_SERVICE_HOST`/`_PORT` stay: Kubernetes injects those
   for the API server regardless of this field, and DNS names are unaffected.
2. **Self-test.** `_selftest()` requires
   `ps["enableServiceLinks"] is False`, so `python3 scripts/job_dispatch.py`
   (run by `contracts.yml`) fails if the field goes missing.
3. **Policy check unchanged.** `assert_job_policy` is not extended. TFactory
   builds its own manifests and calls it; widening it would turn a hardening
   default into a contract change for every caller. That is not part of this
   issue.
4. **Consumers, after the hub merges.** AIFactory and TFactory each open one
   PR on `dev`: copy the hub canonical byte-for-byte to their registered path
   (`apps/backend/core/job_dispatch.py`,
   `apps/backend/tools/runners/job_dispatch.py`), and move `HUB_PIN_SHA` in
   `.github/workflows/verification-core-drift.yml` to the hub merge commit in
   the same PR. If other canonicals in that workflow changed between the old
   pin and the new one, re-vendor them too, or the gate stays red. PFactory is
   not a consumer and gets no change.

## Alternatives rejected

- **Set the field per consumer.** That is the fork-with-a-citation shape
  Factory#483 removed, and the drift gate rejects local edits anyway.
- **Make it a `JobSpec` option.** No caller wants service links. A default
  with no knob is smaller and has nothing to misconfigure.
- **Enforce it in `assert_job_policy`.** See design point 3.

## Risks

- A build or verification command that relied on `<SVC>_PORT` /
  `<SVC>_SERVICE_HOST` breaks. A search of AIFactory, TFactory and the hub
  (2026-12-02) found no such reader. The only match was
  `KUBERNETES_SERVICE_HOST`, which is unaffected.
- Moving the pin can drag in unrelated canonical changes for the products
  (design point 4). The product PR's drift job shows exactly which files
  differ.

## Verification

- `python3 scripts/job_dispatch.py`: the self-test passes, and fails with
  the new field removed (red run, recorded in the PR).
- Hub CI green: `contracts.yml` and the artifact gate.
- Each product PR: `verification-core-drift` green at the new pin, plus its
  backend unit tests.
- After the next AIFactory deploy, a new build Job pod's env has no
  `REDIS_PORT`:
  `kubectl -n factory get pod <build-pod> -o jsonpath='{.spec.enableServiceLinks}'`
  prints `false`.
