---
status: approved
approved_digest: ae0322d0bd5b68d3
issue: 3880
author: olafkfreund
---

# Intent: the GHCR base images rebuild again, and stay the only place that talks to Chainguard

## Problem

Phases 1 and 2 of #3880 moved TFactory and PFactory onto base images hosted
in GHCR (`ghcr.io/olafkfreund/tfactory-base`, `pfactory-base`). A background
workflow, `Runtime base image`, rebuilds each base from
`docker/base.Dockerfile` and opens a PR that pins the new digest.

That workflow has failed in both repos since 2026-11-30 (TFactory run
46496577860, PFactory run 46493445712). Dependabot moved the Chainguard
image in `docker/base.Dockerfile` to a digest that ships Python 3.15, while
the same file still asks for `python-3.14` at a minimum version. `apk`
cannot install both (measured 2026-12-05):

```
ERROR: unable to select packages:
  python-3.14-3.14.10_git20261202-r0:
    conflicts: python-3.15-3.15.2_git20261120-r0[python-3=0]
```

So no base has been published since 2026-11-24, and security fixes no
longer reach the images through the base.

Removing the `python-3.14` lines is not enough. The base then builds, but
the application image does not: `real_ladybug` has no wheel for Python
3.15 and its source build needs `cmake`, which the image lacks (measured
on both repos, 2026-12-05). Neither repo can run on the 3.15 image yet.

The bump got in because no pull-request check builds
`docker/base.Dockerfile`, and Dependabot bumps of that file merge
automatically once the required checks pass. Two more are open and armed
(TFactory#1695, PFactory#1151).

Two things followed from that:

- TFactory patched an OpenSSL finding with `RUN apk add` in the main
  `Dockerfile` (line 87, TFactory#1738, 2026-12-02). Release builds pull
  from `apk.cgr.dev` again, which #3880 set out to end.
- Nothing stopped that line. The check for package-index commands in the
  main `Dockerfile` exists only inside the base workflow's rewrite step,
  and that step runs after the base build, which is failing.

## Proposed outcome

- `docker build -f docker/base.Dockerfile --target runtime .` succeeds in
  TFactory and PFactory, the application image builds on the result, and
  the `Runtime base image` workflow is green and opens a pin PR.
- The runtime stays on Python 3.14 until the move to 3.15 is done as its
  own task (#4000).
- A Dependabot bump of `docker/base.Dockerfile` no longer merges without
  a person looking at it.
- Both bases carry the OpenSSL 4.0 fix (`openssl-4.0-libcrypto` and
  `openssl-4.0-libssl` at 4.0.4-r0 or later), as AIFactory's base does.
- TFactory's main `Dockerfile` has no `apk` command once the rebuilt base
  is pinned.
- A test in each repo's normal CI fails when the main `Dockerfile` gains
  `apk add`, `apk upgrade`, `apk del` or `FROM cgr.dev`.

## Affected users and systems

- TFactory and PFactory (branch `dev`): `docker/base.Dockerfile`,
  `Dockerfile`, the base workflow, one test file each.
- Factory: these three documents only.
- Dependabot: bumps of `docker/base.Dockerfile` wait for a person in both
  repos. Bumps of the main `Dockerfile` still merge automatically.

## Constraints

- No change to AIFactory, factory-gitops or the cluster.
- The Dependabot PRs (TFactory#1695, PFactory#1151) are not merged here.
- No move to Python 3.15 here (#4000).
- No new secret: the base push uses the existing `GHCR_PAT`.
- Agents do not merge. The pin PR appears only after the fix is merged to
  `dev`, so what depends on it is left as a named owner step.
- The vulnerability gate (Trivy, HIGH and CRITICAL) stays as strict as it is.

## Open questions

None for this task. When to move to Python 3.15 is #4000; until then the
base depends on a Chainguard digest from 2026-11-23 that upstream will
remove at some point.
