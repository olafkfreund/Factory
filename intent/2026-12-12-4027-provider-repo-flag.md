---
status: approved
approved_digest: 541ce44a384d4b29
issue: 4027
author: olafkfreund
---

# Intent: GitHubProvider's direct gh calls act on the provider's repository

## Problem

`GitHubProvider` (`shared/factory-github/providers/github_provider.py`) is
built for one repository, `_repo`. Most of its work goes through `GHClient`
helper methods that add `-R <repo>` to the `gh` command. But seven calls go
straight to `GHClient.run`, and `run` adds nothing. For those, `gh` picks
the repository from the git remote of the working directory.

So when the provider runs from a checkout of another repository, or from a
directory with several remotes, these calls act on the wrong repository or
fail:

- `merge_pr`: `gh pr merge`
- `enable_auto_merge`: `gh pr merge --auto`
- `close_pr`: `gh pr close`
- `create_issue`: `gh issue create`
- `close_issue`: `gh issue close`
- `create_label`: `gh label create`
- `list_labels`: `gh label list`

Merging or closing in the wrong repository is the serious case. The issue
names six calls; `list_labels` is a seventh in the same file with the same
gap. #4025 fixed the eighth, `reopen_issue`.

## Proposed outcome

- **O1.** Each of the seven calls passes `-R <the provider's repo>` to
  `gh`, and one test per call asserts the exact arguments.
- **O2.** Nothing else about the seven methods changes: the same
  subcommand, flags and return values, and the existing provider tests pass.
- **O3.** AIFactory, PFactory, TFactory and CFactory carry the changed file
  and their drift gates pass.

## Affected users and systems

- `shared/factory-github/providers/github_provider.py` and a new test file
  under `tests/` in Factory.
- AIFactory, PFactory, TFactory and CFactory, which each carry a byte-exact
  copy of the file under `apps/backend/runners/github/`. They change only
  when they re-vendor, after this merges.
- Every service flow that merges or closes a pull request, or creates or
  closes an issue, through `GitHubProvider`.

## Constraints

- `GHClient.run` itself does not change: it also carries `gh api` calls,
  which do not take `-R`.
- The two `gh api graphql` calls in the provider stay as they are.
- Out of scope, same weakness in another file: five `GHClient` helper
  methods build `gh issue ...` commands without `-R` (`issue_list`,
  `issue_get`, `issue_comment`, `issue_add_labels`, `issue_remove_labels`),
  and several `gh api` helpers use the `{owner}/{repo}` placeholder, which
  `gh` also fills from the working directory. That is a change to the
  client, not the provider, and needs its own issue.
- No deploy, cluster or secret change is needed to prove O1 and O2. O3
  happens in the portals after the merge.

## Open questions

None.
