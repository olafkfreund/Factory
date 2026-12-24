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
