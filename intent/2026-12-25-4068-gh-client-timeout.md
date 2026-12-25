---
status: approved
approved_digest: 6fca8847ba34f33f
issue: 4068
author: olafkfreund
---

# Intent: a timed-out gh call ends

## Problem

`shared/factory-github/gh_client.py` limits how long a `gh` call may take. When
the limit is reached it kills only the `gh` process and then waits for it with no
limit. That wait also waits for the output pipes. A process that `gh` started
and that still holds a pipe keeps the caller waiting for as long as it lives.

Checked on `main` (12f48141) with a fake `gh` that starts `sleep 8`: a 0.5 s
timeout returned after 8.0 s. This happens both while `gh` still runs and after
`gh` has exited. The started process is left running.

## Proposed outcome

- **O1.** A timed-out call returns even when a child of `gh` holds the pipes: each attempt ends within its timeout plus at most 5 s. The retry backoff is unchanged.
- **O2.** A timeout or a cancelled call ends `gh` and every process left in its process group.
- **O3.** AIFactory, PFactory, TFactory and CFactory carry the fixed file byte for byte and `HUB_SHA` points at the merged hub commit.

## Affected users and systems

Every caller of `GHClient` in the four services.

## Constraints

- The file is copied byte for byte into four services: standard library only.
- Public names and errors of `GHClient` do not change.
- No new setting or dependency.

## Open questions

None. Decided by the manager on the owner's pre-approval of 2026-12-23:

- `gh` gets its own session, and the whole group is killed. A walk over `/proc`
  is not used: it cannot find a child whose parent `gh` has already exited.
- A child that left the group (`setsid`) is not hunted down. Only the wait for
  it is bounded.
