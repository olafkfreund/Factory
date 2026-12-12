---
status: approved
approved_digest: 1c75800dbe68b833
intent_digest: 541ce44a384d4b29
issue: 4027
intent: intent/2026-12-12-4027-provider-repo-flag.md
---

# Spec: GitHubProvider's direct gh calls act on the provider's repository

## Design

In `shared/factory-github/providers/github_provider.py`, each of the seven
direct `self._gh_client.run(...)` calls gets `"-R", self._repo` as the last
two arguments of its command, the same shape #4025 gave `reopen_issue`:

| Method | Command after the change |
|---|---|
| `merge_pr` | `pr merge <n> --merge/--squash/--rebase [--subject <t>] --yes -R <repo>` |
| `enable_auto_merge` | `pr merge <n> --auto --squash/--merge/--rebase -R <repo>` |
| `close_pr` | `pr close <n> -R <repo>` |
| `create_issue` | `issue create --title <t> --body <b> [--label ...] [--assignee ...] -R <repo>` |
| `close_issue` | `issue close <n> -R <repo>` |
| `create_label` | `label create <name> --color <c> [--description <d>] --force -R <repo>` |
| `list_labels` | `label list --json name,color,description -R <repo>` |

Nothing else in the methods changes: the same flags in the same order, the
same error handling and return values. `_repo` is a required field of the
provider, so the flag always has a value.

A new test file, `tests/test_github_provider_repo_flag.py`, has one
parametrised test with one case per method. Each case builds a
`GitHubProvider(_repo="acme/widgets", _gh_client=<fake>)`, calls the
method, and asserts that the fake's `run` received exactly the expected
argument list ending in `-R acme/widgets`. The fake has only `run`.
`create_issue` reads the new issue back through `fetch_issue`; the test
replaces `fetch_issue`, because that read is not under test. The test uses
`asyncio.run`, so it needs no pytest plugin and no `httpx`, and it cannot
be skipped.

## Alternatives rejected

- **Make `GHClient.run` add `-R`.** It would cover every caller at once,
  but `run` also carries `gh api` and `gh api graphql`, which reject `-R`.
  It would change every `gh` command of four services in one step.
- **A private helper on the provider that appends the flag.** One place
  instead of seven, but `reopen_issue` already has the flag inline from
  #4025, and three of the seven commands are built up in a `cmd` list
  where an inline `extend` is as short as a helper call.
- **Call the client's private `_add_repo_flag`.** The tests inject a fake
  client that has only `run`; reaching into a private method of the real
  client breaks that seam.
- **Fix the `GHClient` helpers in the same change.** A different file and
  a different kind of change (the `{owner}/{repo}` placeholders need the
  repository in the URL, not a flag). The intent puts it out of scope.

## Risks

- **`gh pr merge` behaves differently with `-R`.** Without `-R`, `gh` works
  in the local checkout and can switch or update the local branch after a
  merge. With `-R` it does not touch the working directory. The provider
  never relied on that, and it passes no `--delete-branch`. This is the
  intended effect, but it is a real behaviour change for merges.
- **A caller that ran the provider in a checkout of another repository on
  purpose.** It now acts on `_repo`, which is what every read through the
  client's helpers already did.
- **Portals lag.** Until a portal re-vendors, its copy still has the gap.
  The drift gates compare against the hub commit each portal pins, so
  nothing fails at merge time.
- No host or deployment is touched by the hub change.

## Verification

- O1: `tests/test_github_provider_repo_flag.py`, seven cases, one per
  method, each asserting the exact argument list. All seven fail before
  the provider change and pass after it.
- O2: the expected lists in those cases contain every existing flag in its
  existing order, so a dropped or reordered flag fails the same test;
  `tests/test_issue_reopen.py`, `tests/test_provider_comments.py` and
  `tests/test_provider_protocol_split.py` pass unchanged; `pytest -q tests/`
  passes; the drift gate self-test passes.
- O3: after the merge, each portal's re-vendor pull request shows its drift
  gate green against the new hub commit.
