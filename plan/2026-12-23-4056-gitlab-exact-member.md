---
status: approved
approved_digest: 50c3b27ad5d61fec
spec_digest: 61b925a6a931f234
issue: 4056
spec: spec/2026-12-23-4056-gitlab-exact-member.md
tiers:
  1: "heavy — changes an access check that will gate approvals; a wrong answer grants rights to the wrong person"
  2: "light — one paragraph of documentation"
reviewers:
  - agy (plan) # heavy step; independent read before approval
  - agy (diff) # every task gets a diff review, by a provider other than the implementer
files:
  - intent/2026-12-23-4056-gitlab-exact-member.md
  - spec/2026-12-23-4056-gitlab-exact-member.md
  - plan/2026-12-23-4056-gitlab-exact-member.md
  - shared/factory-github/providers/gitlab_provider.py
  - tests/test_gitlab_check_permissions.py
  - docs/dev/provider-capability-matrix.md
dependencies: []
---

# Plan: GitLab check_permissions looks up the exact member

Factory hub, branch `fix/4056-gitlab-exact-member` off `origin/main`. The pull
request targets `main`. Both steps are done by the manager session; no coders.

## Decisions carried from the spec

Decided by the manager on the owner's pre-approval of 2026-12-23.

- **Problem.** `check_permissions` takes the first hit of the `members/all?query=` search, so it can answer for another member.
- **Lookup.** `GET /api/v4/users?username=` (exactly one object, integer `id`, username equal ignoring case), then `GET /api/v4/projects/{project}/members/all/{id}` (includes inherited members).
- **Active.** Same `id` and `username`, `state` = `active` (account), `membership_state` absent, null or `active` (Premium), `expires_at` absent, null or an ISO date after today (UTC).
- **Levels.** Integer `access_level`: >=40 `admin`, >=30 `write`, >=10 `read`, else `none`.
- **Failures.** Empty name (no request), non-200, redirect, transport error, bad JSON or wrong shape: `none`. A non-200 (except the member 404) logs a warning with the status; transport and JSON errors log one with the error type only.
- **Unverified.** No live GitLab was contacted; see the spec for what rests on GitLab's docs and source.
- **Not changed.** PFactory's `stage_policy.py`, vendored copies, the other providers, `assign_to_user`.

## Done when

| Outcome | Proven by | When |
|---|---|---|
| O1 only the exact member decides, inherited included | step 1 level and similar-name tests, red before | pre-merge |
| O2 anything unclear is `none` | step 1 `none` tests, red before | pre-merge |
| O3 the guide says so | step 2 paragraph | pre-merge |

## Steps

1. `shared/factory-github/providers/gitlab_provider.py`, replace
   `check_permissions` (lines 791-809) with the method below, import `date` from
   `datetime` on line 13 too, and add
   `tests/test_gitlab_check_permissions.py` as below. Write the test first and
   see it fail (47 failed, 2 passed on 103bf0fb) → verify by
   `pytest tests/test_gitlab_check_permissions.py` → 49 passed.
   Deps: none
   Traps: keep `follow_redirects=False` in `_client()`. The ruff and mypy
   ratchet covers `scripts/` and `tests/` only, so it checks the new test file
   (no `type: ignore` there: CI cannot resolve `providers`, and an unused ignore
   fails) and not the provider. The provider file is not `ruff format` clean
   already: do not reformat it. The test file must be. Do not commit
   `graphify-out/`.
   Skills: none

   The method:

   ```python
       async def check_permissions(self, username: str) -> str:  # noqa: PLR0911, PLR0912 - explicit security gates
           """Evaluate a user's access level in GitLab (admin, write, read, none).

           Only the member whose username is exactly `username` (ignoring case)
           counts, inherited members included. Anything unclear is `none`.
           """
           if not username:
               return "none"
           try:
               async with self._client() as client:
                   # `username=` is GitLab's exact lookup; the member list's
                   # `query=` is a search whose first hit may be somebody else.
                   resp = await client.get("/api/v4/users", params={"username": username})
                   if resp.status_code != httpx.codes.OK:
                       logger.warning("GitLab user lookup: HTTP %s", resp.status_code)
                   users = resp.json() if resp.status_code == httpx.codes.OK else None
                   if not isinstance(users, list) or len(users) != 1:
                       return "none"
                   user = users[0]
                   if not isinstance(user, dict) or type(user.get("id")) is not int:
                       return "none"
                   name = user.get("username")
                   if not isinstance(name, str) or name.lower() != username.lower():
                       return "none"
                   resp = await client.get(
                       f"/api/v4/projects/{self._project_id}/members/all/{user['id']}"
                   )
                   # 404 is the ordinary "not a member" answer.
                   if resp.status_code not in (httpx.codes.OK, httpx.codes.NOT_FOUND):
                       logger.warning("GitLab member lookup: HTTP %s", resp.status_code)
                   member = resp.json() if resp.status_code == httpx.codes.OK else None
           except (httpx.HTTPError, ValueError) as exc:
               logger.warning("GitLab permission lookup failed: %s", type(exc).__name__)
               return "none"
           if not isinstance(member, dict) or type(member.get("id")) is not int:
               return "none"
           if (member["id"], member.get("username")) != (user["id"], name):
               return "none"
           # `state` is the account; `membership_state` (Premium) can be "awaiting".
           if member.get("state") != "active" or member.get("membership_state") not in (
               None,
               "active",
           ):
               return "none"
           # An expired membership can stay listed until GitLab's daily cleanup.
           expires_at = member.get("expires_at")
           try:
               expired = expires_at is not None and (
                   date.fromisoformat(expires_at) <= datetime.now(UTC).date()
               )
           except (TypeError, ValueError):
               expired = True
           if expired:
               return "none"
           access_level = member.get("access_level")
           if type(access_level) is not int:
               return "none"
           # GitLab Access levels: Guest=10, Reporter=20, Developer=30, Maintainer=40, Owner=50
           if access_level >= 40:
               return "admin"
           if access_level >= 30:
               return "write"
           if access_level >= 10:
               return "read"
           return "none"
   ```

   The test file:

   ```python
   """GitLabProvider.check_permissions reads the exact member only (Factory#4056)."""

   from __future__ import annotations

   import asyncio
   from datetime import UTC, datetime
   from typing import Any

   import httpx
   import pytest

   # tests/conftest.py puts shared/factory-github on sys.path.
   from providers.gitlab_provider import GitLabProvider

   MEMBERS = "/api/v4/projects/group%2Frepo/members/all"
   ALICE = {"id": 7, "username": "Alice"}
   MEMBER = {"id": 7, "username": "Alice", "state": "active", "access_level": 30}


   def _ask(users: Any, member: Any = MEMBER, username: str = "alice") -> str:
       """Run the check against canned answers. A dict/list is a 200 JSON body."""

       def reply(answer: Any) -> httpx.Response:
           if isinstance(answer, Exception):
               raise answer
           if isinstance(answer, httpx.Response):
               return answer
           return httpx.Response(200, json=answer)

       def handler(request: httpx.Request) -> httpx.Response:
           path = request.url.raw_path.decode().split("?")[0]
           if path == "/api/v4/users":
               assert request.url.params["username"] == username
               return reply(users)
           if path == f"{MEMBERS}/7":
               return reply(member)
           # The member search the old code used: a similar name comes first.
           assert path == MEMBERS, path
           return httpx.Response(200, json=[{"id": 1, "username": "alice-admin", "access_level": 50}])

       provider = GitLabProvider(_repo="group/repo", _token="glpat-fake")  # noqa: S106
       provider._client = lambda: httpx.AsyncClient(
           base_url="https://gitlab.example", transport=httpx.MockTransport(handler)
       )
       result: str = asyncio.run(provider.check_permissions(username))
       return result


   @pytest.mark.parametrize(
       ("level", "expected"),
       [(50, "admin"), (40, "admin"), (30, "write"), (20, "read"), (10, "read"), (5, "none")],
   )
   def test_the_exact_member_decides_ignoring_case(level: int, expected: str) -> None:
       assert _ask([ALICE], {**MEMBER, "access_level": level}) == expected


   @pytest.mark.parametrize(
       "extra",
       [
           {"expires_at": "2999-01-01", "membership_state": "active"},
           {"expires_at": None, "membership_state": None},  # GitLab's "not set"
       ],
   )
   def test_a_current_membership_keeps_access(extra: dict[str, Any]) -> None:
       assert _ask([ALICE], {**MEMBER, **extra}) == "write"


   def test_a_name_that_is_not_text_never_matches() -> None:
       assert _ask([{"id": 7, "username": None}], username="none") == "none"


   @pytest.mark.parametrize(
       "users",
       [
           [],
           [{"id": 1, "username": "alice-admin"}],
           [ALICE, ALICE],
           [{"username": "alice"}],
           [{"id": "7/../1", "username": "alice"}],
           [{"id": True, "username": "alice"}],
           ["alice"],
           {"message": "nope"},
           httpx.Response(403),
           httpx.Response(403, json=[ALICE]),  # the status decides, not the body
           httpx.Response(500),
           httpx.Response(302, headers={"location": "https://elsewhere.example"}),
           httpx.Response(200, text="<html>"),
           httpx.ConnectError("down"),
       ],
   )
   def test_no_single_exact_user_is_none(users: Any) -> None:
       assert _ask(users) == "none"


   @pytest.mark.parametrize(
       "member",
       [
           {**MEMBER, "state": "blocked"},
           {**MEMBER, "state": "deactivated"},
           {k: v for k, v in MEMBER.items() if k != "state"},
           {**MEMBER, "membership_state": "awaiting"},
           {**MEMBER, "expires_at": "2000-01-01"},
           {**MEMBER, "expires_at": datetime.now(UTC).date().isoformat()},
           {**MEMBER, "expires_at": "never"},
           {**MEMBER, "expires_at": 0},
           {**MEMBER, "id": 1},
           {**MEMBER, "id": 7.0},
           {**MEMBER, "username": "alice-admin"},
           {**MEMBER, "access_level": True},
           {**MEMBER, "access_level": "50"},
           {k: v for k, v in MEMBER.items() if k != "access_level"},
           [MEMBER],
           httpx.Response(404),
           httpx.Response(404, json=MEMBER),
           httpx.Response(500),
           httpx.Response(200, text="<html>"),
           httpx.ReadTimeout("slow"),
       ],
   )
   def test_a_member_that_is_not_plainly_active_is_none(member: Any) -> None:
       assert _ask([ALICE], member) == "none"


   @pytest.mark.parametrize(
       ("users", "member", "logged"),
       [
           (httpx.Response(401), MEMBER, "HTTP 401"),
           ([ALICE], httpx.Response(429), "HTTP 429"),
           (httpx.ConnectError("down"), MEMBER, "ConnectError"),
           ([ALICE], httpx.Response(200, text="<html>"), "JSONDecodeError"),
           ([ALICE], httpx.Response(404), ""),
       ],
   )
   def test_a_failed_request_is_logged_but_not_a_missing_member(
       users: Any, member: Any, logged: str, caplog: pytest.LogCaptureFixture
   ) -> None:
       assert _ask(users, member) == "none"
       assert (logged in caplog.text) if logged else not caplog.text


   def test_an_empty_name_sends_no_request() -> None:
       provider = GitLabProvider(_repo="group/repo")
       provider._client = None  # any request would fail
       assert asyncio.run(provider.check_permissions("")) == "none"
   ```

2. `docs/dev/provider-capability-matrix.md`, under "The reductions, in full",
   before the `assign_to_user` on Azure DevOps paragraph, add the paragraph
   below → verify by `grep -c "Factory#4056" docs/dev/provider-capability-matrix.md` → 1.
   Deps: 1
   Traps: the matrix table itself is asserted by CFactory's tests; leave it.
   Skills: none

   ```markdown
   **`check_permissions` on GitLab counts the exact member only.** It looks the
   username up exactly (ignoring case) and reads that user's membership, inherited
   ones included. No exact match, an inactive account, a pending or expired
   membership, an empty name or a failed request is `none` (Factory#4056). A
   product has this behaviour once it has re-vendored `shared/factory-github`.
   ```

## Post-merge

1. Re-vendor `shared/factory-github/providers/gitlab_provider.py` into
   `apps/backend/runners/github/providers/` of PFactory, AIFactory, TFactory and
   CFactory, each by its own pull request. Each also sets `HUB_SHA` in its
   `.github/workflows/factory-github-drift.yml` to the merged hub commit, or
   that gate fails, and copies any other canonical file changed since the old
   pin (`a1a7707a`; none as of 103bf0fb).

## Tests

`pytest tests/test_gitlab_check_permissions.py tests/test_provider_comments.py tests/test_provider_redirect_posture.py tests/test_provider_credential_repr.py tests/test_provider_protocol_split.py tests/test_bitbucket_provider.py`
→ 162 passed (trial copy).

`tests/test_issue_reopen.py` needs `pytest-asyncio`; CI runs it with the rest
of `tests/`.

CI must also be green on: the ruff and mypy ratchet and `ruff format --check
scripts/ tests/` (`code-quality.yml`), `pytest tests/` (`contracts.yml`), and
the artifact approval gate (`artifact-gate.yml`).

## Rollback

Revert the pull request. No data or configuration changes.

## Deviations

## Evidence

- 1 red: `pytest tests/test_gitlab_check_permissions.py` with the code of origin/main → 47 failed, 2 passed
- 1: `pytest tests/test_gitlab_check_permissions.py` and the related provider tests → 162 passed
- 1: `pytest tests` → 1775 passed, 60 failed; the same 60 fail on origin/main, because pytest-asyncio is missing locally
- 2: docs/dev/provider-capability-matrix.md
- O1: `pytest tests/test_gitlab_check_permissions.py` → 49 passed
- O2: `pytest tests/test_gitlab_check_permissions.py` → 49 passed
- O3: docs/dev/provider-capability-matrix.md

## Review triage

- agy-plan r1: 3 findings
- agy-plan r1 F1 [blocker] blocker plan/2026-12-23-4056-gitlab-exact-member.md:49,101: Step 1 instructs replacing only lines 791-813 (`check_permissions`), but the proposed method calls `date.fromi => fixed (6ff1ef1e41)
- agy-plan r1 F2 medium plan/2026-12-23-4056-gitlab-exact-member.md:85: `str(user.get("username", "")).lower() != username.lower()` stringifies non-string JSON values, so a malformed resp => fixed (6ff1ef1e41)
- agy-plan r1 F3 low plan/2026-12-23-4056-gitlab-exact-member.md:94,106,184-219: Minor guard and test-coverage gaps: => fixed (6ff1ef1e41)
- agy-plan r2: 1 finding
- agy-plan r2 F1 low plan/2026-12-23-4056-gitlab-exact-member.md:49: Step 1 says to replace `check_permissions (lines 791-813)`, but in `shared/factory-github/providers/gitlab_provider.py => fixed (5c3eb42879)
- agy-diff r1: 1 finding
- agy-diff r1 F1 Two level cases also pass on the old code => rejected: they pin the level mapping, and the plan names them (47 failed, 2 passed)
