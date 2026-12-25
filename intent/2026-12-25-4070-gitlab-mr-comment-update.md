---
status: approved
approved_digest: 6efbe8a351d2d2d9
issue: 4070
author: olafkfreund
---

# Intent: the shared GitLab provider can change a merge request comment

## Problem

Checked on this branch at origin/main: the claim is true. `GitLabProvider` in
`shared/factory-github/providers/gitlab_provider.py` has `add_comment`,
`fetch_pr_comments` and no way to change a note. No shared provider has one.

Root cause: the method was never written. TFactory#1953 needs it, so that the
result of a test run stays one comment on the merge request.

## Proposed outcome

- **O1.** One call rewrites the text of one note of a merge request.
- **O2.** A refused change raises, so the caller can report it.
- **O3.** A number that is not a plain number raises before any request is sent.
- **O4.** The guide says which provider has the method.

## Affected users and systems

TFactory (TFactory#1953) is the caller. AIFactory, PFactory, TFactory and
CFactory take the new copy of the shared file after the merge.

## Constraints

- Merge request address only: an issue can have the same number.
- No new dependency, setting or protocol method.
- #4068 merges first. It does not touch this file.

## Open questions

None. Settled below. Decided by the manager on the owner's pre-approval of
2026-12-23:

- The method is on `GitLabProvider` only, not in the protocol: the one caller
  needs GitLab, and a protocol method would need every provider.
- The merge request number is checked too, not only the note number.
