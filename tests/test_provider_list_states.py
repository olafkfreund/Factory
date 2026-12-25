"""GitLab list filtering/paging and Azure DevOps finished states (Factory#4062).

Mock transports only: no request leaves the process.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import httpx
import pytest
from providers.azure_devops_provider import AzureDevOpsProvider
from providers.gitlab_provider import GitLabProvider
from providers.protocol import IssueFilters, PRFilters

# --- GitLab ------------------------------------------------------------------


def _gitlab(rows: list[dict[str, Any]]) -> tuple[GitLabProvider, list[httpx.Request]]:
    """A project list endpoint that filters and pages the way GitLab does."""
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        query = request.url.params
        match = rows
        if "labels" in query:
            wanted = set(query["labels"].split(","))
            match = [r for r in match if wanted <= set(r["labels"])]
        for name in ("source_branch", "target_branch"):
            if name in query:
                match = [r for r in match if r.get(name) == query[name]]
        size = min(int(query.get("per_page", 20)), 100)
        page = int(query.get("page", 1))
        more = page * size < len(match)
        return httpx.Response(
            200,
            json=match[(page - 1) * size : page * size],
            headers={"x-next-page": str(page + 1) if more else ""},
        )

    provider = GitLabProvider(_repo="group/repo", _token="glpat-fake")  # noqa: S106
    provider._client = lambda: httpx.AsyncClient(
        transport=httpx.MockTransport(handle), base_url="https://gitlab.invalid"
    )
    return provider, seen


def _issues(count: int, labelled: tuple[int, ...] = ()) -> list[dict[str, Any]]:
    return [
        {
            "iid": i,
            "title": f"t{i}",
            "state": "opened",
            "labels": ["fix", "p1"] if i in labelled else [],
        }
        for i in range(1, count + 1)
    ]


def test_gitlab_finds_a_label_beyond_the_first_page() -> None:
    provider, seen = _gitlab(_issues(200, labelled=(150,)))
    found = asyncio.run(provider.fetch_issues(IssueFilters(labels=["fix", "p1"])))
    assert [i.number for i in found] == ["150"]
    assert seen[0].url.params["labels"] == "fix,p1"


def test_gitlab_pages_up_to_the_limit_and_logs_the_cut(caplog: pytest.LogCaptureFixture) -> None:
    provider, seen = _gitlab(_issues(350))
    with caplog.at_level(logging.WARNING):
        found = asyncio.run(provider.fetch_issues(IssueFilters(limit=200)))
    assert [i.number for i in found] == [str(n) for n in range(1, 201)]
    assert len(seen) == 3
    assert "cut at limit=200" in caplog.text


@pytest.mark.parametrize("count", [150, 200])
def test_gitlab_says_nothing_when_all_fit(count: int, caplog: pytest.LogCaptureFixture) -> None:
    provider, seen = _gitlab(_issues(count))
    with caplog.at_level(logging.WARNING):
        found = asyncio.run(provider.fetch_issues(IssueFilters(limit=200)))
    assert len(found) == count
    assert len(seen) == 2
    assert "cut at limit" not in caplog.text


def test_gitlab_drops_a_row_repeated_across_pages() -> None:
    rows = _issues(150)
    rows.insert(100, rows[99])  # a new item shifted the offset between requests
    provider, _ = _gitlab(rows)
    found = asyncio.run(provider.fetch_issues(IssueFilters(limit=200)))
    assert [i.number for i in found] == [str(n) for n in range(1, 151)]


def test_gitlab_merge_requests_are_filtered_by_the_server() -> None:
    rows = [
        {"iid": i, "labels": [], "source_branch": f"b{i}", "target_branch": "main"}
        for i in range(1, 201)
    ]
    rows[149]["labels"] = ["fix"]
    provider, seen = _gitlab(rows)

    async def fetch_pr(number: int) -> int:
        return number

    provider.fetch_pr = fetch_pr
    found = asyncio.run(
        provider.fetch_prs(PRFilters(labels=["fix"], base_branch="main", head_branch="b150"))
    )
    assert found == [150]
    assert seen[0].url.params["labels"] == "fix"
    assert seen[0].url.params["source_branch"] == "b150"
    assert seen[0].url.params["target_branch"] == "main"


@pytest.mark.parametrize("rows", [[], _issues(100)], ids=["empty", "repeating"])
def test_gitlab_stops_when_a_next_page_brings_nothing_new(rows: list[dict[str, Any]]) -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        assert len(seen) < 10, "paging does not end"
        return httpx.Response(200, json=rows, headers={"x-next-page": "2"})

    provider, _ = _gitlab([])
    provider._client = lambda: httpx.AsyncClient(
        transport=httpx.MockTransport(handle), base_url="https://gitlab.invalid"
    )
    found = asyncio.run(provider.fetch_issues(IssueFilters(limit=200)))
    assert len(found) == len(rows)
    assert len(seen) == (2 if rows else 1)


@pytest.mark.parametrize("limit", [0, -1])
def test_gitlab_limit_below_one_reads_nothing(limit: int) -> None:
    provider, seen = _gitlab(_issues(3))
    assert asyncio.run(provider.fetch_issues(IssueFilters(limit=limit))) == []
    assert seen == []


# --- Azure DevOps ------------------------------------------------------------


def _type(name: str, **states: str) -> dict[str, Any]:
    return {"name": name, "states": [{"name": n, "category": c} for n, c in states.items()]}


BASIC = [_type("Issue", **{"To Do": "Proposed", "Doing": "InProgress", "Done": "Completed"})]
AGILE = [_type("Issue", Active="InProgress", Closed="Completed", Removed="Removed")]
# A custom process: "Done" is open work on a Review, finished on a Ticket.
CUSTOM = [
    _type("Ticket", New="Proposed", Done="Completed", Shipped="Completed"),
    _type("Review", Done="InProgress", **{"Signed Off": "Completed"}),
    _type("O'Brien", Odd="InProgress", Removed="Removed"),
]
# Removed is listed first: close must still pick the Completed state.
REMOVED_FIRST = [_type("Issue", Removed="Removed", Active="InProgress", Shipped="Completed")]


def _azure(
    types: list[dict[str, Any]] | None,
    state: str = "Done",
    wi_type: str = "Issue",
    lookup_status: int = 200,
) -> tuple[AzureDevOpsProvider, list[httpx.Request]]:
    seen: list[httpx.Request] = []
    item = {"id": 7, "fields": {"System.State": state, "System.WorkItemType": wi_type}}

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        path = request.url.path
        if path.endswith("/_apis/wit/workitemtypes"):
            return httpx.Response(lookup_status, json={"value": types})
        if path.endswith("/_apis/wit/wiql"):
            return httpx.Response(200, json={"workItems": [{"id": 7}]})
        return httpx.Response(200, json=item)

    def client() -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(handle))

    provider = AzureDevOpsProvider(
        _repo="repo", _pat="azdo-fake", _organization="org", _project="proj"
    )
    provider._client = client
    provider._patch_client = client
    return provider, seen


def _wiql(seen: list[httpx.Request]) -> str:
    query: str = next(
        json.loads(r.content)["query"] for r in seen if r.url.path.endswith("wiql")
    )
    return query


def _patched(seen: list[httpx.Request]) -> list[str]:
    return [json.loads(r.content)[0]["value"] for r in seen if r.method == "PATCH"]


@pytest.mark.parametrize(
    ("types", "state", "wi_type", "expected"),
    [
        (BASIC, "Done", "Issue", "closed"),
        (BASIC, "Doing", "Issue", "open"),
        (AGILE, "Closed", "Issue", "closed"),
        (AGILE, "Removed", "Issue", "closed"),
        (CUSTOM, "Done", "Review", "open"),
        (CUSTOM, "Signed Off", "Review", "closed"),
    ],
)
def test_azure_state_follows_the_category(
    types: list[dict[str, Any]], state: str, wi_type: str, expected: str
) -> None:
    provider, _ = _azure(types, state, wi_type)
    assert asyncio.run(provider.fetch_issue(7)).state == expected


def test_azure_open_query_excludes_each_types_finished_states() -> None:
    provider, seen = _azure(CUSTOM, "New", "Ticket")
    asyncio.run(provider.fetch_issues(IssueFilters(state="open")))
    query = _wiql(seen)
    assert (
        "AND ([System.WorkItemType] <> 'Ticket' OR [System.State] NOT IN ('Done', 'Shipped'))"
        in query
    )
    assert (
        "AND ([System.WorkItemType] <> 'Review' OR [System.State] NOT IN ('Signed Off'))" in query
    )
    assert "([System.WorkItemType] <> 'O''Brien' OR [System.State] NOT IN ('Removed'))" in query
    assert sum(r.url.path.endswith("workitemtypes") for r in seen) == 1


def test_azure_closed_query_names_each_types_finished_states() -> None:
    provider, seen = _azure(BASIC)
    asyncio.run(provider.fetch_issues(IssueFilters(state="closed")))
    assert "AND (([System.WorkItemType] = 'Issue' AND [System.State] IN ('Done')))" in _wiql(seen)


@pytest.mark.parametrize(
    ("types", "state", "wi_type", "target"),
    [
        (BASIC, "Doing", "Issue", "Done"),
        (AGILE, "Active", "Issue", "Closed"),
        (CUSTOM, "New", "Ticket", "Done"),
        (CUSTOM, "Done", "Review", "Signed Off"),
        (REMOVED_FIRST, "Active", "Issue", "Shipped"),
        # "Closed" wins over another Completed state listed before it.
        (
            [_type("Issue", Active="InProgress", Done="Completed", Closed="Completed")],
            "Active",
            "Issue",
            "Closed",
        ),
    ],
)
def test_azure_close_uses_the_types_completed_state(
    types: list[dict[str, Any]], state: str, wi_type: str, target: str
) -> None:
    provider, seen = _azure(types, state, wi_type)
    assert asyncio.run(provider.close_issue(7)) is True
    assert _patched(seen) == [target]


def test_azure_close_leaves_a_finished_item_alone() -> None:
    provider, seen = _azure(CUSTOM, "Shipped", "Ticket")
    assert asyncio.run(provider.close_issue(7)) is True
    assert _patched(seen) == []


def test_azure_close_without_a_completed_state_returns_false() -> None:
    provider, seen = _azure(CUSTOM, "Odd", "O'Brien")
    assert asyncio.run(provider.close_issue(7)) is False
    assert _patched(seen) == []


@pytest.mark.parametrize(
    ("types", "state", "wi_type", "lookup_status", "closed"),
    [
        (CUSTOM, "Shipped", "Ticket", 200, True),
        (CUSTOM, "Odd", "O'Brien", 200, False),
        (BASIC, "Doing", "Issue", 503, False),
    ],
    ids=["already-finished", "no-completed-state", "failed-lookup"],
)
def test_azure_close_writes_no_comment_when_it_changes_nothing(
    types: list[dict[str, Any]], state: str, wi_type: str, lookup_status: int, closed: bool
) -> None:
    provider, seen = _azure(types, state, wi_type, lookup_status)
    assert asyncio.run(provider.close_issue(7, comment="done")) is closed
    assert {r.method for r in seen} == {"GET"}


def test_azure_close_comments_before_it_writes_the_state() -> None:
    provider, seen = _azure(BASIC, "Doing")
    assert asyncio.run(provider.close_issue(7, comment="done")) is True
    assert [r.method for r in seen if r.method != "GET"] == ["POST", "PATCH"]


@pytest.mark.parametrize("state", ["open", "closed", "all"])
def test_azure_failed_lookup_fails_the_list(state: str) -> None:
    provider, _ = _azure(BASIC, lookup_status=503)
    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(provider.fetch_issues(IssueFilters(state=state)))


def test_azure_create_looks_up_types_before_writing() -> None:
    provider, seen = _azure(BASIC, lookup_status=503)
    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(provider.create_issue("t", "b"))
    assert [r.method for r in seen] == ["GET"]


def test_azure_close_returns_false_when_the_lookup_fails() -> None:
    provider, seen = _azure(BASIC, lookup_status=503)
    assert asyncio.run(provider.close_issue(7)) is False
    assert _patched(seen) == []


@pytest.mark.parametrize("method", ["apply_labels", "remove_labels"])
def test_azure_tags_are_written_without_the_lookup(method: str) -> None:
    provider, seen = _azure(BASIC, lookup_status=503)
    asyncio.run(getattr(provider, method)(7, ["fix"]))
    assert len(_patched(seen)) == 1


def test_azure_no_finished_states_warns_and_lists_nothing_closed(
    caplog: pytest.LogCaptureFixture,
) -> None:
    provider, seen = _azure([])
    with caplog.at_level(logging.WARNING):
        assert asyncio.run(provider.fetch_issues(IssueFilters(state="closed"))) == []
    assert "no finished work item states" in caplog.text
    assert not any(r.url.path.endswith("wiql") for r in seen)


def test_azure_a_null_type_list_counts_as_no_types() -> None:
    provider, _ = _azure(None)
    assert asyncio.run(provider.fetch_issue(7)).state == "open"
