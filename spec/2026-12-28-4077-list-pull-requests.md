---
status: approved
approved_digest: f2ab1cb9d7b9bd0c
intent_digest: d65f160b1aa95572
issue: 4077
intent: intent/2026-12-28-4077-list-pull-requests.md
---

# Spec: both GitHub providers list pull requests with their body

## Design

- **`gh` provider:** `body` is added to the fields `fetch_prs` asks for. The
  parser already returns it.
- **HTTP provider:** `fetch_prs` reads `GET /repos/{repo}/pulls`, 100 a page.
  - `open`, `closed` and `all` go to GitHub. `merged` asks for `closed` and keeps
    rows with `merged_at`. A merged row has state `merged`. So `closed` includes
    merged ones. Another state raises `ValueError`.
  - `base_branch` goes to GitHub. `author`, `head_branch` and `labels` (all of
    them) are checked here. `limit` counts matching rows.
  - `since` means updated at or after. The list is then read newest-updated first
    and stops at the first older row.
  - A failed read or a page that is not a list raises. It is never an empty list.
  - No diff, files or change counts, as in the `gh` list.
- **Authors:** REST `<name>[bot]` becomes `app/<name>`, which is what `gh` prints.

## Alternatives rejected

- `_comment_pages`, the file's paging helper: it reads every page and raises at
  its page cap. It cannot stop at `limit`. The loop follows `fetch_issues`.
- GitHub's `head` parameter: it needs `owner:branch` and would miss forks.
- The search API: another rate limit and other rows.

## Risks

- Copilot: REST gives the login `Copilot`, without `[bot]`. It stays `Copilot`,
  while `gh` prints `app/copilot-swe-agent` (seen on public pull requests of
  microsoft/vscode, 2026-12-28; `gh --state closed` includes merged ones).
- State differs in case between the two providers (see the intent).
- `raw_data` is the REST row, so its keys differ from the `gh` one.
- A filter that matches little reads every pull request of the repository.
- `gh` applies author, label and branch filters after the limit and ignores
  `since`; the REST list applies them before it.

## Verification

- O1, O2: `tests/test_list_pull_requests.py`
- O3: the copy pull requests of the four services
