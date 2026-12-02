---
status: approved
approved_digest: eaa32dfd49726fe7
issue: 3855
author: olafkfreund
---

# Intent: build Job pods from the hub job_dispatch.py get no service-link env

## Problem

Kubernetes injects one set of service-link variables into every pod for each
Service in its namespace, for example `REDIS_PORT=tcp://10.x.x.x:6379` because
namespace `factory` has a `redis` Service. Jobs built from the hub canonical
`scripts/job_dispatch.py` inherit them. A program under test that reads
`REDIS_PORT` as a number crashes (TFactory#1625).

TFactory#1626 set `enableServiceLinks: false` on its own Job builders, but it
could not change its vendored `job_dispatch.py`: the drift gate rejects local
edits. AIFactory build Jobs, which use `build_job_manifest`, still get the
variables.

## Proposed outcome

Every Job manifest that `build_job_manifest` returns sets
`enableServiceLinks: false` on the pod spec, and the module's self-test fails
if it does not. After the hub change merges, AIFactory and TFactory re-vendor
the file and bump their pins, so their build Jobs no longer carry the
variables.

## Affected users and systems

- Hub: `scripts/job_dispatch.py` and its self-test (run by `contracts.yml`).
- Consumers registered in `scripts/check_verification_core_drift.py`:
  AIFactory `apps/backend/core/job_dispatch.py` and TFactory
  `apps/backend/tools/runners/job_dispatch.py`. PFactory does not vendor the
  file (pooled workers, no Job manifests), so the issue's mention of PFactory
  build Jobs does not apply.

## Constraints

- In-cluster DNS still resolves Services by name; only the legacy `*_PORT`,
  `*_SERVICE_HOST` variables go. No consumer may depend on them: check before
  merging.
- Byte-exact vendoring: the products copy the hub file unchanged, then bump the
  pin in the same PR, or the drift gate turns red.

## Open questions

None.
