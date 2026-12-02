---
status: approved
approved_digest: 161d0782a93ddade
spec_digest: 5c4d10ffd9e24fbe
issue: 3855
spec: spec/2026-12-02-3855-enable-service-links.md
tiers:
  1: "light — one key in one dict, existing self-test"
  2: "light — one assertion in the existing self-test"
  3: "light — byte copy and pin bump; the drift gate is the check"
  4: "light — byte copy and pin bump; the drift gate is the check"
  5: "light — owner-run read-only cluster check"
reviewers:
  - codex # Plan reviewer: pod-spec and pin-ordering traps.
  - codex # Diff reviewer: a provider other than the implementer (Claude).
files:
  - intent/2026-12-02-3855-enable-service-links.md
  - spec/2026-12-02-3855-enable-service-links.md
  - plan/2026-12-02-3855-enable-service-links.md
  - scripts/job_dispatch.py
dependencies: []
---

# Plan: build Job pods from the hub job_dispatch.py get no service-link env

Approved decisions: `build_job_manifest` always sets
`enableServiceLinks: False` on the pod spec, with no `JobSpec` knob.
`_selftest()` requires it. `assert_job_policy` stays as it is. After the hub
merges, AIFactory and TFactory re-vendor the file byte-for-byte and bump
`HUB_PIN_SHA` in the same PR. PFactory is not a consumer. Steps 1–2 are small
enough for the manager (below the handoff threshold). Steps 3–4 are in the
product repos and are outside this plan's `files:`.

## Steps

1. `scripts/job_dispatch.py` `build_job_manifest`, `pod_spec` literal
   (~line 630): add `"enableServiceLinks": False,` after
   `"automountServiceAccountToken": ...`, with a one-line comment: Kubernetes
   otherwise injects `<SVC>_PORT=tcp://…` for every Service in the namespace,
   which a program under test can misread (TFactory#1625).
   → verify `python3 scripts/job_dispatch.py` exits 0.
   Traps: none. The field is valid on `PodSpec` at every supported Kubernetes
   version.
2. `scripts/job_dispatch.py` `_selftest()` (~line 893, after
   `ps = m["spec"]["template"]["spec"]`): add
   `_require(ps.get("enableServiceLinks") is False, "no service-link env (TFactory#1625)")`
   (`.get`, so an absent key fails with this message instead of `KeyError`).
   → verify the self-test passes; then temporarily delete the step-1 key,
   confirm the self-test fails with that message (red run, quoted in the PR),
   and restore it.
   Traps: the self-test runs at hub CI in `contracts.yml`. Keep it
   stdlib-only.
3. **AIFactory, after the hub PR merges** (branch from `dev`): copy the hub
   file at the merge commit to `apps/backend/core/job_dispatch.py`, and set
   `HUB_PIN_SHA` in `.github/workflows/verification-core-drift.yml` to that
   merge commit. Find the other copies to refresh from the checker's
   `SERVICE_LAYOUTS["aifactory"]` in hub `scripts/check_verification_core_drift.py`
   (language descriptors included). The workflow's file list is only a
   reader's aid. Re-vendor every entry whose canonical changed between the old
   pin and the new one.
   → verify that `verification-core-drift` and backend unit CI are green.
   Traps: the pin must be a commit on hub `main`
   (`assert-hub-pin-on-main.sh`). Never edit a vendored copy by hand.
4. **TFactory, the same** for `apps/backend/tools/runners/job_dispatch.py` and
   its `verification-core-drift.yml` pin, enumerating `SERVICE_LAYOUTS["tfactory"]`.
   → the same check.
   Traps: TFactory already sets the field on its own builders
   (TFactory#1626). Leave those as they are.

5. **Owner-run, after the next AIFactory deploy** (live-cluster work is the
   owner's, per AGENTS.md): on a newly created build pod,
   `kubectl -n factory get pod <build-pod> -o jsonpath='{.spec.enableServiceLinks}'`
   prints `false`. To confirm one variable is gone, check that variable alone
   (`kubectl exec … -- printenv REDIS_PORT` exits 1); never dump the whole
   environment. Note: the field stops kubelet injection only. An explicit
   `extra_env` entry still passes through.
   → recorded as a comment on #3855 before it closes.

## Tests

- `python3 scripts/job_dispatch.py`: exit 0, and the red run from step 2.
- `git diff --check origin/main...HEAD`
- `python3 -I scripts/check_artifact_approvals.py --slug 2026-12-02-3855-enable-service-links`
- Hub CI green (contracts, artifact gate, scope check); product drift CI
  green.

## Rollback

Revert the hub PR, then re-vendor and re-pin in each product the same way.
The previous behaviour (service links on) returns.

## Draft review

Codex (gpt-6.2-astra) rated the first draft NOT READY with three confirmed findings: the post-deploy check was missing, the red run would raise `KeyError`, and the re-vendor list was incomplete. All three are fixed above.

## Deviations

- Step 2: the assertion sits in `_selftest_service_account(spec, ps)`, next
  to the `automountServiceAccountToken` check on the same pod spec, instead of
  directly in `_selftest()`. One more statement in `_selftest()` tripped the
  ruff ratchet (PLR0915). Same check, same message, same red run.
