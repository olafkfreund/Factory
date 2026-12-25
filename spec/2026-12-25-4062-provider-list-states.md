---
status: approved
approved_digest: 0cb63a1b2999addd
intent_digest: 39388192497399f2
issue: 4062
intent: intent/2026-12-25-4062-provider-list-states.md
---

# Spec: GitLab server-side filters and paging; Azure DevOps state categories

## Design

Decided by the manager on the owner's pre-approval of 2026-12-23.

**GitLab.** `fetch_issues` sends `labels` (comma-separated, all must match).
`fetch_prs` sends `labels`, `target_branch` and `source_branch`. The local
filters go away. One helper, `_list_up_to`, asks for 100 rows a page and follows
`x-next-page` until the list ends or it holds more than `limit` rows. It returns
at most `limit` rows and logs a warning when it held more. Rows are keyed by
`iid`, so a row that a new item shifts onto the next page is returned once. A
page that brings no new row ends the read, so a server that repeats
`x-next-page` cannot loop it. `limit <= 0` returns no rows without a request.
The bound is the caller's
`limit`, as in `HttpGitHubProvider.fetch_issues`. The GitHub providers log
nothing on a cut; the warning is what this change adds for GitLab.

**Azure DevOps.** One request per provider instance,
`GET {org}/{project}/_apis/wit/workitemtypes?api-version=7.1`, returns every
type with its `states` and their `category` (same `vso.work` scope as reading
items). The provider keeps `{type: {state: category}}` for `Completed` and
`Removed`.

- Parsing: `closed` when the item's state is finished for its own type.
- WIQL, open: one `([System.WorkItemType] <> T OR [System.State] NOT IN (...))`
  per type. Closed: the matching `OR` of `= T AND ... IN (...)`. Every name goes
  through `_wiql_literal`.
- `close_issue`: reads the item. Already finished: `True`, nothing written.
  Otherwise it writes the type's `Completed` state (`Closed` if it is one, so
  Agile and CMMI behave as before, else the first). No `Completed` state, or the
  read fails with an HTTP status: `False`. A closing comment is posted only when
  the state is about to be written, so never in those cases.
- `create_issue` reads the types before the POST, so a failed lookup cannot
  follow a successful create and invite a duplicate.
- A failed lookup raises. `fetch_issues` reads the types before the query for
  every state, `all` included: inside the per-item loop a failure would only be
  logged and the item dropped.
- `apply_labels` and `remove_labels` read the raw work item for its tags and do
  not depend on the lookup.
- A 200 body without `value`, or with `value: null`, counts as no types. A lookup with no finished state
  logs a warning.
- `reopen_issue` is unchanged: it raises, so nothing is wrong on Done states.

## Alternatives rejected

- Add `Done` to a list of names: breaks custom processes.
- One flat list of finished names for all types: a name can be finished on one
  type and open on another.
- `.../workitemtypes/{type}/states` per type: many requests for the same data.
- Page GitLab and keep filtering locally: reads the whole project for one label.
- A new "truncated" field on the return value: changes the protocol for four
  services, and no caller asks for it.

## Risks

- Azure DevOps behaviour rests on Microsoft's REST reference, not on a live
  project. A process rule can still refuse a direct transition; `close_issue`
  then returns `False`, as today. The closing comment is already on the item in
  that case, and a retry posts it again.
- A GitLab `limit` above 100 now returns more rows, and `fetch_prs` reads details
  for each one.
- After re-vendoring, label auto-fix may match a backlog of old issues and start
  a run for each (up to 100 a poll). On Azure DevOps, AIFactory label intake may
  likewise route older open `factory:*` items that finished ones used to push out
  of its 100. CFactory may import up to `import_max` cards
  and move untouched cards to `done`. The plan's Post-merge says what to check;
  a cap in the services is outside this issue.
- A label literally named `None` or `Any` means "no label" or "any label" to
  GitLab.
- Paging is by offset: an item deleted between two requests can make one row be
  skipped in that read.
- Without `x-next-page` (a proxy strips it) only the first page is read.

## Verification

`tests/test_provider_list_states.py` with `httpx.MockTransport`: 39 cases, 29
fail on 1e088147 and all pass with the change. The related hub suites pass.
