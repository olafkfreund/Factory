---
status: approved
approved_digest: c89c9130da3c0d1b
intent_digest: 6efbe8a351d2d2d9
issue: 4070
intent: intent/2026-12-25-4070-gitlab-mr-comment-update.md
---

# Spec: update_pr_comment on the shared GitLab provider

## Design

Add `async def update_pr_comment(self, pr_number: int, comment_id: int | str,
body: str) -> None` to `GitLabProvider`, before `fetch_comments`.

- Both numbers go through `as_issue_int` before the client is opened.
- One `PUT /api/v4/projects/<project>/merge_requests/<iid>/notes/<note>` with
  `{"body": body}`, then `raise_for_status()`.
- `_client()` is used as it is, so redirects stay refused.

`docs/dev/provider-capability-matrix.md` gets one paragraph. The repo keeps no
changelog for this layer.

Decided by the manager on the owner's pre-approval of 2026-12-23.

## Alternatives rejected

- A method in the protocol and in every provider: no caller needs it.
- Reuse of `add_comment`'s merge-request-then-issue fallback: it could change
  an issue's note with the same number.
- Return value or `bool`: the issue asks that a failed call raises.

## Risks

- A wrong note number changes another note of the same merge request. The
  caller picks the note (TFactory#1953 checks marker and author).
- A redirect answer also raises, because `raise_for_status()` refuses any
  status that is not 2xx.
- No host is changed by the merge. A service gets the method when it takes the
  copy.

## Verification

- O1: stand-in server test, one `PUT` to the merge request note address that
  sends the new text.
- O2: the same test with a 403 answer expects `httpx.HTTPStatusError`.
- O3: the same test with `""`, `"7/../../8"` and merge request `"42/../1"`
  expects `ValueError` and no request.
- O4: the paragraph is in the matrix.
