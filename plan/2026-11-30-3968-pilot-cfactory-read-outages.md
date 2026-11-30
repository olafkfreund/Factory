---
status: draft
issue: 3968
spec: spec/2026-11-30-3968-pilot-cfactory-read-outages.md
coders:
  1: codex # Keep the transient classification narrow at the transport boundary.
  2: codex # Bind source usage to scoped resources and deduplicate cumulative samples.
  3: codex # Keep cap enforcement, reservations, and stop confirmation independent.
  4: codex # Preserve exact reconciliation and report incomplete evidence.
reviewers:
  - agy # Review the draft for spend and stop safety and complete verification.
  - agy # Review the implementation independently of the Codex worker.
files:
  - plan/2026-11-30-3968-pilot-cfactory-read-outages.md
  - scripts/e2e/services.py
  - scripts/e2e/cost.py
  - scripts/e2e/stages.py
  - scripts/e2e/journey.py
  - scripts/e2e/run.py
  - scripts/e2e/evidence.py
  - scripts/e2e/report.py
  - tests/e2e/unit/test_wiring.py
  - tests/e2e/unit/test_harness.py
  - tests/e2e/unit/test_safety_review.py
dependencies: []
---

# Keep acceptance-pilot guardrails working during CFactory read outages

During S3 and S5, let the paired CLI pilot keep polling through temporary CFactory read unavailability only while it has enough independently scoped usage to enforce its cap. Retain observed spend, keep stop confirmation independent of CFactory, and require fresh CFactory terminal receipts and reconciliation for a passing P1 X. The two live failures are recorded in [Factory #3882](https://github.com/olafkfreund/Factory/issues/3882#issuecomment-7277097415). Runtime provider and model provenance, infrastructure changes, and live dispatch are outside this task.

## Implementation baseline

The paired pilot is local at `6c4258e`. The line references below use that revision. After plan approval, create a separate local integration worktree from `6c4258e` and merge the approved #3968 artifact branch into it. Check the #3968 delta from that combined parent against the file list before dispatching the worker. The worker changes only the declared code and tests and returns the diff. The manager records any deviations and commits after review. A publishable #3968 PR needs the #3882 baseline integrated separately first. Do not present the two issues' combined history as a scoped #3968 implementation PR or rewrite the older approvals.

## Steps

1. **Classify temporary reads.** In `scripts/e2e/services.py:97`, distinguish an exhausted connection, network, or timeout result and HTTP 502, 503, or 504 on CFactory GETs with a narrow, typed error. Preserve the existing bounded retries and defaults. Only the paired monitoring and paired X paths consume the temporary condition. Authentication or other non-transient errors, malformed payloads, and wrong correlation keys still fail. A missing work item gives no usage or terminal evidence. Preserve the existing ordinary request and observation contracts and single-attempt mutations.

   **Check** Extend the real transport-seam tests near `tests/e2e/unit/test_wiring.py:111`. Exercise recovery on retry, exhaustion on each eligible status and a network failure, and the unchanged 401, 404, malformed payload, wrong-key, non-CFactory GET, and mutation behavior. Run `pytest -q tests/e2e/unit/test_wiring.py`.

2. **Keep scoped usage and independent observations.** In `scripts/e2e/stages.py:444,489,519` and `scripts/e2e/cost.py:30`, retain the verified AIFactory task and separately identified TFactory specs discovered by the existing registry, project, repo, correlation key, and revision checks. Treat a successfully read but unverified dispatch as unresolved. Maintain the greatest valid cumulative observation per scoped resource, including a separate key for each TFactory spec. Combine source and relay observations by taking the maximum for a matching identity, then sum distinct identities. Keep independently recorded design and PFactory spend. For an unavailable CFactory read, preserve the last valid work-item observation for reporting only. Tell the paired driver which spend is measured, whether the work-item read is available, whether identity is unresolved, and whether the budget can still be enforced. A current scoped source measurement for every active billable resource plus trustworthy measured usage for finished work is required for fallback. A verified terminal sample may be retained for finished work. Reject invalid, unverified, nonfinite, missing, and placeholder usage, while preserving explicitly measured zero. No cached active usage authorizes continuation.

   **Check** Add wiring tests around `tests/e2e/unit/test_wiring.py:1251,1823` with a running AIFactory task in S3 and two TFactory specs in S5. Exercise active source loss, terminal source retention, invalid and wrong-scope samples, and asymmetric source and relay snapshots that can only be reconciled per resource. Verify recovery and that a failed work-item read preserves the scoped resource and usage observations. Run `pytest -q tests/e2e/unit/test_wiring.py`.

3. **Enforce cap, deadline, and stop safety.** In `scripts/e2e/journey.py:65,101,213` and `scripts/e2e/cost.py:61,76`, use the paired monitor's source observations before deciding whether budget or stop enforcement is possible. Keep independently confirmed dispatch and terminal status separate from the CFactory availability flag. Continue while an outage leaves the remaining allocation enforceable. If identity, usage needed to enforce the cap, or the cap itself cannot be verified, prevent further dispatch, attempt the existing guarded stops for all known active resources, and retain the reservation while unresolved. At a cap or deadline, stop all active resources with the existing callbacks. Confirm a detached TFactory stop only through scoped terminal readback. Preserve the latest known measured subtotal on errors and report incomplete usage explicitly rather than releasing a lane on a partial subtotal. The ordinary branch and P5's independently confirmed pre-dispatch stop retain their behavior.

   **Check** In `tests/e2e/unit/test_harness.py:267,872` and `test_safety_review.py:448,503`, add deterministic S3 and S5 sequences. Cover an outage below the cap, crossing the cap, deadline, missing or stale source usage, unknown dispatch identity, successful or failed required stops, and post-stop retained allocation while usage is unresolved. Assert no next dispatch and one attempt per stop mutation where a stop is required. Verify that local-process absence alone leaves the detached stop unconfirmed. Run `pytest -q tests/e2e/unit/test_harness.py tests/e2e/unit/test_safety_review.py`.

4. **Verify X and write the evidence.** In `scripts/e2e/run.py:311,510,1014,1107`, keep paired P1 X on its existing deadline, with active cap polling between attempts. Retry typed temporary failures in the work item, scoped ordered timeline, anomaly read, or token totals within that deadline. Reject evidence received after it. Keep the exact pre-merge and post-merge terminal receipts, repository and reviewed-source bindings, work-item key, token and cost reconciliation, and timeline requirements. Preserve distinct diagnostics for unavailable reads and missing or mismatched evidence. Required evidence absent at deadline yields an X failure even when all source usage is known. In `scripts/e2e/evidence.py:149,191` and `scripts/e2e/report.py:353`, allowlist concise availability, measured subtotal, and incomplete-usage diagnostics. Avoid serializing service payloads. Retain the previous report contract for ordinary modes and keep all-in claims disabled for incomplete paired evidence.

   **Check** Extend the P1 X wiring tests at `tests/e2e/unit/test_wiring.py:1251` and report tests near `:1823`. Cover recovery with both receipts and matching totals, persistent outage through the deadline, late evidence, missing or wrong-scope receipts, wrong correlation, and mismatched totals. Only the complete in-deadline case passes. Verify the interrupted-run subtotal is present and its usage stays incomplete. Run `pytest -q tests/e2e/unit/test_wiring.py`.

5. **Verify and review.** The manager runs the Tests section in the integration checkout, captures evidence from those commands, checks the exact #3968 changed paths and approval digests, and requests a fresh read-only agy review against this plan and the implementation diff. Resolve any material findings and report the results to #3968.

## Tests

- Run `unshare --user --map-root-user --net bash -c 'ip link set lo up && exec pytest -q tests/e2e/unit'`. All tests pass, including normal journeys and the P5 expected stop.
- Run `ruff check --config standards/ruff.toml scripts/e2e tests/e2e/unit`, `ruff format --check scripts/e2e tests/e2e/unit`, and `git diff --check`. All pass.
- Run `unshare --user --map-root-user --net python3 -m scripts.e2e.run --slice acceptance-pilot --dry-run --cap-usd 60 --campaign 3968-offline --evidence-root /tmp/factory-3968-dry`. Expect two P1 and two P5 CLI arms at a $60 allocation. The unit network trap confirms zero requests.
- Run `python3 -I scripts/check_artifact_approvals.py --slug 2026-11-30-3968-pilot-cfactory-read-outages`. Expect zero findings. Match the implementation delta against the plan's file list and verify it adds no dependency.

## Rollback

Revert the #3968 implementation commits on the integrated pilot baseline. The previous bounded CFactory GET behavior resumes. Preserve evidence from any failed exercise. The offline change requires no service rollback.

## Deviations

None yet.
