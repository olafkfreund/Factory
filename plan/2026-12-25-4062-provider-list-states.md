---
status: draft
issue: 4062
spec: spec/2026-12-25-4062-provider-list-states.md
tiers:
  1: "standard - local new logic with a regression check"
  2: "standard - local new logic with a regression check"
  3: "light - one paragraph of documentation"
reviewers:
  - agy (plan) # independent read before approval
  - agy (diff) # every task gets a diff review, by a provider other than the implementer
files:
  - intent/2026-12-25-4062-provider-list-states.md
  - spec/2026-12-25-4062-provider-list-states.md
  - plan/2026-12-25-4062-provider-list-states.md
  - shared/factory-github/providers/gitlab_provider.py
  - shared/factory-github/providers/azure_devops_provider.py
  - tests/test_provider_list_states.py
  - docs/dev/provider-capability-matrix.md
dependencies: []
---

# Plan: GitLab filters and paging; Azure DevOps finished states

Factory hub, this task's branch off `origin/main`. The pull request targets
`main`. All steps are done by the manager session; no coders.

## Decisions carried from the spec

Decided by the manager on the owner's pre-approval of 2026-12-23.

- GitLab: send `labels`, `target_branch`, `source_branch`; drop the local
  filters; 100 rows a page, follow `x-next-page`, stop past `limit`, drop
  rows repeated across pages (by `iid`), return `limit` rows and log a warning on a cut.
- Azure DevOps: finished = category `Completed` or `Removed`, read once per
  instance from `_apis/wit/workitemtypes`, matched per work item type.
- `close_issue`: finished item returns `True` without a write; else the type's
  `Completed` state (`Closed` preferred); none, or a failed read, returns `False`.
- `create_issue` reads the types before the POST. `reopen_issue` is unchanged.
- A failed lookup raises, and `fetch_issues` reads it before the query for every
  state. `apply_labels` and `remove_labels` read only the tags, without it.
- A 200 body without `value` counts as no types (the services' WIQL test
  answers `{}` there and stays green); no finished state at all logs a warning.
- Not changed: protocol, return types, other providers, vendored copies.

## Done when

| Outcome | Proven by | When |
|---|---|---|
| O1 labelled GitLab rows are found, up to `limit` | step 1 label, paging and merge request tests, red before | pre-merge |
| O2 a cut is logged, a full list is not | step 1 log tests | pre-merge |
| O3 finished ADO items are closed on any process | step 2 state and WIQL tests, red before | pre-merge |
| O4 `close_issue` uses the type's state | step 2 close tests, red before | pre-merge |
| O5 the guide says so | step 3 paragraph | pre-merge |

## Steps

1. `tests/test_provider_list_states.py` (new) and
   `shared/factory-github/providers/gitlab_provider.py`. Write the whole test
   file first (GitLab and Azure cases; the fake GitLab endpoint filters and pages
   itself) and see it fail, then apply the diff below → verify by
   `pytest tests/test_provider_list_states.py -k gitlab` → all pass.
   Deps: none
   Traps: keep `follow_redirects=False` in `_client()`. Do not `ruff format` the
   provider files (not clean already); the test file must be clean. The ratchet
   covers `tests/`; do not add `type: ignore` for the `providers` imports. Do not
   commit `graphify-out/`.
   Skills: none

   Test cases: label on issue 150 of 200 found and `labels=fix,p1` sent; 350
   issues with `limit=200` give 200 in 3 requests with a warning; 150 and 200
   issues give no warning; a row repeated across pages is returned once; a merge request at 150 found with both branch params;
   ADO state per category on Basic, Agile and a custom process where `Done` is
   open on one type; open and closed WIQL text and one lookup; close writes
   `Done`, `Closed`, `Done`, `Signed Off` per type; a finished item is not
   written; a type without a `Completed` state returns `False`; a `Removed` state
   listed first is never written; `Closed` wins over an earlier `Completed` state;
   a failed lookup fails the list in all three states, creates nothing, returns
   `False` from close and does not stop a tag write; no finished state warns and
   sends no closed query; the merge request list carries `labels`.

   Also run `ruff check tests/test_provider_list_states.py` and
   `python scripts/check_artifact_approvals.py` (0 findings).

```diff
diff --git a/shared/factory-github/providers/gitlab_provider.py b/shared/factory-github/providers/gitlab_provider.py
index 46e5d79..6c9625a 100644
--- a/shared/factory-github/providers/gitlab_provider.py
+++ b/shared/factory-github/providers/gitlab_provider.py
@@ -39,6 +39,9 @@ logger = logging.getLogger(__name__)
 _COMMENT_PAGE_SIZE = 100
 _COMMENT_MAX_PAGES = 20
 
+# The same per-page cap applies to the issue and merge request lists.
+_LIST_PAGE_SIZE = 100
+
 
 @dataclass
 class GitLabProvider(FanoutCommentsMixin):
@@ -163,40 +166,28 @@ class GitLabProvider(FanoutCommentsMixin):
     async def fetch_prs(self, filters: PRFilters | None = None) -> list[PRData]:
         """Fetch merge requests list with optional filters."""
         filters = filters or PRFilters()
-        params: dict[str, Any] = {"per_page": filters.limit}
+        params: dict[str, Any] = {}
 
         if filters.state == "open":
             params["state"] = "opened"
         elif filters.state in ("closed", "merged"):
             params["state"] = filters.state
 
+        # Filtered by GitLab, so the limit counts matching rows only.
+        if filters.labels:
+            params["labels"] = ",".join(filters.labels)
+        if filters.base_branch:
+            params["target_branch"] = filters.base_branch
+        if filters.head_branch:
+            params["source_branch"] = filters.head_branch
+
         async with self._client() as client:
-            resp = await client.get(
-                f"/api/v4/projects/{self._project_id}/merge_requests", params=params
+            mr_list = await self._list_up_to(
+                client, "merge_requests", params, filters.limit
             )
-            resp.raise_for_status()
-            mr_list = resp.json()
 
             results = []
             for mr in mr_list:
-                # Apply labels filter
-                if filters.labels:
-                    mr_labels = mr.get("labels") or []
-                    if not all(label in mr_labels for label in filters.labels):
-                        continue
-
-                # Apply branch filter
-                if (
-                    filters.base_branch
-                    and mr.get("target_branch") != filters.base_branch
-                ):
-                    continue
-                if (
-                    filters.head_branch
-                    and mr.get("source_branch") != filters.head_branch
-                ):
-                    continue
-
                 # Fetch full MR details (including diffs) for conformance
                 try:
                     full_pr = await self.fetch_pr(mr["iid"])
@@ -368,30 +359,50 @@ class GitLabProvider(FanoutCommentsMixin):
     ) -> list[IssueData]:
         """Fetch issues with optional filters."""
         filters = filters or IssueFilters()
-        params: dict[str, Any] = {"per_page": filters.limit}
+        params: dict[str, Any] = {}
 
         if filters.state == "open":
             params["state"] = "opened"
         elif filters.state == "closed":
             params["state"] = "closed"
 
+        # Filtered by GitLab, so the limit counts matching issues only.
+        if filters.labels:
+            params["labels"] = ",".join(filters.labels)
+
         async with self._client() as client:
+            issues = await self._list_up_to(client, "issues", params, filters.limit)
+        return [self._parse_issue_data(issue) for issue in issues]
+
+    async def _list_up_to(
+        self,
+        client: httpx.AsyncClient,
+        resource: str,
+        params: dict[str, Any],
+        limit: int,
+    ) -> list[dict[str, Any]]:
+        """Read up to ``limit`` rows of a project list, following ``x-next-page``.
+
+        Reads one row past the limit where there is one, so a cut is logged.
+        Rows are keyed by ``iid``: a new item shifts the pages and repeats a row.
+        """
+        rows: dict[int, dict[str, Any]] = {}
+        page: str | None = "1"
+        while page and len(rows) <= limit:
             resp = await client.get(
-                f"/api/v4/projects/{self._project_id}/issues", params=params
+                f"/api/v4/projects/{self._project_id}/{resource}",
+                params={**params, "per_page": _LIST_PAGE_SIZE, "page": page},
             )
             resp.raise_for_status()
-            issues_list = resp.json()
-
-            results = []
-            for issue in issues_list:
-                # Labels filter
-                if filters.labels:
-                    issue_labels = issue.get("labels") or []
-                    if not all(label in issue_labels for label in filters.labels):
-                        continue
-
-                results.append(self._parse_issue_data(issue))
-            return results
+            rows.update((row["iid"], row) for row in resp.json())
+            page = resp.headers.get("x-next-page")
+        if len(rows) > limit:
+            logger.warning(
+                "GitLab %s list cut at limit=%d; more match the filters",
+                resource,
+                limit,
+            )
+        return list(rows.values())[:limit]
 
     async def create_issue(
         self,
```

2. `shared/factory-github/providers/azure_devops_provider.py`, apply the diff
   below → verify by `pytest tests/test_provider_list_states.py` → 30 passed,
   and `pytest tests/test_provider_*.py tests/test_http_github_provider.py
   tests/test_jira_provider.py tests/test_bitbucket_provider.py
   tests/test_azure_devops_wiql.py tests/test_gitlab_check_permissions.py
   tests/test_issue_reopen.py tests/test_string_issue_identifier.py
   tests/test_check_factory_github_drift.py` → no failure.
   Deps: 1
   Traps: every state and type name in WIQL goes through `_wiql_literal`.
   Skills: none

```diff
diff --git a/shared/factory-github/providers/azure_devops_provider.py b/shared/factory-github/providers/azure_devops_provider.py
index ab10f11..4506cdc 100644
--- a/shared/factory-github/providers/azure_devops_provider.py
+++ b/shared/factory-github/providers/azure_devops_provider.py
@@ -43,6 +43,11 @@ _COMMENT_MAX_PAGES = 10
 _COMMENT_API_VERSION = "7.1-preview.4"
 
 
+# Work item state categories that mean the item is no longer open work. State
+# names differ per process and per work item type; the categories do not.
+_FINISHED_CATEGORIES = ("Completed", "Removed")
+
+
 def _wiql_literal(value: str) -> str:
     """Render ``value`` as a WIQL single-quoted string literal.
 
@@ -82,6 +87,7 @@ class AzureDevOpsProvider(FanoutCommentsMixin):
     _project: str | None = None
     _base_url: str = "https://dev.azure.com"
     _project_dir: str | None = None
+    _finished_cache: dict[str, dict[str, str]] | None = field(default=None, repr=False)
 
     def __post_init__(self):
         # Fallback parsing organization and project from repo string if needed
@@ -369,13 +375,44 @@ class AzureDevOpsProvider(FanoutCommentsMixin):
     # -------------------------------------------------------------------------
     async def fetch_issue(self, number: IssueRef) -> IssueData:
         """Fetch an Azure DevOps work item."""
+        wi = await self._fetch_work_item(number)
+        return self._parse_work_item(wi, await self._finished_states())
+
+    async def _fetch_work_item(self, number: IssueRef) -> dict[str, Any]:
         iid = as_issue_int(number, "Azure DevOps")
         url = f"{self._base_url}/{self._org}/{self._proj}/_apis/wit/workitems/{iid}?api-version=7.1"
         async with self._client() as client:
             resp = await client.get(url)
             resp.raise_for_status()
-            wi = resp.json()
-            return self._parse_work_item(wi)
+            return resp.json()
+
+    async def _finished_states(self) -> dict[str, dict[str, str]]:
+        """Finished states per work item type, as ``{type: {state: category}}``.
+
+        One request per provider instance; works for custom processes too.
+        """
+        if self._finished_cache is None:
+            project = f"{self._base_url}/{self._org}/{self._proj}"
+            url = f"{project}/_apis/wit/workitemtypes?api-version=7.1"
+            async with self._client() as client:
+                resp = await client.get(url)
+                resp.raise_for_status()
+                types = resp.json().get("value", [])
+            self._finished_cache = {
+                t["name"]: {
+                    s["name"]: s["category"]
+                    for s in t.get("states") or []
+                    if s.get("category") in _FINISHED_CATEGORIES
+                }
+                for t in types
+            }
+            if not any(self._finished_cache.values()):
+                logger.warning(
+                    "Azure DevOps project %s lists no finished work item states; "
+                    "every item reads as open",
+                    self._proj,
+                )
+        return self._finished_cache
 
     async def fetch_issues(
         self, filters: IssueFilters | None = None
@@ -386,12 +423,34 @@ class AzureDevOpsProvider(FanoutCommentsMixin):
             f"{self._base_url}/{self._org}/{self._proj}/_apis/wit/wiql?api-version=7.1"
         )
 
-        # Build WIQL state filter
+        # Build WIQL state filter, per work item type: one type's finished
+        # state name may be another type's open one.
         state_condition = ""
-        if filters.state == "open":
-            state_condition = "AND [System.State] <> 'Closed'"
-        elif filters.state == "closed":
-            state_condition = "AND [System.State] = 'Closed'"
+        # Looked up for every state: a failure inside the per-item loop below
+        # would be logged and would silently drop the item.
+        states_by_type = await self._finished_states()
+        if filters.state in ("open", "closed"):
+            finished = [
+                (
+                    _wiql_literal(wi_type),
+                    ", ".join(_wiql_literal(state) for state in states),
+                )
+                for wi_type, states in states_by_type.items()
+                if states
+            ]
+            if filters.state == "open":
+                state_condition = " ".join(
+                    f"AND ([System.WorkItemType] <> {t} OR [System.State] NOT IN ({s}))"
+                    for t, s in finished
+                )
+            elif finished:
+                matches = " OR ".join(
+                    f"([System.WorkItemType] = {t} AND [System.State] IN ({s}))"
+                    for t, s in finished
+                )
+                state_condition = f"AND ({matches})"
+            else:
+                return []
 
         wiql_query = f"""
         SELECT [System.Id], [System.Title], [System.State]
@@ -443,10 +502,12 @@ class AzureDevOpsProvider(FanoutCommentsMixin):
                 {"op": "add", "path": "/fields/System.Tags", "value": "; ".join(labels)}
             )
 
+        # Read before creating: a failed lookup must not follow a successful POST.
+        finished = await self._finished_states()
         async with self._patch_client() as client:
             resp = await client.post(url, json=patch)
             resp.raise_for_status()
-            return self._parse_work_item(resp.json())
+            return self._parse_work_item(resp.json(), finished)
 
     async def reopen_issue(self, number: IssueRef) -> bool:
         """Not supported: reopening needs a target state the caller cannot name."""
@@ -458,8 +519,27 @@ class AzureDevOpsProvider(FanoutCommentsMixin):
         if comment:
             await self.add_comment(number, comment)
 
+        try:
+            item = await self.fetch_issue(number)
+        except httpx.HTTPStatusError as e:
+            logger.error(f"Cannot close ADO work item {wi_id}: {e}")
+            return False
+        if item.state == "closed":
+            return True
+        wi_type = item.raw_data.get("fields", {}).get("System.WorkItemType", "")
+        states = (await self._finished_states()).get(wi_type, {})
+        completed = [name for name, cat in states.items() if cat == "Completed"]
+        if not completed:
+            logger.error(
+                "Cannot close ADO work item %d: type %r has no Completed state",
+                wi_id,
+                wi_type,
+            )
+            return False
+        target = "Closed" if "Closed" in completed else completed[0]
+
         url = f"{self._base_url}/{self._org}/{self._proj}/_apis/wit/workitems/{wi_id}?api-version=7.1"
-        patch = [{"op": "add", "path": "/fields/System.State", "value": "Closed"}]
+        patch = [{"op": "add", "path": "/fields/System.State", "value": target}]
         async with self._patch_client() as client:
             resp = await client.patch(url, json=patch)
             return resp.status_code == 200
@@ -654,8 +734,8 @@ class AzureDevOpsProvider(FanoutCommentsMixin):
         iid = as_issue_int(issue_or_pr_number, "Azure DevOps")
         # For simplicity, we implement tag updating on the work item
         try:
-            full_wi = await self.fetch_issue(str(iid))
-            existing_tags = full_wi.labels
+            wi = await self._fetch_work_item(iid)
+            existing_tags = self._parse_work_item(wi, {}).labels
             all_tags = list(set(existing_tags + labels))
 
             url = f"{self._base_url}/{self._org}/{self._proj}/_apis/wit/workitems/{iid}?api-version=7.1"
@@ -675,8 +755,8 @@ class AzureDevOpsProvider(FanoutCommentsMixin):
         """Remove tags from work item."""
         iid = as_issue_int(issue_or_pr_number, "Azure DevOps")
         try:
-            full_wi = await self.fetch_issue(str(iid))
-            existing_tags = full_wi.labels
+            wi = await self._fetch_work_item(iid)
+            existing_tags = self._parse_work_item(wi, {}).labels
             filtered_tags = [t for t in existing_tags if t not in labels]
 
             url = f"{self._base_url}/{self._org}/{self._proj}/_apis/wit/workitems/{iid}?api-version=7.1"
@@ -739,7 +819,9 @@ class AzureDevOpsProvider(FanoutCommentsMixin):
     # -------------------------------------------------------------------------
     # Formatting utilities
     # -------------------------------------------------------------------------
-    def _parse_work_item(self, wi: dict[str, Any]) -> IssueData:
+    def _parse_work_item(
+        self, wi: dict[str, Any], finished: dict[str, dict[str, str]]
+    ) -> IssueData:
         fields = wi.get("fields", {})
         tags_str = fields.get("System.Tags") or ""
         labels = [t.strip() for t in tags_str.split(";")] if tags_str else []
@@ -756,7 +838,10 @@ class AzureDevOpsProvider(FanoutCommentsMixin):
             author=fields.get("System.CreatedBy", {}).get("uniqueName")
             or fields.get("System.CreatedBy", {}).get("displayName")
             or "",
-            state="closed" if fields.get("System.State") == "Closed" else "open",
+            state="closed"
+            if fields.get("System.State")
+            in finished.get(fields.get("System.WorkItemType"), {})
+            else "open",
             labels=labels,
             created_at=self._parse_datetime(fields.get("System.CreatedDate")),
             updated_at=self._parse_datetime(fields.get("System.ChangedDate")),
```

3. `docs/dev/provider-capability-matrix.md`, add the paragraph below → verify by
   reading it. The repo keeps no changelog for this layer.
   Deps: 2
   Traps: none
   Skills: none

```diff
diff --git a/docs/dev/provider-capability-matrix.md b/docs/dev/provider-capability-matrix.md
index bfe9ded..7a55b20 100644
--- a/docs/dev/provider-capability-matrix.md
+++ b/docs/dev/provider-capability-matrix.md
@@ -95,6 +95,14 @@ ones included. No exact match, an inactive account, a pending or expired
 membership, an empty name or a failed request is `none` (Factory#4056). A
 product has this behaviour once it has re-vendored `shared/factory-github`.
 
+**Issue and merge request lists.** GitLab applies the label and branch filters
+itself and the list is paged up to the caller's `limit`; a warning is logged
+when more rows match. Azure DevOps reads which states are finished from the
+project's work item types (state category `Completed` or `Removed`), so Basic,
+Scrum and custom processes work. `close_issue` moves the item to a `Completed`
+state of its own type, and returns `False` when the type has none. `reopen_issue`
+is not supported on Azure DevOps.
+
 **`assign_to_user` on Azure DevOps raises `NotImplementedError`.** A permanent
 gap, not a backlog item: Azure DevOps has no autonomous coding agent to delegate
 to, so there is nothing for the method to call.
```

## Post-merge

Re-vendor into the four services. Each carries the layer at
`apps/backend/runners/github/` and checks it with
`.github/workflows/factory-github-drift.yml`, which runs the hub's
`scripts/check_factory_github_drift.py` against the tree at its pinned
`HUB_SHA` (now `2b8c9b8446f5bedc74081f08b4c3bd145d8891ac` in all four).
RFactory has no copy.

1. In AIFactory, PFactory, TFactory and CFactory, on a branch off `dev`: copy
   `providers/gitlab_provider.py` and `providers/azure_devops_provider.py` byte
   for byte, and set `HUB_SHA` to this merge commit on hub `main`.
2. Verify in each:
   `python <hub>/scripts/check_factory_github_drift.py --canonical <hub>/shared/factory-github --service apps/backend/runners/github`
   → no drift, and the repo's provider tests pass.
3. The behaviour is live in a service only after its next release and deploy.
   Each service PR names it for the release notes, with the points below.
4. Before deploying AIFactory, TFactory and PFactory: auto-fix starts a run for
   every new matching issue, with no cap in that loop. GitLab projects with a
   label filter may now match old issues (up to 100 a poll), and Azure DevOps
   projects get older open items once finished ones are excluded. For each such
   project with auto-fix on, count the newly matching issues or pause auto-fix.
5. Before deploying CFactory, tell its users: a GitLab import can now create up
   to `import_max` cards (default 1000; 100 before), closed issues in `done` on
   an incremental pass. Cards the factory never touched, for finished Azure
   DevOps items, move from `backlog` to `done`.

## Tests

Trial on a copy of 1e088147: new file on old code 23 failed, 7 passed; with the
change, the step 2 command gives 307 passed. With the two providers copied into
`origin/dev` of each service, its tests naming these providers passed: AIFactory
44, PFactory 20, TFactory 19, CFactory 305. That service run was made before the
`iid` keying was added; Post-merge step 2 runs them again.

## Rollback

Revert the merge commit. No data or schema changes. A service rolls back by
restoring its previous copy and `HUB_SHA`. Work items already moved to a finished
state stay there, and so do builds and tasks already started, imported cards and
card moves.

## Deviations

None yet.

## Evidence

## Review triage
