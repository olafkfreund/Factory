---
status: approved
approved_digest: a54254032740e9e7
intent_digest: 6fca8847ba34f33f
issue: 4068
intent: intent/2026-12-25-4068-gh-client-timeout.md
---

# Spec: a timed-out gh call ends

## Design

In `shared/factory-github/gh_client.py`, standard library only:

- `GHClient.run` starts `gh` with `start_new_session=True`, so `gh` leads a
  process group that holds its children.
- A helper `_kill_group(proc)` sends SIGKILL to that group (`os.killpg`). Off
  POSIX, or if the pid is not an int above 1, it calls `proc.kill()`. A group
  that is gone or may not be signalled is not an error. It does not look at `proc.returncode`: the group can outlive `gh`.
- On timeout, call the helper, then wait at most `_REAP_SECONDS = 5.0` for
  `proc.wait()`. If that limit is reached, a warning says that the wait was
  given up and after how long, and the retry or `GHTimeoutError` follows as today.
- On `asyncio.CancelledError`, call the helper and raise again. Without this,
  Ctrl-C would no longer end a running `gh`, because `gh` has left the terminal's
  process group.

`shared/factory-github/README.md` describes the behaviour. The hub has no
changelog.

Decided by the manager on the owner's pre-approval of 2026-12-23.

## Alternatives rejected

- Bound the wait only: the call returns, but the children stay running (O2).
- Walk `/proc` by parent id, as AIFactory's `core.proc_tree.kill_tree` does: it
  keeps `gh` in the caller's group and finds `setsid` children, but it misses
  every child once `gh` has exited, is Linux only and is about 25 more lines.
- Close the private `proc._transport` after an abandoned wait: private API.
- A setting for the 5 s: nobody needs to change it.

## Risks

- A signal sent to the caller's process group no longer reaches `gh`. Ctrl-C
  under `asyncio.run` is covered by the cancel branch. A caller that is killed
  with SIGKILL or an unhandled SIGTERM leaves its running `gh` behind with no
  timeout. Checked in AIFactory's `dev`: `pr_review_service` stops its runner
  with `terminate()` on the runner only, which did not reach `gh` before either.
  The group kill in `agent_service` targets builds, which do not use `GHClient`.
- A child that left the group keeps running, and its pipes stay open in the
  caller until it ends. If the event loop closes first, Python prints an
  "Event loop is closed" warning when it cleans up (seen in the tests).
- A mocked pid converts to 1, and `os.killpg(1, SIGKILL)` signals every process
  of the user. `_kill_group` therefore signals a group only for an int above 1.
- A timed-out call is retried up to `max_retries` times, for writes too
  (comment, review, merge), so a write can happen twice. That is older than this
  change. But with a child that never ends the old code hung and did not retry;
  now it returns and retries. Not widened here; a follow-up.
- Off POSIX only `gh` itself is killed.

## Verification

- O1: `tests/test_gh_client_timeout.py`, the detached-child case and both
  `test_timeout_kills_the_children_of_gh` cases (elapsed time).
- O2: the same file, the two children cases (the child is gone) and the cancel
  case. The `_kill_group` cases cover the two ignored errors and the mock pid.
- O3: after the merge, the `factory-github drift` check on each service's pull
  request.
