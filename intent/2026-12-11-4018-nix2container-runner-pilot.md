---
status: draft
issue: 4018
author: olafkfreund
---

# Intent: find out whether a Nix-native image builder makes the Nix runner image faster to ship and pull

## Problem

`tfactory-runner-nix` (TFactory `docker/tfactory-runner-nix/Dockerfile`)
is the RFC-0005 execution substrate. It is built `FROM nixos/nix:2.35.2`,
and a warm-up Python closure is baked into `/nix/store` at build time.
The AIFactory `-nix` build image (`.github/workflows/build-nix.yml`)
does the same with a store its workflow calls "multi-GB". Both are built
by Dockerfile + BuildKit. The baked store therefore ends up in a few
large layers: a one-package change re-pushes the whole layer, and every
node that pulls the image fetches the whole layer again.

Nix-native builders (`nix2container`, `dockerTools.streamLayeredImage`)
put store paths in their own layers. Unchanged paths are then shared
between versions and never re-pushed. Factory has not measured whether
this helps its images:

- RFC-0005's prototype (`prototypes/env-provisioning/README.md`) built
  daemonless images with `streamLayeredImage`, but its benchmark item
  ("cold/warm build, closure size, cachix push/pull") is still open.
- A 2026-12-11 review asked whether to adopt
  [nix-oci](https://github.com/Dauliac/nix-oci) and recommended against
  it (#4018). It has one author, no releases, an unanswered size
  regression (nix-oci#12) and features that duplicate the existing
  signing/SBOM/Trivy chain. The engine it wraps, `nix2container`
  (v1.1.0), is the mature part.

Without numbers, there is no basis for choosing between the builders, or
for leaving things as they are.

## Proposed outcome

- **O1.** A measured comparison of three builds of the same
  `tfactory-runner-nix` content is recorded in the PR and in the plan's
  Evidence: the current Dockerfile, `nix2container`, and
  `dockerTools.streamLayeredImage`. It covers cold and warm build+push
  time, bytes pushed after a one-package change, compressed image size,
  cold pull time on the k3d cluster, and whether two clean rebuilds give
  the same digest.
- **O2.** A written decision, adopt or keep the Dockerfile, is made by a
  rule fixed in the spec before measuring. It is recorded on #4018.
- **O3.** If the decision is "adopt", the published
  `ghcr.io/olafkfreund/tfactory-runner-nix` passes the existing smoke
  test in `nix-runner-image.yml`. It is cosign keyless-signed by the same
  workflow identity, and Kyverno admits it in a real runner Job.
- **O4.** If the decision is "keep", nothing in the published image or
  its workflow changes. #4018 then closes with the numbers.

## Affected users and systems

- TFactory: `docker/tfactory-runner-nix/`, `.github/workflows/nix-runner-image.yml`,
  and possibly `flake.nix`.
- The PFactory and TFactory lanes that run the Nix runner (RFC-0005 Tier A).
- GHCR package `tfactory-runner-nix`, Kyverno `verify-factory-image-signatures`.
- k3d-factory cluster on p620 (cold-pull measurement).
- The AIFactory `-nix` image only as a later follow-up, not in this task.

## Constraints

- Image name, tag scheme, signing identity and admission must not change:
  consumers and Kyverno see the same contract.
- The Trivy HIGH/CRITICAL gate and SBOM/provenance attestations keep their
  current strength.
- The new builder must not use nix-oci, and must not add an input without
  tagged releases.
- Measuring on the cluster must not disrupt it. Before measuring, announce
  on the agent bus. p620 is not p510, so no owner OK is needed for builds there.
- The control-plane images (AIFactory, TFactory, PFactory, CFactory app
  images) are out of scope.

## Open questions

- Is "a clear win" one fixed number? For example, adopt only if bytes
  pushed after a one-package change and cold pull time both drop by at
  least 30% and warm CI time does not grow. Or should the spec propose
  the threshold?
- Should the measurement run in GitHub Actions only (where the image is
  built today), or also with a local Nix binary cache on p620?
