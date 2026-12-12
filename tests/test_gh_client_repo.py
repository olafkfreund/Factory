"""Guard: every GHClient helper acts on the repository the client was given.

Factory#4029. ``GHClient`` takes ``repo`` and adds ``-R`` to its ``gh pr``
helpers, but five ``gh issue`` helpers skipped the flag and six ``gh api``
helpers used the ``{owner}/{repo}`` placeholder. gh fills both from the working
directory's remote, so a comment, a label or an assignee could land on another
repository. The assertions are on the exact arguments handed to gh.

No pytest-asyncio: coroutines run with ``asyncio.run``, as in
``test_provider_comments.py``.
"""

from __future__ import annotations

import asyncio
import sys
from collections.abc import Callable, Coroutine
from pathlib import Path
from typing import Any

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[1]
# The canonical tree lives under a hyphenated directory, so it is imported via
# sys.path, as the other provider guards do.
sys.path.insert(0, str(_REPO_ROOT / "shared" / "factory-github"))
from gh_client import GHClient, GHCommandResult  # type: ignore[import-not-found]  # noqa: E402

_SINCE = "2026-01-01T00:00:00Z"
_GET = ["api", "--method", "GET"]


class _Recorder(GHClient):  # type: ignore[misc]
    """A client that records what it would run instead of starting gh."""

    def __init__(self, project_dir: Path, repo: str | None, stdout: str) -> None:
        super().__init__(project_dir=project_dir, enable_rate_limiting=False, repo=repo)
        self.calls: list[list[str]] = []
        self._stdout = stdout

    async def run(self, args: list[str], **_options: Any) -> GHCommandResult:
        self.calls.append(list(args))
        return GHCommandResult(
            stdout=self._stdout,
            stderr="",
            returncode=0,
            command=["gh", *args],
            attempts=1,
            total_time=0.0,
        )


_Call = Callable[[GHClient], Coroutine[Any, Any, Any]]

# (id, call, canned stdout, the gh arguments with "{R}" for the repository part,
#  whether the helper takes -R)
_HELPERS: list[tuple[str, _Call, str, list[list[str]], bool]] = [
    (
        "issue_list",
        lambda c: c.issue_list(state="open", limit=5, json_fields=["number"]),
        "[]",
        [["issue", "list", "--state", "open", "--limit", "5", "--json", "number"]],
        True,
    ),
    (
        "issue_get",
        lambda c: c.issue_get(7, json_fields=["number"]),
        "{}",
        [["issue", "view", "7", "--json", "number"]],
        True,
    ),
    (
        "issue_comment",
        lambda c: c.issue_comment(7, "hi"),
        "",
        [["issue", "comment", "7", "--body", "hi"]],
        True,
    ),
    (
        "issue_add_labels",
        lambda c: c.issue_add_labels(7, ["a", "b"]),
        "",
        [["issue", "edit", "7", "--add-label", "a,b"]],
        True,
    ),
    (
        "issue_remove_labels",
        lambda c: c.issue_remove_labels(7, ["a"]),
        "",
        [["issue", "edit", "7", "--remove-label", "a"]],
        True,
    ),
    (
        "pr_assign",
        lambda c: c.pr_assign(7, ["u1", "u2"]),
        "",
        [["api", "/repos/{R}/issues/7/assignees", "-X", "POST", "-f", "assignees=u1,u2"]],
        False,
    ),
    (
        "compare_commits",
        lambda c: c.compare_commits("aaa", "bbb"),
        "{}",
        [["api", "repos/{R}/compare/aaa...bbb"]],
        False,
    ),
    (
        "get_comments_since",
        lambda c: c.get_comments_since(7, _SINCE),
        "[]",
        [
            [*_GET, f"repos/{{R}}/pulls/7/comments?since={_SINCE}"],
            [*_GET, f"repos/{{R}}/issues/7/comments?since={_SINCE}"],
        ],
        False,
    ),
    (
        "get_reviews_since",
        lambda c: c.get_reviews_since(7, _SINCE),
        "[]",
        [[*_GET, "repos/{R}/pulls/7/reviews"]],
        False,
    ),
    (
        "get_pr_files",
        lambda c: c.get_pr_files(7),
        "[]",
        [[*_GET, "repos/{R}/pulls/7/files?page=1&per_page=100"]],
        False,
    ),
    (
        "get_pr_commits",
        lambda c: c.get_pr_commits(7),
        "[]",
        [[*_GET, "repos/{R}/pulls/7/commits?page=1&per_page=100"]],
        False,
    ),
]
_IDS = [h[0] for h in _HELPERS]


def _expected(calls: list[list[str]], repo_part: str, flag: list[str]) -> list[list[str]]:
    return [[a.replace("{R}", repo_part) for a in call] + flag for call in calls]


@pytest.mark.parametrize(
    ("call", "stdout", "calls", "takes_flag"), [h[1:] for h in _HELPERS], ids=_IDS
)
def test_helper_names_the_configured_repository(
    tmp_path: Path, call: _Call, stdout: str, calls: list[list[str]], takes_flag: bool
) -> None:
    client = _Recorder(tmp_path, "acme/widgets", stdout)
    asyncio.run(call(client))
    flag = ["-R", "acme/widgets"] if takes_flag else []
    assert client.calls == _expected(calls, "acme/widgets", flag)
    assert not any("{owner}" in arg for c in client.calls for arg in c)


@pytest.mark.parametrize(("call", "stdout", "calls"), [h[1:4] for h in _HELPERS], ids=_IDS)
def test_helper_is_unchanged_without_a_repository(
    tmp_path: Path, call: _Call, stdout: str, calls: list[list[str]]
) -> None:
    client = _Recorder(tmp_path, None, stdout)
    asyncio.run(call(client))
    assert client.calls == _expected(calls, "{owner}/{repo}", [])
