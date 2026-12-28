"""Both GitHub providers list pull requests with their body (Factory#4077)."""

from __future__ import annotations

import asyncio
import json
import time
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from providers.github_provider import GitHubProvider
from providers.http_github_provider import HttpGitHubProvider
from providers.protocol import PRData, PRFilters


def _row(number: int, **changes: Any) -> dict[str, Any]:
    """One row of GitHub's REST list of pull requests."""
    row: dict[str, Any] = {
        "number": number,
        "title": f"PR {number}",
        "body": f"Fixes #{number}",
        "user": {"login": "octocat"},
        "state": "open",
        "merged_at": None,
        "head": {"ref": f"branch-{number}"},
        "base": {"ref": "main"},
        "labels": [{"name": "bug"}],
        "draft": False,
        "html_url": f"https://github.com/o/r/pull/{number}",
        "created_at": "2026-12-01T10:00:00Z",
        "updated_at": "2026-12-02T10:00:00Z",
    }
    return {**row, **changes}


def _http(
    pages: list[list[dict[str, Any]]], filters: PRFilters | None = None
) -> tuple[list[PRData], list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        page = int(request.url.params["page"])
        return httpx.Response(200, json=pages[page - 1] if page <= len(pages) else [])

    provider = HttpGitHubProvider(_repo="o/r", _transport=httpx.MockTransport(handler))
    return asyncio.run(provider.fetch_prs(filters)), seen


def test_gh_provider_asks_for_the_body_and_returns_it() -> None:
    calls: list[list[str]] = []

    async def pr_list(state: str, limit: int, json_fields: list[str]) -> list[dict[str, Any]]:
        assert (state, limit) == ("open", 100)
        calls.append(json_fields)
        row: dict[str, Any] = {"number": 5, "body": "Fixes #9", "isDraft": True}
        return [{key: row[key] for key in row if key in json_fields}]

    provider = GitHubProvider(_repo="o/r", _gh_client=SimpleNamespace(pr_list=pr_list))
    [pr] = asyncio.run(provider.fetch_prs())

    assert {"body", "isDraft"} <= set(calls[0])
    assert (pr.body, pr.is_draft, pr.author) == ("Fixes #9", True, "unknown")


def test_http_returns_every_field_of_a_listed_pull_request() -> None:
    [pr], seen = _http([[_row(7)]])

    assert seen[0].url.path == "/repos/o/r/pulls"
    assert seen[0].url.params["state"] == "open"
    assert (pr.number, pr.title, pr.body, pr.author) == (7, "PR 7", "Fixes #7", "octocat")
    assert (pr.state, pr.source_branch, pr.target_branch) == ("open", "branch-7", "main")
    assert pr.url == "https://github.com/o/r/pull/7"
    assert pr.created_at == datetime(2026, 12, 1, 10, tzinfo=UTC)
    assert pr.updated_at == datetime(2026, 12, 2, 10, tzinfo=UTC)
    assert pr.labels == ["bug"]
    assert pr.provider.value == "github"


def test_http_empty_body_deleted_author_and_draft_read_as_with_gh() -> None:
    [pr], _ = _http([[_row(1, body=None, user=None, draft=True)]])

    assert (pr.body, pr.author, pr.is_draft) == ("", "unknown", True)


@pytest.mark.parametrize(
    ("wanted", "asked", "numbers"),
    [
        ("open", "open", [1, 2, 3]),
        ("closed", "closed", [1, 2, 3]),
        ("merged", "closed", [3]),
        ("all", "all", [1, 2, 3]),
    ],
)
def test_http_state_filter(wanted: str, asked: str, numbers: list[int]) -> None:
    # The server applies open/closed/all; only "merged" is filtered here.
    rows = [
        _row(1),
        _row(2, state="closed"),
        _row(3, state="closed", merged_at="2026-12-03T10:00:00Z"),
    ]
    prs, seen = _http([rows], PRFilters(state=wanted))

    assert seen[0].url.params["state"] == asked
    assert [pr.number for pr in prs] == numbers


def test_http_merged_state_is_named_merged() -> None:
    rows = [_row(3, state="closed", merged_at="2026-12-03T10:00:00Z")]
    [pr], _ = _http([rows], PRFilters(state="all"))

    assert pr.state == "merged"


def test_http_unknown_state_is_refused() -> None:
    with pytest.raises(ValueError, match="draft"):
        _http([[]], PRFilters(state="draft"))


@pytest.mark.parametrize(
    "filters",
    [
        PRFilters(author="app/dependabot"),
        PRFilters(head_branch="wanted"),
        PRFilters(labels=["bug", "urgent"]),
    ],
)
def test_http_filters_apply_before_the_limit(filters: PRFilters) -> None:
    other = [_row(n) for n in range(1, 101)]
    match = _row(
        101,
        user={"login": "dependabot[bot]", "type": "Bot"},
        head={"ref": "wanted"},
        labels=[{"name": "bug"}, {"name": "urgent"}],
    )
    filters.limit = 1

    prs, seen = _http([other, [match]], filters)

    assert [pr.number for pr in prs] == [101]
    assert len(seen) == 2


def test_http_base_branch_is_filtered_by_github() -> None:
    _, seen = _http([[]], PRFilters(base_branch="release"))

    assert seen[0].url.params["base"] == "release"


def test_http_stops_paging_at_the_limit() -> None:
    pages = [[_row(n) for n in range(1, 101)], [_row(n) for n in range(101, 201)]]

    prs, seen = _http(pages, PRFilters(limit=150))

    assert [pr.number for pr in prs] == list(range(1, 151))
    assert [r.url.params["per_page"] for r in seen] == ["100", "100"]


def test_http_since_reads_newest_updated_first_and_stops_at_the_cutoff() -> None:
    page = [_row(n) for n in range(1, 100)]
    page.append(_row(100, updated_at="2026-11-01T00:00:00Z"))

    prs, seen = _http([page, [_row(101)]], PRFilters(since=datetime(2026, 12, 2, 10, tzinfo=UTC)))

    assert (seen[0].url.params["sort"], seen[0].url.params["direction"]) == ("updated", "desc")
    assert len(prs) == 99
    assert len(seen) == 1


@pytest.mark.parametrize("status", [302, 401, 500])
def test_http_a_failed_read_raises(status: int) -> None:
    provider = HttpGitHubProvider(
        _repo="o/r",
        _transport=httpx.MockTransport(lambda _r: httpx.Response(status, json=[])),
    )
    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(provider.fetch_prs())


def test_http_an_answer_that_is_not_a_list_raises() -> None:
    body = json.dumps({"message": "no"}).encode()
    provider = HttpGitHubProvider(
        _repo="o/r",
        _transport=httpx.MockTransport(lambda _r: httpx.Response(200, content=body)),
    )
    with pytest.raises(ValueError, match="not a list"):
        asyncio.run(provider.fetch_prs())


def test_http_a_failure_on_a_later_page_raises() -> None:
    """The first page alone would look like the whole list."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.params["page"] == "1":
            return httpx.Response(200, json=[_row(n) for n in range(100)])
        return httpx.Response(502, json=[])

    provider = HttpGitHubProvider(_repo="o/r", _transport=httpx.MockTransport(handler))
    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(provider.fetch_prs(PRFilters(limit=200)))


def test_http_a_pull_request_that_moves_between_pages_comes_once() -> None:
    page = [_row(n) for n in range(100)]

    prs, _ = _http([page, [_row(99), _row(100)]], PRFilters(limit=200))

    assert [pr.number for pr in prs] == list(range(101))


def test_http_since_without_a_time_zone_is_utc(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TZ", "Asia/Tokyo")
    time.tzset()
    try:
        prs, _ = _http([[_row(1)]], PRFilters(since=datetime(2026, 12, 2, 11)))  # noqa: DTZ001
    finally:
        monkeypatch.undo()
        time.tzset()

    assert prs == []
