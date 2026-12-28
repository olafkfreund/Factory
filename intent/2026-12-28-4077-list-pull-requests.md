---
status: approved
approved_digest: d65f160b1aa95572
issue: 4077
author: olafkfreund
---

# Intent: both GitHub providers list pull requests with their body

## Problem

AIFactory, TFactory and PFactory use `fetch_prs` of the shared providers to find
the pull request a coding agent opened for an issue. `GitHubProvider` never asks
for the body, so "Fixes #N" is not seen. `HttpGitHubProvider` (projects with
their own token) has no `fetch_prs` at all. After 24 hours the task is marked
"declined" although the pull request exists, and pressing Start pays twice.

## Proposed outcome

- **O1.** `GitHubProvider.fetch_prs` returns the body.
- **O2.** `HttpGitHubProvider.fetch_prs` returns title, body, author, state, branches, address and dates for `open`, `closed`, `merged` and `all`, with the protocol's filters.
- **O3.** The four services carry the fixed files.

## Affected users and systems

AIFactory, PFactory, TFactory and CFactory, which copy the providers.
Needed by AIFactory#2585, TFactory#1979 and PFactory#1310.

## Constraints

- `PRData` keeps its shape. No other operation is added.
- The copied files keep their imports.

## Open questions

None. Decided by the manager on the owner's pre-approval of 2026-12-23:

- `gh` keeps its state in capitals. Other code may compare it; a caller that needs
  the state of a listed pull request compares without case.
- That `gh` ignores `since` and filters after the limit stays as it is. No caller
  uses `since` with it, and a caller treats a full list as possibly cut off.
