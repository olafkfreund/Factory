---
status: approved
approved_digest: 39388192497399f2
issue: 4062
author: olafkfreund
---

# Intent: the shared providers find labelled GitLab issues and finished Azure DevOps items

## Problem

Checked on `origin/main` (1e088147): both claims are still true.

- `GitLabProvider.fetch_issues` and `fetch_prs` send `per_page=limit`, read one
  page (GitLab caps it at 100) and filter labels afterwards. A labelled issue
  outside the newest 100 is never found, and `limit=200` returns 100.
  `fetch_prs` filters the branches the same way.
- `AzureDevOpsProvider` treats only the state `Closed` as finished. In the Basic
  process (`To Do`, `Doing`, `Done`) finished items list as open, and
  `close_issue` writes a state the type does not have.

Root cause: GitLab filtering happens on the client after a single page. Azure
DevOps state names are process-specific, and the code hard-codes one of them.

## Proposed outcome

- O1: a labelled GitLab issue or merge request is found wherever it sits, and up
  to `limit` matching rows come back.
- O2: a cut by `limit` is visible in the log.
- O3: Azure DevOps finished items read as closed, and are filtered as closed, on
  Basic, Agile, Scrum, CMMI and custom processes.
- O4: `close_issue` uses a state the item's type has.
- O5: the provider guide says so.

## Affected users and systems

GitLab and Azure DevOps tenants of AIFactory, PFactory, TFactory and CFactory,
which carry byte-for-byte copies of `shared/factory-github`.

## Constraints

- Tests use mock transports only. No live GitLab or Azure DevOps is contacted.
- No new dependency or setting. Return types of the protocol stay as they are.
- Services get the change only by re-vendoring, after the merge.

## Open questions

None open. Decided by the manager on the owner's pre-approval of 2026-12-23.

- Finished means state category `Completed` or `Removed`.
- `reopen_issue` on Azure DevOps stays `NotImplementedError`.
- The cut is reported as a log warning, not in the return value.
