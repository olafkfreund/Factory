---
status: approved
approved_digest: 62541a572471d815
intent_digest: 8601becac4bb7893
issue: 3981
intent: intent/2026-12-02-3981-kubernetes-actions-runners.md
---

# Spec — Pilot on-demand GitHub Actions runners on Kubernetes

## Design

Use the existing private `olafkfreund/factory-runners` repository for a manual smoke workflow. Its default branch is `main`, and GitHub Actions is enabled. Use separate runtime namespaces `factory-arc-system` and `factory-ci-runners` for the controller and pilot scale set on the p620 Factory k3s cluster (documented at v1.35.10). These are proposed names and must be checked for conflicts before deployment. [Pilot repository](https://github.com/olafkfreund/factory-runners) · [Cluster GitOps](https://github.com/olafkfreund/factory-gitops)

Use GitHub Actions Runner Controller (ARC). Configure a repository-scoped scale set named `factory-arc-pilot`, with `minRunners: 0` and `maxRunners: 1`. The controller and listener handle job assignment, one-job just-in-time registration, and normal disposal. A dedicated GitHub App installation is limited to the pilot repository. Deliver its credentials by Kubernetes Secret reference to ARC. Job pods receive no app credentials, Factory secrets, personal subscription credentials, or Kubernetes API token. [ARC scale sets](https://docs.github.com/en/actions/how-tos/manage-runners/use-actions-runner-controller/deploy-runner-scale-sets) · [ARC architecture](https://docs.github.com/en/actions/concepts/runners/actions-runner-controller)

Use a pinned runner image with an ephemeral workspace and no host mounts, shared Factory PVCs, host runtime sockets, privileged containers, or nested container runtime. Run the worker as a non-root identity with resource limits. Isolate runner traffic from cluster services while allowing the GitHub connections required for job execution. Check the rendered pod template and effective cluster policies before enabling the workflow. [GitHub runner security](https://docs.github.com/en/actions/reference/security/secure-use)

Add a dedicated `workflow_dispatch` smoke in `factory-runners/.github/workflows/` targeting only the pilot scale set. The operator dispatches the reviewed default-branch revision. Give its job token no repository write permissions. The workflow performs a short synthetic shell check, with a bounded hold option so the operator can cancel after the worker starts. Keep existing CI and image publication triggers and routing intact.

Prepare the ARC configuration and owner runbook through `factory-gitops`. Its root ArgoCD application automatically picks up tracked `apps/**/application.yaml` files on `main`. Keep bootstrap and scale-set configuration inert before owner authorization. The owner controls the application activation, GitHub App installation, p620 deployment, and workflow dispatch. [ArgoCD root application](https://github.com/olafkfreund/factory-gitops/blob/main/bootstrap/argocd-root-app.yaml)

## Alternatives rejected

- Write a Factory controller to reimplement GitHub's queue and registration lifecycle. ARC provides it for the first provider.
- Use an organization-wide runner group or a long-lived worker. The pilot only needs one repository and a fresh pod per job.
- Use a hosted runner for the smoke. It would verify workflow syntax without exercising the cluster lifecycle.

## Risks

The root ArgoCD app can activate newly tracked applications through a merge. Separate offline review from live activation. Registration, pod startup, or cancellation can fail partway. Maintain a runbook for matching the GitHub workflow run, runner registration, and Kubernetes pod by authoritative identifiers, with a bounded wait and retryable cleanup. Record a failure if either resource remains after the observation window. Preserve job logs outside the short-lived pod. Do not change cluster admission or network policy to force a failing rollout through.

## Verification

- Offline, render pinned ARC charts and validate the application, namespace names, repo URL, `0/1` scale limits, resource limits, pod security, token mounts, and dedicated dispatch-only workflow. Verify existing workflows are unaffected.
- Once the owner enables the pilot, confirm zero worker pods initially. Run the success case and the cancellation case after the second job starts. For each case, observe one runner pod and its GitHub registration, confirm the final workflow conclusion, and verify both resources are removed within the plan's observation window. The two jobs must receive distinct worker pod identities. Confirm the scale set returns to zero.
- Verify the runbook identifies an orphan by exact repository scope, scale set, registration ID, and pod identity before owner cleanup. Remove only pilot-scoped resources on rollback, then verify the existing Factory services and CI are healthy.
