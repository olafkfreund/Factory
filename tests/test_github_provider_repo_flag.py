"""GitHubProvider names its repository on every direct gh call (Factory#4027)."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine
from types import SimpleNamespace
from typing import Any

import pytest

# tests/conftest.py puts shared/factory-github on sys.path.
from providers.github_provider import GitHubProvider
from providers.protocol import LabelData

REPO = "acme/widgets"
ISSUE_URL = "https://github.com/acme/widgets/issues/9\n"


class _FakeGh:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    async def run(self, args: list[str]) -> Any:
        self.calls.append(args)
        return SimpleNamespace(stdout=ISSUE_URL if args[:2] == ["issue", "create"] else "[]")


Call = Callable[[GitHubProvider], Coroutine[Any, Any, object]]

CASES: list[tuple[str, Call, list[str]]] = [
    (
        "merge_pr",
        lambda p: p.merge_pr(7, "squash", "Release"),
        ["pr", "merge", "7", "--squash", "--subject", "Release", "--yes"],
    ),
    ("close_pr", lambda p: p.close_pr(7), ["pr", "close", "7"]),
    (
        "enable_auto_merge",
        lambda p: p.enable_auto_merge(7),
        ["pr", "merge", "7", "--auto", "--squash"],
    ),
    (
        "create_issue",
        lambda p: p.create_issue("Title", "Body", ["bug"], ["octocat"]),
        [
            *["issue", "create", "--title", "Title", "--body", "Body"],
            *["--label", "bug", "--assignee", "octocat"],
        ],
    ),
    ("close_issue", lambda p: p.close_issue("7"), ["issue", "close", "7"]),
    (
        "create_label",
        lambda p: p.create_label(LabelData(name="bug", color="ff0000", description="Broken")),
        ["label", "create", "bug", "--color", "ff0000", "--description", "Broken", "--force"],
    ),
    (
        "list_labels",
        lambda p: p.list_labels(),
        ["label", "list", "--json", "name,color,description"],
    ),
]


@pytest.mark.parametrize(("call", "args"), [case[1:] for case in CASES], ids=[c[0] for c in CASES])
def test_direct_gh_call_names_the_provider_repository(
    monkeypatch: pytest.MonkeyPatch, call: Call, args: list[str]
) -> None:
    async def fetched(_self: GitHubProvider, number: str) -> str:
        return number  # create_issue reads the new issue back; that read is not under test

    monkeypatch.setattr(GitHubProvider, "fetch_issue", fetched)
    gh = _FakeGh()
    asyncio.run(call(GitHubProvider(_repo=REPO, _gh_client=gh)))
    assert gh.calls == [[*args, "-R", REPO]]
