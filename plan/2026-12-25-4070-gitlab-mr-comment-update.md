---
status: approved
approved_digest: 2503e3d92a58fb5b
spec_digest: c89c9130da3c0d1b
issue: 4070
spec: spec/2026-12-25-4070-gitlab-mr-comment-update.md
tiers:
  1: "standard - local new method with a regression check"
  2: "light - one paragraph of documentation"
reviewers:
  - agy (plan) # independent read before approval
  - agy (diff) # every task gets a diff review, by a provider other than the implementer
files:
  - intent/2026-12-25-4070-gitlab-mr-comment-update.md
  - spec/2026-12-25-4070-gitlab-mr-comment-update.md
  - plan/2026-12-25-4070-gitlab-mr-comment-update.md
  - shared/factory-github/providers/gitlab_provider.py
  - tests/test_provider_comments.py
  - docs/dev/provider-capability-matrix.md
dependencies: []
---

# Plan: update_pr_comment on the shared GitLab provider

Factory hub, this task's branch off `origin/main`. The pull request targets
`main`. All steps are done by the manager session; no coders. #4068 merges first.

## Decisions carried from the spec

Decided by the manager on the owner's pre-approval of 2026-12-23.

- `GitLabProvider.update_pr_comment(pr_number, comment_id, body) -> None`.
  Not in the protocol, no other provider.
- Both numbers pass `as_issue_int` before any request.
- One `PUT` on the merge request note address only; no issue fallback.
- A non-2xx answer raises `httpx.HTTPStatusError`.
- Guide: one paragraph in the capability matrix. No changelog for this layer.

## Done when

| Outcome | Proven by | When |
|---|---|---|
| O1 one call rewrites one merge request note | step 1 test, 200 case, red before | pre-merge |
| O2 a refused change raises | step 1 test, 403 case, red before | pre-merge |
| O3 a bad number sends nothing | step 1 test, three bad number cases, red before | pre-merge |
| O4 the guide says so | step 2 paragraph | pre-merge |

## Steps

1. `tests/test_provider_comments.py` and
   `shared/factory-github/providers/gitlab_provider.py`. Apply the test hunks
   below first and see the five cases fail, then the provider hunk → verify by
   `pytest tests/test_provider_comments.py` → all pass.
   Deps: none
   Traps: do not `ruff format` the provider file (not clean already); the test
   file must stay clean. jscpd allows 31 duplicated blocks and main is at 31:
   no copied import block in tests.
   Skills: none
2. `docs/dev/provider-capability-matrix.md`: add the paragraph below, before
   "`assign_to_user` on Azure DevOps raises" → verify by reading the diff.
   Deps: 1
   Traps: none
   Skills: none

The tried diff (`git apply` at the repo root):

```diff
diff --git a/docs/dev/provider-capability-matrix.md b/docs/dev/provider-capability-matrix.md
index c6da8af..d65a403 100644
--- a/docs/dev/provider-capability-matrix.md
+++ b/docs/dev/provider-capability-matrix.md
@@ -104,6 +104,11 @@ state of its own type, and returns `False` when the type has none. `reopen_issue
 is not supported on Azure DevOps. A product has this behaviour once it has
 re-vendored `shared/factory-github`.
 
+**Changing a merge request comment.** Only the GitLab provider has
+`update_pr_comment`. It rewrites one note of a merge request, never of an issue
+with the same number, and raises when GitLab refuses. A product has it once it
+has re-vendored `shared/factory-github`.
+
 **`assign_to_user` on Azure DevOps raises `NotImplementedError`.** A permanent
 gap, not a backlog item: Azure DevOps has no autonomous coding agent to delegate
 to, so there is nothing for the method to call.
diff --git a/shared/factory-github/providers/gitlab_provider.py b/shared/factory-github/providers/gitlab_provider.py
index d306714..cf67dd7 100644
--- a/shared/factory-github/providers/gitlab_provider.py
+++ b/shared/factory-github/providers/gitlab_provider.py
@@ -482,6 +482,19 @@ class GitLabProvider(FanoutCommentsMixin):
             issue_resp.raise_for_status()
             return issue_resp.json()["id"]
 
+    async def update_pr_comment(
+        self, pr_number: int, comment_id: int | str, body: str
+    ) -> None:
+        """Rewrite one note of a merge request; an issue's notes are not reachable."""
+        iid = as_issue_int(pr_number, "GitLab")
+        note_id = as_issue_int(comment_id, "GitLab")  # nothing else in the path
+        async with self._client() as client:
+            resp = await client.put(
+                f"/api/v4/projects/{self._project_id}/merge_requests/{iid}/notes/{note_id}",
+                json={"body": body},
+            )
+            resp.raise_for_status()
+
     async def fetch_comments(
         self, issue_number: IssueRef, since: datetime | None = None
     ) -> list[IssueComment]:
diff --git a/tests/test_provider_comments.py b/tests/test_provider_comments.py
index 2fe113f..d46e52e 100644
--- a/tests/test_provider_comments.py
+++ b/tests/test_provider_comments.py
@@ -32,6 +32,7 @@ runs on the same bare ``pytest + httpx`` install the contracts workflow uses.
 from __future__ import annotations
 
 import asyncio
+import json
 import sys
 from datetime import UTC, datetime
 from pathlib import Path
@@ -43,6 +44,7 @@ import pytest
 _REPO_ROOT = Path(__file__).resolve().parents[1]
 
 pytest.importorskip("httpx", reason="provider modules import httpx at module scope")
+import httpx  # noqa: E402
 
 # The canonical tree lives under a hyphenated directory, so it cannot be a
 # package path: it is imported via sys.path, exactly as the credential-repr
@@ -587,3 +589,40 @@ def test_http_github_provider_leaves_pr_comments_to_the_gh_provider() -> None:
     provider = HttpGitHubProvider(_repo="owner/repo", _token="t")  # noqa: S106
     with pytest.raises(NotImplementedError, match="fetch_pr_comments"):
         asyncio.run(provider.fetch_pr_comments(1))
+
+
+@pytest.mark.parametrize(
+    ("pr_number", "comment_id", "status"),
+    [(42, "7", 200), (42, "7", 403), (42, "", 200), (42, "7/../../8", 200), ("42/../1", "7", 200)],
+)
+def test_gitlab_update_pr_comment_rewrites_one_merge_request_note(
+    monkeypatch: pytest.MonkeyPatch, pr_number: int | str, comment_id: str, status: int
+) -> None:
+    seen: list[tuple[str, bytes, Any]] = []
+
+    def handle(request: httpx.Request) -> httpx.Response:
+        sent = json.loads(request.content)
+        seen.append((request.method, request.url.raw_path, sent))
+        return httpx.Response(status, json={})
+
+    provider = GitLabProvider(_repo="group/repo", _token="glpat-fake")  # noqa: S106
+    monkeypatch.setattr(
+        provider,
+        "_client",
+        lambda: httpx.AsyncClient(
+            base_url="https://gitlab.com", transport=httpx.MockTransport(handle)
+        ),
+    )
+    update = provider.update_pr_comment(pr_number, comment_id, "new")
+    if (pr_number, comment_id) != (42, "7"):
+        with pytest.raises(ValueError, match="not numeric"):
+            asyncio.run(update)
+        assert not seen
+        return
+    if status == 200:
+        asyncio.run(update)
+    else:
+        with pytest.raises(httpx.HTTPStatusError):
+            asyncio.run(update)
+    path = b"/api/v4/projects/group%2Frepo/merge_requests/42/notes/7"
+    assert seen == [("PUT", path, {"body": "new"})]
```

## Post-merge

1. AIFactory, PFactory, TFactory and CFactory each copy
   `providers/gitlab_provider.py` byte for byte and set `HUB_SHA` to the merge
   commit, together with the #4068 change. Each also copies every other
   canonical file that differs at the new `HUB_SHA`, or its drift check fails.
   Today AIFactory is still pinned at `2b8c9b84`, so it also needs
   `providers/azure_devops_provider.py` (#4062), unless it has taken it by then.

## Tests

- `pytest tests/test_provider_comments.py` → all pass.
- `pytest tests/test_*provider*.py tests/test_gitlab*.py tests/test_issue_reopen.py`
  → all pass.
- `ruff format --check scripts tests` → clean.
- `mypy --strict` on `tests/test_provider_comments.py` → no more errors than on
  `origin/main` (the blocking ratchet in `code-quality.yml`).
- `npx jscpd@4 --config .jscpd.json .` → at most 31. The trial copy gives 30:
  the new method sits inside one duplicated block (with
  `azure_devops_provider.py`) and splits it. `CLONE_BUDGET` stays 31: nothing
  was extracted, and the gate passes with a note that suggests 30. Count again
  after #4068 merges.

## Rollback

Revert the merge commit. A service that already took the copy sets `HUB_SHA`
back and copies the file again.

## Deviations

None yet.

## Evidence

- 1 red: `pytest tests/test_provider_comments.py -k update_pr_comment` with main's code → 5 failed
- 1: `pytest` over the provider tests → 283 passed
- 1: `ruff format --check scripts tests` → clean
- 1: `npx jscpd@4` → 30 clones, limit 31
- 2: ef5fe84c
- O1: `pytest tests/test_provider_comments.py` → 34 passed
- O2: `pytest tests/test_provider_comments.py` → 34 passed
- O3: `pytest tests/test_provider_comments.py` → 34 passed
- O4: docs/dev/provider-capability-matrix.md

## Review triage

- agy-plan r1: 1 finding
- agy-plan r1 F1 the refused case does not check that only the merge request was called => fixed (tests/test_provider_comments.py)
- agy-diff r1: 2 findings
- agy-diff r1 F1 [blocker] the last assertion of the new test is missing => fixed (tests/test_provider_comments.py)
- agy-diff r1 F2 the evidence of O4 names a test and not the guide => fixed (docs/dev/provider-capability-matrix.md)
