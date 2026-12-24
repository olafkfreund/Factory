---
status: approved
approved_digest: eee767c961e791f2
issue: 4056
author: olafkfreund
---

# Intent: GitLab check_permissions must look up the exact member

## Problem

`GitLabProvider.check_permissions(username)` in
`shared/factory-github/providers/gitlab_provider.py` asks
`GET /api/v4/projects/{id}/members/all?query=<name>` and takes the first
result. `query` is a search over name, email and username, so the first result
can be somebody else. Asking about `alice` can return the level of
`alice-admin`. An empty name returns the level of whoever is listed first.
The account state of the result is not read either.

Checked on `origin/main` (103bf0fb): still true. Nothing reads the GitLab
answer today (PFactory's `stage_policy.py` calls `check_permissions` for GitHub
only and looks up the GitLab member itself). It has to be right before anything
reads a GitLab comment as an approval (olafkfreund/AIFactory#2173).

## Proposed outcome

- **O1.** Only the member whose username equals the given name, ignoring case, decides the answer, inherited members included.
- **O2.** No exact match, an inactive account or membership, an empty name, a failed request or a malformed answer gives `none`.
- **O3.** The guide says so.

## Affected users and systems

The Factory hub. PFactory, AIFactory, TFactory and CFactory vendor the file and
get the change with their next re-vendor.

## Constraints

- Smallest change in the one method. No new dependency or setting.
- Vendored copies are not edited from here.
- No live GitLab is contacted.

## Open questions

None open. Decided by the manager on the owner's pre-approval of 2026-12-23:

- A pending (`membership_state` other than `active`) or expired membership counts as inactive.
- A failed request returns `none` and logs a warning; it does not raise.
