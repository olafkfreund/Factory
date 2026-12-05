---
status: approved
approved_digest: 470cfc571f8e4558
intent_digest: ae0322d0bd5b68d3
issue: 3880
intent: intent/2026-12-05-3880-base-rebuild-guard.md
---

# Spec: the GHCR base images rebuild again, and stay the only place that talks to Chainguard

All paths are in TFactory or PFactory, branch `dev`, as of 2026-12-05
(TFactory `origin/dev` after #1738, PFactory after #1129). Line numbers
refer to those commits.

## What was measured

| Build | Result |
| ----- | ------ |
| `docker/base.Dockerfile` as on `dev` (Chainguard digest `b73b9e61…`, Python 3.15) | fails: `python-3.14` conflicts with `python-3.15`, both repos |
| the same with the four `python-3.14` floors removed | builds, Python 3.15.2 |
| main `Dockerfile` on that 3.15 base | fails in both repos: `real_ladybug` has no cp315 wheel, source build stops at `cmake: not found` |
| `docker/base.Dockerfile` on the previous digest `96cb9c15…` plus the OpenSSL 4.0 floors | builds in both repos: Python 3.14.10, `openssl-4.0-libcrypto` 4.0.4-r0 |
| `apk del py3.14-pip` on the 3.15 image | exits 0, removes nothing, `py3.15-pip` stays |

## Design

### D1. Put the base back on the Python 3.14 digest (both repos)

`docker/base.Dockerfile:2` goes back from
`sha256:b73b9e61fa9e0c6ec59c68ee2db1a08a4a61b969dbe03a39c309033749ef7f78` to
`sha256:96cb9c155159daf6b21e70555f244081909ff161c5589112ddf308624c1a1c77`,
the digest both repos used until 2026-11-24 (TFactory#1684 and
PFactory#1129 are reverted by this one line each). The `python-3.14`
floors and the `py3.14-pip` removal stay as they are: on this digest they
are correct, and they make the base build fail if the image changes
Python minor again.

A comment above the `FROM` says why the digest is held and names #4000.

### D2. Add the OpenSSL 4.0 floors (both repos)

Add `"openssl-4.0-libcrypto>=4.0.4-r0"` and `"openssl-4.0-libssl>=4.0.4-r0"`
directly after the `libssl3` floor (TFactory line 81, PFactory line 79),
and one comment entry in the floor list above the `RUN`, as AIFactory
`docker/base.Dockerfile:67-68` has them. The `96cb…` image ships
4.0.3-r2; the floor moves it to 4.0.4-r0.

### D3. Dependabot bumps of the base stop merging by themselves (both repos)

`.github/workflows/dependabot-digest-automerge.yml:50` decides which
Dependabot PRs get auto-merge. Its pattern lists `base.Dockerfile`
(TFactory: `(Dockerfile[^/]*|base\.Dockerfile)`; PFactory:
`(Dockerfile[^/]*|[^/]+\.Dockerfile)`). Remove that alternative, so the
pattern is `(^|/)Dockerfile[^/]*$` in both. A bump of
`docker/base.Dockerfile` then gets no auto-merge and waits for a person;
bumps of the main `Dockerfile` and the runner Dockerfiles behave as
before. PFactory has no other `*.Dockerfile`; TFactory's
`docker/runners/python.Dockerfile` was never matched.

Reason: none of the required checks builds `docker/base.Dockerfile`, so
"lands only when required checks pass" proves nothing for that file. That
is how the 3.15 digest got in.

The two open bumps (TFactory#1695, PFactory#1151) were armed on
2026-11-25 and keep their auto-merge. It is switched off on both with
`gh pr merge --disable-auto`. They stay open.

### D4. TFactory: the pin PR removes the temporary `apk add`

TFactory `Dockerfile:87` is
`RUN apk add --no-cache 'openssl-4.0-libcrypto>=4.0.4-r0' 'openssl-4.0-libssl>=4.0.4-r0'`
(TFactory#1738). It must stay until a base with D2 is pinned, or the Trivy
gate fails. It must be gone when the base workflow rewrites the pin: that
step (`.github/workflows/base-image.yml:98-99`) exits with
`Main Dockerfile still contains a Chainguard package-index operation` when
it sees `RUN apk add`. Left alone, the workflow would push the new base
and then fail without opening a pin PR.

So the rewrite step deletes that one line before its check: one `re.sub`
on the exact line as it is today, versions included, placed between the
`content.replace(...)` that ends on line 97 and the check on line 98. The
pin PR then carries the new digest and the removal together, and its CI
proves the image passes without the line. The substitution matches
nothing on later runs.

PFactory needs no such change: its main `Dockerfile` has no `apk` command.

### D5. Regression guard (both repos)

One test in `tests/test_security_refresh.py`,
`test_the_application_dockerfile_does_not_touch_the_package_index`. It
reads the root `Dockerfile`, drops comment lines, joins lines that end in
a backslash, and asserts there is no `apk add`, `apk upgrade` or
`apk del`, and no `FROM` whose image is on `cgr.dev`, with or without
`--platform=` style flags before the image (ignoring case). The test
first proves its pattern on each of those forms, including an `apk add`
split across lines.

That file is the fit: it already holds text-only Dockerfile policy tests,
it runs in a required job (`backend (ruff + pytest)`:
`pytest tests/ -m "not slow"`, `ci.yml:87` in TFactory, `ci.yml:105` in
PFactory), and it needs no Docker daemon. The test is the same text in
both repos and brings its own comment handling. Comments must be
dropped: PFactory's
`Dockerfile` mentions `cgr.dev/chainguard/python` and `apk` in comments
(lines 17, 67, 69, 236, 279).

### D6. Order of delivery

| PR | Repo | Content | Green when opened |
| -- | ---- | ------- | ----------------- |
| P1 | PFactory | D1, D2, D3, D5 | yes |
| T1 | TFactory | D1, D2, D3, D4 | yes |
| T2 | TFactory | D5 | no: the new test fails on `Dockerfile:87` until the pin PR is merged |

T2 is opened as a draft and says so. After the owner merges T1, the
workflow opens the TFactory pin PR; after that is merged, T2 is updated
from `dev` and turns green. Agents merge nothing.

## Alternatives rejected

- **Remove the `python-3.14` floors and run on 3.15** (the original
  scope). Measured: the application image does not build. Making it build
  means compiling `real_ladybug` from source with a toolchain stage, as
  AIFactory does. That is a change to how both images are built, not a
  fix to the base workflow: #4000.
- **Tell Dependabot to ignore `chainguard/python`.** It would hide every
  later bump. An open, unmerged PR is the reminder that the base is held.
- **Build the base in a pull-request check and keep auto-merge.** Right
  in the end, and listed in #4000. Today it would need a new required
  check with a path filter, which blocks every PR that does not touch the
  file, or a build inside the auto-merge job. More than this fix needs.
- **Delete TFactory `Dockerfile:87` in T1.** The pinned base
  (`runtime-20261124-fa46950`) has OpenSSL 4.0.3; Trivy would fail T1.
- **Delete `Dockerfile:87` by hand in the pin PR.** The workflow fails
  before it opens that PR (D4).
- **Put the guard in `tests/docker/test_p0_supply_chain.py`.** Its
  Dockerfile test carries `@pytest.mark.docker`; the guard needs no Docker.
- **Drop the `libcrypto3`/`libssl3` floors.** Not needed to rebuild the base.

## Risks

- **The held digest disappears upstream.** Chainguard removes old
  digests. The base build then fails; releases keep building from the
  last published base, which is the point of #3880, but no fix reaches it
  until #4000 is done. `96cb…` pulled fine on 2026-12-05.
- **Base bumps now need a person.** Until #4000 every bump of
  `latest-dev` is a 3.15 image and cannot be merged anyway.
- **New Trivy findings on the rebuilt base.** They show on the pin PR,
  not on P1 or T1. The answer is another floor in `docker/base.Dockerfile`.
- **T2 is red until the pin lands.** Stated in its description.
- **D4 pattern misses** because line 87 was edited meanwhile, for
  example to a higher floor: intended. The workflow fails with the
  existing message, no pin PR opens, nothing reaches `dev`, and the base
  gets the new floor first.
- **A Dependabot bump is armed again before P1 or T1 merges.** The
  current workflow arms on every `synchronize`. Both PRs are checked
  again after the merges.
- **Other teams in this wave edit the same files.** `Dockerfile` and
  `ci.yml` are not touched by P1 or T1; `tests/test_security_refresh.py`
  gets one appended test.

## Verification

1. Base builds, both repos:
   `docker build -f docker/base.Dockerfile --target runtime -t <repo>-base:probe .`
   exits 0. On `dev` it exits with `unable to select packages`.
2. In the built base: `python --version` is 3.14.x;
   `apk info -e py3.14-pip` finds nothing; `apk info -v` lists
   `openssl-4.0-libcrypto-4.0.4-r0` or later.
3. Main image on the fixed base, both repos: a scratch copy of the
   `Dockerfile` with the runtime `FROM` pointed at `<repo>-base:probe`
   (in TFactory also without line 87) builds.
4. `grep -nE 'apk (add|upgrade|del)|^FROM cgr\.dev' Dockerfile` is empty in
   PFactory now, and in TFactory after the rewrite step ran (check 6).
5. `pytest tests/test_security_refresh.py -q` passes in P1 and T1. In T2
   exactly the new test fails, and it passes on a copy without line 87.
6. TFactory rewrite step: its Python block, run locally on a copy of the
   repo with a dummy `TAG` and `DIGEST`, leaves a `Dockerfile` with the new
   `FROM` and no `apk add`.
7. Auto-merge pattern: `docker/base.Dockerfile` is rejected and
   `Dockerfile` accepted by the new line-50 expression, run in a shell.
8. After merge (owner): the `Runtime base image` run on `dev` is green in
   both repos and opens a pin PR; the pin PR's CI is green.
