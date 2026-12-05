---
status: approved
approved_digest: 5891b931bc2a1756
issue: 3986
author: olafkfreund
---

# Intent: run clock, fill gate and watchdog for unattended bulk runs

## Problem

Unattended bulk runs stop and nothing restarts them. The runs of 2026-11-07
and 2026-11-16 both stopped in the middle of a wave and stayed stopped until
the owner came back. Agents that are given a time budget also tend to declare
the work done early, and a bulk run has no cap on how many workers it starts
once its token budget is gone.

Factory has no shared place that answers four questions about a run: how much
of its time is left, whether it may finish yet, whether it needs to be told to
resume, and whether it may still start a worker.

## Proposed outcome

The `factory` CLI and its MCP server answer those questions from one small
run-state file that the caller names:

- **Clock with wrap-up.** A run with a deadline is in the work phase until
  about 80% of its time has passed, then in wrap-up (the rest is reserved for
  review and finish), then expired.
- **Fill gate (optional).** When the run was started with the fill option,
  finishing is refused during the work phase unless a reason to stop early is
  recorded.
- **Watchdog tick.** One call per tick says what to do with the run: resume
  it from its state file (it is idle or errored), nothing, or disarm the
  watchdog (the run is finished or its deadline has passed).
- **Budget cap.** Once the recorded token spend reaches the budget, the
  answer to "may I start another worker" is no.

The tick is shipped as unproven. It is not wired into any live run by this
change.

## Affected users and systems

- The owner, who starts bulk runs and leaves them unattended.
- Coordinating agents (Claude Code workflows, agent-mcp runs, Codex, agy) that
  call the `factory` CLI or MCP server.
- `shared/factory-cli` (new module, new subcommands and MCP tools), `NOTICE`
  and the package README. No service, cluster or gitops change.

## Constraints

- Python in the existing factory CLI and MCP server. No JavaScript.
- No new scheduler, daemon or server. The caller's existing loop, cron or
  agent-mcp machinery calls the tick every N minutes.
- Standard library only; no new dependency.
- The logic is adapted from `lib/clock.mjs`, `lib/watchdog.mjs` and
  `lib/spend.mjs` of DeadInternetStudios/100x-engineer-skill (MIT). `NOTICE`
  must name them.
- Upstream calls its own watchdog revival unproven. The tick must be proven on
  one real bulk run before anyone relies on it. That proof is an owner-side
  follow-up and is not part of this change.
- #3985 (finish gate on evidence) is open and touches the same CLI and MCP
  files. This change stays additive there and does not implement an
  evidence-based finish.

## Open questions

None. The proving run is recorded as a follow-up for the owner.
