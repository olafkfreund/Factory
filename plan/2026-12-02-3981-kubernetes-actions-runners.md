---
status: draft
issue: 3981
spec: spec/2026-12-02-3981-kubernetes-actions-runners.md
coders:
  2: codex # Implement the inert GitOps package and isolation checks.
  3: codex # Implement the dedicated dispatch workflow and lifecycle runbook.
tiers:
  1: "heavy — manager verifies chart provenance and cross-repo deployment boundaries"
  2: "heavy — cluster RBAC, pod isolation, egress and registration credentials"
  3: "standard — one manual workflow and an observable cleanup procedure"
  4: "heavy — manager reviews and prepares the owner-operated p510 rollout"
reviewers:
  - claude # Independently assess the pinned charts, isolation and activation order.
  - claude # Independently check the configuration, workflow and runbook.
files:
  - plan/2026-12-02-3981-kubernetes-actions-runners.md
  - factory-gitops:apps/arc-pilot/controller-values.yaml
  - factory-gitops:apps/arc-pilot/scale-set-values.yaml
  - factory-gitops:apps/arc-pilot/staged-applications.yaml
  - factory-gitops:apps/arc-pilot/namespace-policy/kustomization.yaml
  - factory-gitops:apps/arc-pilot/namespace-policy/manifests.yaml
  - factory-gitops:apps/arc-pilot/README.md
  - factory-runners:.github/workflows/arc-pilot.yml
dependencies:
  - factory-gitops:apps/arc-pilot/staged-applications.yaml # Two pinned stable ARC charts.
  - factory-gitops:apps/arc-pilot/controller-values.yaml # Controller image digest.
  - factory-gitops:apps/arc-pilot/scale-set-values.yaml # Runner image digest.
---

# Plan — Pilot on-demand GitHub Actions runners on Kubernetes

Use the existing private `olafkfreund/factory-runners` repository and p510 Factory k3d cluster. A dispatch-only workflow targets the repo-scoped `factory-arc-pilot` scale set. A job gets a fresh pod, with zero idle workers and at most one active worker. Prove success and cancellation independently, including removal of both the GitHub runner registration and Kubernetes worker. Existing Factory jobs and runner-image CI keep their current routing. The owner controls all cluster activation, GitHub App provisioning, and workflow dispatch.

## Steps

1. **Confirm pinned inputs and the activation boundary.** In linked worktrees for Factory, `factory-gitops`, and `factory-runners`, read each repo's policy, fetch the appropriate default branch, and record base SHAs. Confirm the pilot repo is private, Actions is enabled, and the current smoke name is unused. Reuse stable ARC 0.15.1 GHCR charts. The manager pulled the controller chart OCI manifest at `sha256:c2497a6dedaaa723322abfe9ea2f5a81b9b8fbb90b38e45d7835b6c7629a3aae` and the scale-set chart at `sha256:2ae7e43db61047aa3c4182e73c8f58ace35e796fa07d41b64fb3c39e81e1f365`. Recheck those digests before rendering. Pin the controller image `ghcr.io/actions/gha-runner-scale-set-controller:0.15.1@sha256:4b51a20db717b194e2f3fa96cfe2ddcb21602811f79053c75fd1a383517b9f90` and runner `ghcr.io/actions/actions-runner:2.338.1@sha256:e275409999c37162649aa050ca573f03eab2eabcb3a1e7fcc47548de6b4f9690`. The root Argo application reads `apps/**/application.yaml` from `main`; keep the pilot out of that match. Use forecast Kubernetes 1.31.5 from GitOps docs for offline rendering, and require the owner to verify the actual compatibility before launching. No cluster queries, credential access, or p510 builds or deployment are part of offline implementation. [ARC release 0.15.1](https://github.com/actions/actions-runner-controller/releases/tag/gha-runner-scale-set-0.15.1)
2. **Prepare the inert GitOps package in `factory-gitops/apps/arc-pilot/`.** Keep Argo Application objects in `staged-applications.yaml`, with manual sync and no root watch match. Use one app for namespaces and policy, one controller app, and one scale-set app. Use the pinned OCI chart versions with Helm sources and Git-hosted values; render the same values offline. Use a fixed controller release and service account `factory-arc-controller-gha-rs-controller` in `factory-arc-system`, with `flags.watchSingleNamespace: factory-ci-runners`. Point `controllerServiceAccount` in scale-set values to that exact namespace and account so offline render never relies on lookup. Include chart CRDs in controller render and use Argo server-side apply for them. For the scale set, set the exact repo URL and `githubConfigSecret: factory-arc-pilot-app` as a reference only. The owner installs a dedicated GitHub App limited to `factory-runners` and supplies the namespace Secret via the approved secret workflow. Pin runner image and use one named `runner` container with the native runner command, an `emptyDir` workspace, resource limits, non-root, seccomp, dropped capabilities, and no privilege escalation. Leave chart container modes unset so there is no DinD or Kubernetes job sidecar. Render the no-permission runner service account and `automountServiceAccountToken: false`, with no credential volume, no Factory PVC, and no host socket. Restrict runner networking to necessary DNS and external GitHub connectivity while denying cluster, node and metadata endpoints. Use an effective existing egress mechanism or an explicitly reviewed NetworkPolicy compatible with the cluster CNI. The runner network policy must target worker pods rather than blocking the controller and listener. Name the intended policy selectors from the chart and verify the runtime labels at the owner gate. Stop if isolation cannot be demonstrated under existing admission and network controls. Check the output with `helm template --include-crds --kube-version 1.31.5` for each release and `kustomize build apps/arc-pilot/namespace-policy`. Assert security and scale properties in parsed YAML, including rendered image references, no credential sources and the exact cross-namespace role binding. Verify the existing root input set is unchanged.
3. **Write the manual workflow and runbook.** In `factory-runners/.github/workflows/arc-pilot.yml` use only `workflow_dispatch` with bounded choices for success and hold, read the input through an environment variable and use an explicit shell case, and target the exact scale-set name. Use `permissions: {}`, no secrets or third-party actions and no repository checkout. Emit a fixed marker so the owner can identify a running job before cancelling it. Give hold mode a two-minute upper bound and the job a five-minute deadline. Run `actionlint` on the dedicated workflow and the repo's existing test suite on the branch; check that no other workflow or publishing path has changed. In the GitOps README, document App installation at selected-repository scope, safe secret references, the offline commands above, and owner sync order: namespaces and isolation policy, controller and CRDs, then scale set. Include namespace conflict and admission checks. Correlate GitHub run/job/runner IDs with ARC `EphemeralRunner.status.runnerId`, runner name and the owned pod UID. Collect GitHub job logs and sanitized states before deleting anything. For orphan cleanup, confirm the registration and pod belong to the exact pilot and that no job is active. Drain the pilot first, allow ARC to finish cleanup, then owner-remove only the identified orphan if needed. Confirm scope and the absence of each target after deletion. Treat authorization or visibility failures as failures to verify, never as cleanup evidence.
4. **Review, publish offline, and verify after owner activation.** Managers commit separately in all affected repositories. In each PR, link the hub issue and approved artifacts. Publish only inert GitOps inputs and the dispatch-only workflow for review. The owner explicitly authorizes p510 before any activation, applies the reviewed Argo applications and credential reference, and dispatches the reviewed default-branch workflow. Before the first dispatch, verify zero workers and a healthy listener. Run success, then hold and cancel after `pilot-started`. Both jobs must use distinct pod UIDs and matching registered GitHub runner identities; record the observed maximum worker count. For each completed or cancelled job, observe for up to ten minutes with checks roughly every 15 seconds. Pass only when the recorded runner and pod are absent and the scale set has returned to zero. An unobserved registration, unauthorized lookup, or surviving resource leaves that case unverified. On failure, preserve sanitized operator evidence and follow the runbook. Don't widen cluster policy or change another workflow to make a failing smoke pass.

## Tests

- Run `helm lint`, the two pinned `helm template` renders, and the namespace-policy `kustomize build`. Check identical release names and service-account references across output and Argo inputs. Check that the root Argo application still discovers only its previous application files.
- Run `actionlint .github/workflows/arc-pilot.yml` and the `factory-runners` Python test suite. Confirm the new workflow is only dispatchable and uses no write permissions, checkout, secrets or shared workspace. Check `git diff --check` in every worktree.
- Run `python3 -I scripts/check_artifact_approvals.py --slug 2026-12-02-3981-kubernetes-actions-runners` in Factory. Confirm the cross-repo file scope and record exact chart and image digests from step 1.
- Owner post-activation only, capture timestamped GitHub and Kubernetes lifecycle evidence for the success and cancellation cases. Check existing Factory health and unchanged CI routing after the smoke and any rollback.

## Rollback

Stop dispatch and drain the pilot scale set. Let ARC reconcile registrations and pods before removing the scale-set app. Verify only pilot resources and the dedicated App installation or Secret are affected. Remove the controller and policy apps last, and remove ARC CRDs only after verifying no other consumer owns or uses them. Preserve sanitized logs, job IDs, runner IDs and pod UIDs, then confirm ordinary Factory services and CI are healthy.

## Deviations

None yet.
