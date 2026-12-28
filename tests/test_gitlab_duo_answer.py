"""A refused Duo call is reported, not swallowed (AIFactory#2557)."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Any

import pytest

_SHARED = Path(__file__).resolve().parents[1].joinpath("shared", "factory-github")
if str(_SHARED) not in sys.path:
    sys.path.insert(0, str(_SHARED))

httpx = pytest.importorskip("httpx", reason="provider modules import httpx at module scope")

from providers.gitlab_provider import GitLabProvider  # noqa: E402


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        *((status, True) for status in (200, 201, 202)),
        *((status, False) for status in (302, 401, 403, 404)),
        (502, None),
    ],
)
def test_duo_answer(monkeypatch: pytest.MonkeyPatch, status: int, expected: bool | None) -> None:
    async def post(*_args: Any, **_kwargs: Any) -> Any:
        return httpx.Response(status, text="queued")  # not JSON: only logged

    async def info() -> dict[str, Any]:
        return {"id": 5}

    provider = GitLabProvider(_repo="acme/widgets", _token="t")  # noqa: S106
    monkeypatch.setattr(provider, "get_repository_info", info)
    monkeypatch.setattr(httpx.AsyncClient, "post", post)

    assert asyncio.run(provider.assign_to_user(7, ["Copilot"])) is expected


@pytest.mark.parametrize(
    ("token", "wanted", "expected"),
    [(None, ["Copilot"], False), ("t", [], False), ("t", ["alice"], True)],
    ids=["no-token", "nobody", "people"],
)
def test_answer_without_a_duo_call(
    monkeypatch: pytest.MonkeyPatch, token: str | None, wanted: list[str], expected: bool
) -> None:
    async def fail(*_args: Any, **_kwargs: Any) -> Any:
        pytest.fail("no Duo call expected")

    async def assigned(*_args: Any, **_kwargs: Any) -> None:
        return None

    provider = GitLabProvider(_repo="acme/widgets", _token=token)
    monkeypatch.setattr(provider, "_assign_users", assigned)
    monkeypatch.setattr(httpx.AsyncClient, "post", fail)

    assert asyncio.run(provider.assign_to_user(7, wanted)) is expected
