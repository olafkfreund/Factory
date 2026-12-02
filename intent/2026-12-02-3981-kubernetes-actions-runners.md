---
status: approved
approved_digest: 8601becac4bb7893
issue: 3981
author: olafkfreund
---

# Intent — Pilot on-demand GitHub Actions runners on Kubernetes

## Problem

Factory can launch disposable Kubernetes jobs for its own build and verification steps. It has yet to prove that a repository's CI job can request a fresh worker, run on it, and release both the worker and its CI registration.

## Proposed outcome

In one owner-controlled private GitHub repository, a queued workflow job receives a fresh runner pod. At most one job uses that pod and at most one runner pod is active at a time. Prove that both a successful job and a cancelled job release the runner registration and pod, and that the scale set returns to zero runner pods. Document how an operator identifies and removes a stranded runner or pod.

## Affected users and systems

Factory operators, the pilot GitHub repository, and the Kubernetes namespace hosting the pilot runners. The pilot will establish a lifecycle to evaluate for GitLab and Azure DevOps later.

## Constraints

- Scope registration and job selection to the private pilot repository.
- Use an isolated workspace for each job. Keep registration credentials in the controller and keep personal subscription and Factory service credentials out of job pods.
- Keep the worker away from the host container runtime socket. Preserve existing Factory build and verification paths while proving the CI lifecycle.
- Review cluster configuration through the owner's GitOps workflow before applying it. The owner runs the deployment.

## Open questions

Which existing private repository and cluster namespace suit the pilot? Resolve those during specification before any installation or workflow dispatch.
