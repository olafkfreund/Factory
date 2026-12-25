---
status: approved
approved_digest: 8904009d87bbab8c
issue: 3865
author: olafkfreund
---

# Intent: `factory` must not say ok when a portal started nothing

## Problem

Factory#3865 asked for one `factory` CLI and MCP server. Release 1 shipped.
Compared with the code on main on 2026-12-25:

| Item in the issue | State |
|---|---|
| `submit`, `test`, `status`, `mcp-config` | done |
| `factory mcp` with the same verbs; Codex entries generated, existing ones kept | done |
| First release keeps each portal's scoped key behind one client | done |
| `source_artifacts` and an approval record in the contract; approved steps kept | done |
| Single fleet login | waits for #3857 |

One gap remains that this repository can close. `factory approve`, `retry` and
`card` report `ok` and exit 0 for replies in which the portal started nothing:

- AIFactory `approve-plan` answers 200 with `autoRestarted: false` when the
  restart is refused or fails.
- TFactory `recover` answers 200 with `autoRestarted: false` when the planner
  is not started. Only `retry af:` checks this.
- CFactory `card run` returns a stage with `ok: false` as a normal tool result,
  and leaves the card blocked. So do `card create` and `card move` to `ready`
  when the dispatch fails.

Also, `retry af:` reports a queued task, which keeps its place, as not restarted.
The README does not describe these verbs at all.

## Proposed outcome

- **O1.** `factory approve af:` is not `ok` when no build was started, queued or delegated.
- **O2.** `factory retry` is not `ok` when an `af:` or `tf:` task was not restarted, and is `ok` when it is queued.
- **O3.** `factory card run`, and `create` or `move` to `ready`, are not `ok` when the dispatch was refused or failed.
  A `ready` card with no tier is not sent: CFactory keeps it for triage, and it stays `ok`.
- **O4.** The README lists these verbs and what their exit codes mean.

## Affected users and systems

Agents and people using `factory` or `factory mcp`. No portal changes.

## Constraints

- No live portal call and no credential in tests.
- No new exit code, verb or setting.
- A content-scan hold stays approvable only on the task page.

## Open questions

None. Decided by the manager on the owner's pre-approval of 2026-12-23: see the
spec's decisions.
