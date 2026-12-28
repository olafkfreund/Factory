---
status: approved
approved_digest: 5ae64d4c822798b7
spec_digest: f2ab1cb9d7b9bd0c
issue: 4077
spec: spec/2026-12-28-4077-list-pull-requests.md
tiers:
  1: "standard — local new logic in the shared providers, with regression tests"
reviewers:
  - agy (plan) # independent read of the filter rules before approval
  - agy (diff) # every task gets a diff review, by a provider other than the implementer
files:
  - intent/2026-12-28-4077-list-pull-requests.md
  - spec/2026-12-28-4077-list-pull-requests.md
  - plan/2026-12-28-4077-list-pull-requests.md
  - shared/factory-github/providers/github_provider.py
  - shared/factory-github/providers/http_github_provider.py
  - tests/test_list_pull_requests.py
dependencies: []
---

# Plan: both GitHub providers list pull requests with their body

Factory hub, branch off `origin/main` for #4077. The pull request targets `main`
and says `Refs #4077`, because O3 is closed after the merge. One worker does the
step; no coders.

- `gh`: ask for `body`.
- HTTP: REST pull list, paged up to `limit` matching rows, protocol filters,
  `merged` from `merged_at`, bot authors as `app/<name>`, failures raise.

## Done when

| Outcome | Proven by | When |
|---|---|---|
| O1 the `gh` list has the body | `tests/test_list_pull_requests.py` | pre-merge |
| O2 the HTTP provider lists pull requests | `tests/test_list_pull_requests.py` | pre-merge |
| O3 the services carry the files | one copy pull request per service, with the drift check green | post-merge |

## Steps

1. `shared/factory-github/providers/`: `github_provider.py` `fetch_prs` fields,
   `http_github_provider.py` `fetch_prs`, `_parse_pr`, `_pr_matches` and the
   module docstring; tests first → verify by
   `pytest tests/test_list_pull_requests.py`
   Deps: none
   Traps: the services copy these files whole; keep the imports.
   Skills: none

## Post-merge

1. Copy the files into AIFactory, TFactory, PFactory and CFactory at the merge
   commit and set `HUB_SHA`. Tick O3.

## Tests

The command in step 1, every `tests` file that names a provider, and ruff.

## Rollback

Revert the commit. Services keep their pinned copy until they are changed.

## Deviations

None yet.

## Evidence

- 1 red: `pytest tests/test_list_pull_requests.py` with the new tests on main's code → 22 failed
- 1: `pytest tests/test_list_pull_requests.py` → 22 passed
- 1: `pytest` on the tests/ files that name a provider or factory-github → 687 passed
- O1: `pytest tests/test_list_pull_requests.py` → 22 passed
- O2: `pytest tests/test_list_pull_requests.py` → 22 passed

## Review triage
- agy-plan r1: 6 findings
- agy-plan r1 F1 Two questions were left open in the intent => fixed (intent/2026-12-28-4077-list-pull-requests.md)
- agy-plan r1 F2 A since without a time zone is read in the host's zone => fixed (shared/factory-github/providers/http_github_provider.py)
- agy-plan r1 F3 The risks contradict each other about closed and merged => fixed (spec/2026-12-28-4077-list-pull-requests.md)
- agy-plan r1 F4 Draft flag and missing author differ between the two providers => fixed (shared/factory-github/providers/github_provider.py)
- agy-plan r1 F5 A pull request that moves between pages comes twice => fixed (shared/factory-github/providers/http_github_provider.py)
- agy-plan r1 F6 No tests for a later page, a since without zone, a draft => fixed (tests/test_list_pull_requests.py)
- agy-diff r1: 0 findings
