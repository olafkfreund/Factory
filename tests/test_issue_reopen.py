"""WorkItemProvider.reopen_issue on every work-item provider (Factory#4008)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

_SHARED = Path(__file__).resolve().parents[1] / "shared" / "factory-github"
if str(_SHARED) not in sys.path:
    sys.path.insert(0, str(_SHARED))

httpx = pytest.importorskip("httpx")

from providers.azure_devops_provider import AzureDevOpsProvider  # noqa: E402
from providers.github_provider import GitHubProvider  # noqa: E402
from providers.gitlab_provider import GitLabProvider  # noqa: E402
from providers.http_github_provider import HttpGitHubProvider  # noqa: E402
from providers.jira_provider import JiraProvider  # noqa: E402
from providers.protocol import WorkItemProvider  # noqa: E402

_TOKEN = "token-placeholder"  # noqa: S105 - a literal, not a credential


class _FakeGh:
    def __init__(self, fail: bool = False) -> None:
        self.calls: list[list[str]] = []
        self.fail = fail

    async def run(self, args: list[str]) -> Any:
        self.calls.append(args)
        if self.fail:
            raise RuntimeError("gh failed")
        return ""


def _recorder(answer: Any) -> tuple[list[tuple[str, str, Any]], Any]:
    seen: list[tuple[str, str, Any]] = []

    def handler(request: Any) -> Any:
        seen.append(
            (request.method, request.url.raw_path.decode(), json.loads(request.content or b"null"))
        )
        if isinstance(answer, Exception):
            raise answer
        return answer

    return seen, httpx.MockTransport(handler)


def _gitlab(transport: Any) -> GitLabProvider:
    provider = GitLabProvider(_repo="acme/widgets", _token=_TOKEN)
    original = provider._client

    def client() -> Any:
        real = original()
        return httpx.AsyncClient(
            base_url=real.base_url, headers=real.headers, transport=transport
        )

    provider._client = client  # type: ignore[method-assign]
    return provider


@pytest.mark.asyncio
@pytest.mark.parametrize(("fail", "expected"), [(False, True), (True, False)])
async def test_gh_reopens_with_the_cli(fail: bool, expected: bool) -> None:
    gh = _FakeGh(fail=fail)
    provider = GitHubProvider(_repo="acme/widgets", _gh_client=gh)  # type: ignore[arg-type]
    assert await provider.reopen_issue(7) is expected
    assert gh.calls == [["issue", "reopen", "7"]]


@pytest.mark.asyncio
async def test_http_github_patches_state_open() -> None:
    seen, transport = _recorder(httpx.Response(200, json={}))
    provider = HttpGitHubProvider(_repo="acme/widgets", _token=_TOKEN, _transport=transport)
    assert await provider.reopen_issue(7) is True
    assert seen == [("PATCH", "/repos/acme/widgets/issues/7", {"state": "open"})]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "answer", [httpx.Response(500), httpx.ConnectError("down")], ids=["500", "transport"]
)
async def test_http_github_answers_false_on_errors(answer: Any) -> None:
    _, transport = _recorder(answer)
    provider = HttpGitHubProvider(_repo="acme/widgets", _token=_TOKEN, _transport=transport)
    assert await provider.reopen_issue(7) is False


@pytest.mark.asyncio
@pytest.mark.parametrize(("status", "expected"), [(200, True), (403, False)])
async def test_gitlab_puts_state_event_reopen(status: int, expected: bool) -> None:
    seen, transport = _recorder(httpx.Response(status, json={}))
    assert await _gitlab(transport).reopen_issue(7) is expected
    assert seen == [
        ("PUT", "/api/v4/projects/acme%2Fwidgets/issues/7", {"state_event": "reopen"})
    ]


@pytest.mark.asyncio
async def test_gitlab_transport_error_propagates_like_close() -> None:
    _, transport = _recorder(httpx.ConnectError("down"))
    with pytest.raises(httpx.ConnectError):
        await _gitlab(transport).reopen_issue(7)


@pytest.mark.asyncio
async def test_a_bad_key_raises_before_any_call() -> None:
    gh = _FakeGh()
    seen_http, http_transport = _recorder(httpx.Response(200, json={}))
    seen_gl, gl_transport = _recorder(httpx.Response(200, json={}))
    providers: list[Any] = [
        GitHubProvider(_repo="acme/widgets", _gh_client=gh),  # type: ignore[arg-type]
        HttpGitHubProvider(_repo="acme/widgets", _token=_TOKEN, _transport=http_transport),
        _gitlab(gl_transport),
    ]
    for provider in providers:
        with pytest.raises(ValueError):
            await provider.reopen_issue("PROJ-1")
    assert gh.calls == [] and seen_http == [] and seen_gl == []


@pytest.mark.asyncio
async def test_azure_devops_and_jira_say_unsupported() -> None:
    azure = AzureDevOpsProvider(_repo="widgets", _pat=_TOKEN, _organization="acme", _project="p")
    jira = JiraProvider(
        _repo="PROJ", _email="a@example.test", _api_token=_TOKEN, _base_url="https://jira.test"
    )
    for provider in (azure, jira):
        with pytest.raises(NotImplementedError):
            await provider.reopen_issue(7)


def test_every_work_item_provider_still_conforms() -> None:
    providers: list[Any] = [
        GitHubProvider(_repo="acme/widgets", _gh_client=_FakeGh()),  # type: ignore[arg-type]
        HttpGitHubProvider(_repo="acme/widgets", _token=_TOKEN),
        GitLabProvider(_repo="acme/widgets", _token=_TOKEN),
        AzureDevOpsProvider(_repo="widgets", _pat=_TOKEN, _organization="acme", _project="p"),
        JiraProvider(
            _repo="PROJ", _email="a@example.test", _api_token=_TOKEN, _base_url="https://jira.test"
        ),
    ]
    for provider in providers:
        assert isinstance(provider, WorkItemProvider), type(provider).__name__
