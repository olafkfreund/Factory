---
status: approved
approved_digest: 37acc52b6af41530
issue: 4091
author: olafkfreund
---

# Intent: an app the Factory builds runs the same on any computer

## Problem

The Factory builds and tests an app in an environment that it generates from the plan.
That environment never reaches the app's repository:

- AIFactory writes `flake.nix` into its working copy for its own checks. It writes no
  lock file and commits neither.
- TFactory generates its own copy again, with a lock file, and drops it after the test.
- The app has no lock file for its language packages. Stockroom, the second proof app,
  had none, so the same commit can get other package versions next month.
- The generated environment supports only Linux on x64.

So nobody can repeat a Factory test result on their own computer, and the Factory cannot
say which environment a result belongs to.

## Proposed outcome

- **O1.** A repository that the Factory built contains `flake.nix`, `flake.lock` and the lock file of its language, all in the pull request of the build.
- **O2.** The environment can be evaluated for Linux and macOS, on x64 and ARM64.
- **O3.** TFactory tests a fresh checkout with exactly those committed files. A missing, changed or outdated lock stops the test with a message that names the file.
- **O4.** The test report names the commit, the hash of each lock file and the digest of the test image.
- **O5.** Someone without Nix can run the app and its tests from a container image that is pinned by digest.
- **O6.** One app that the Factory built passes the same tests, from a clean checkout, on Linux x64, Linux ARM64 and macOS.

## Affected users and systems

- Everyone who takes over an app that the Factory built.
- PFactory (the plan's environment block), AIFactory (build and commit), TFactory (test
  and report), and the environment generator that this repository shares with them.

## Constraints

- Plain Nix flakes and lock files, not devenv: decided by the owner on 2026-12-30 (#4091).
- Same versions on every computer is the promise. Identical files on macOS and Linux is not.
- A flake that belongs to the repository is used and never overwritten.
- An existing repository without these files keeps working; a change to it does not get
  an unexpected new environment.
- Nothing starts before the third proof run, Pulseboard, is finished.

## Out of scope

- The Factory's own repositories (part B of #4091). They get their own plan.
- Services such as Postgres for local tests.

## Open questions

None for the design. O6 needs access to a Mac and to an ARM64 Linux computer.
