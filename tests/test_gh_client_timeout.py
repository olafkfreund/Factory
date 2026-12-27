"""A gh call that times out ends, and takes what gh started with it (Factory#4068).

A fake ``gh`` on PATH starts a ``sleep`` that keeps the output pipes open.

No pytest-asyncio: coroutines run with ``asyncio.run``, as in
``test_provider_comments.py``.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import shutil
import signal
import time
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import gh_client
import pytest

pytestmark = pytest.mark.skipif(os.name != "posix", reason="process groups are POSIX")


@pytest.fixture
def fake_gh(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Install ``gh`` from a shell body; yields the file the child's pid goes to."""
    pidfile = tmp_path / "child.pid"
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setattr(gh_client, "_REAP_SECONDS", 0.2, raising=False)
    yield pidfile
    with contextlib.suppress(OSError, ValueError):
        os.kill(int(pidfile.read_text()), signal.SIGKILL)


def _install(pidfile: Path, body: str) -> None:
    gh = pidfile.parent / "gh"
    gh.write_text(f"#!/bin/sh\n{body.format(pidfile=pidfile)}\n")
    gh.chmod(0o755)


def _client(tmp_path: Path) -> gh_client.GHClient:
    return gh_client.GHClient(project_dir=tmp_path, max_retries=1, enable_rate_limiting=False)


def _ends(pid: int) -> bool:
    """True once *pid* is gone or a zombie, within two seconds."""
    for _ in range(200):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        with contextlib.suppress(OSError):
            if Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] == "Z":
                return True
        time.sleep(0.01)
    return False


def _started(pidfile: Path) -> bool:
    return pidfile.exists() and bool(pidfile.read_text().strip())


def _time_out(tmp_path: Path) -> float:
    began = time.monotonic()
    with pytest.raises(gh_client.GHTimeoutError):
        asyncio.run(_client(tmp_path).run(["api", "/x"], timeout=0.5))
    return time.monotonic() - began


@pytest.mark.parametrize(
    "body",
    [
        "sleep 8 &\necho $! > {pidfile}\nwait",  # gh still running
        "sleep 8 &\necho $! > {pidfile}",  # gh has exited, its child has not
    ],
    ids=["gh-running", "gh-exited"],
)
def test_timeout_kills_the_children_of_gh(fake_gh: Path, tmp_path: Path, body: str) -> None:
    _install(fake_gh, body)

    assert _time_out(tmp_path) < 4
    assert _ends(int(fake_gh.read_text()))


@pytest.mark.skipif(shutil.which("setsid") is None, reason="needs setsid")
def test_timeout_ends_with_a_detached_child(
    fake_gh: Path, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A child outside the group keeps the pipe; the wait is still bounded."""
    _install(fake_gh, "setsid sleep 8 &\necho $! > {pidfile}\nwait")

    assert _time_out(tmp_path) < 4
    assert "still holds its pipes" in caplog.text


def test_cancelling_the_call_kills_gh(fake_gh: Path, tmp_path: Path) -> None:
    """gh has its own session, so Ctrl-C reaches it only through the client."""
    _install(fake_gh, "sleep 8 &\necho $! > {pidfile}\nwait")

    async def cancel_once_started() -> None:
        call = asyncio.create_task(_client(tmp_path).run(["api", "/x"], timeout=30))
        while not _started(fake_gh):  # noqa: ASYNC110 - gh has no event to set
            await asyncio.sleep(0.01)
        call.cancel()
        with pytest.raises(asyncio.CancelledError):
            await call

    asyncio.run(asyncio.wait_for(cancel_once_started(), 10))
    assert _ends(int(fake_gh.read_text()))


@pytest.mark.parametrize("error", [ProcessLookupError, PermissionError])
def test_kill_group_ignores_a_group_it_cannot_signal(
    error: type[OSError], monkeypatch: pytest.MonkeyPatch
) -> None:
    """An error here would replace CancelledError, and run() would retry."""

    def killpg(*_: int) -> None:
        raise error

    monkeypatch.setattr(gh_client.os, "killpg", killpg)

    gh_client._kill_group(SimpleNamespace(pid=4068))


def test_kill_group_never_signals_a_mock_pid(monkeypatch: pytest.MonkeyPatch) -> None:
    """A mock pid converts to 1: killpg would signal every process of the user."""
    signalled: list[tuple[int, int]] = []
    monkeypatch.setattr(gh_client.os, "killpg", lambda *args: signalled.append(args))
    proc = MagicMock()

    gh_client._kill_group(proc)

    assert not signalled
    proc.kill.assert_called_once_with()


_READS = [
    ["pr", "list"],
    ["pr", "view", "1"],
    ["pr", "diff", "1"],
    ["pr", "checks", "1"],
    ["issue", "list"],
    ["issue", "view", "1"],
    ["label", "list"],
    ["repo", "view"],
    ["api", "repos/o/r/pulls/1"],
    ["api", "--method", "GET", "repos/o/r/pulls/1"],
    ["api", "repos/o/r/pulls/1/comments", "--jq", "."],
    ["api", "graphql", "-f", "query=\n    query($n: Int!) { viewer { login } }", "-F", "n=1"],
    ["api", "graphql", "-f", "query={ viewer { login } }"],
    ["api", "--method", "GET", "repos/o/r/pulls", "-f", "state=open"],
    ["api", "-X=GET", "repos/o/r/pulls"],
    ["api", "-X", "get", "repos/o/r/pulls"],
]

_WRITES = [
    ["pr", "comment", "1", "--body", "hi"],
    ["pr", "merge", "1", "--squash"],
    ["pr", "create", "--title", "t"],
    ["pr", "review", "1", "--approve"],
    ["issue", "comment", "1", "--body", "hi"],
    ["issue", "create", "--title", "t"],
    ["issue", "edit", "1", "--add-label", "x"],
    ["label", "create", "x", "--force"],
    ["api", "-X", "POST", "-f", "assignees=a", "/repos/o/r/issues/1/assignees"],
    ["api", "--method=PATCH", "repos/o/r/issues/1"],
    ["api", "-XDELETE", "repos/o/r/issues/1/labels/x"],
    ["api", "repos/o/r/issues/1/comments", "-f", "body=hi"],
    ["api", "repos/o/r/issues", "--input", "body.json"],
    ["api", "graphql", "-f", "query=\n    mutation($id: ID!) { x(id: $id) { id } }"],
    ["api", "--method", "DELETE", "repos/o/r/x"],
    ["api", "repos/o/r/x", "-F", "n=1"],
    ["api", "repos/o/r/x", "--field", "a=b"],
    ["api", "repos/o/r/x", "--raw-field", "a=b"],
    ["api", "repos/o/r/x", "-if", "a=b"],  # --include bundled with a field
    ["api", "repos/o/r/x", "-iXDELETE"],
    ["workflow", "run", "ci.yml"],  # not listed as a read, so not repeated
    ["status"],  # one word only: the message must not need a second
    ["api", "-X", "POST", "user/repos"],  # endpoint the message does not know
    ["api", "repos/o/r/x", "-XPOST"],
    ["api", "repos/o/r/x", "-X=POST"],
    ["api", "repos/o/r/x", "-fk=v"],
    ["api", "repos/o/r/x", "-Fk=v"],
    ["api", "repos/o/r/x", "--field=k=v"],
    ["api", "repos/o/r/x", "--raw-field=k=v"],
    ["api", "repos/o/r/x", "--input=body.json"],
    ["api", "--input", "/data/payload.json", "repos/o/r/x"],  # a path, not the endpoint
    # Two operations in one document: operationName picks the mutation.
    ["api", "graphql", "-f", "query=query A { a } mutation B { b }", "-f", "operationName=B"],
    ["api", "graphql", "--input", "body.json", "-f", "query={ viewer { login } }"],
]


def _timed_out_tries(
    fake_gh: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, args: list[str]
) -> tuple[int, str]:
    """Run *args* against a gh that records the call and never answers."""
    calls = fake_gh.parent / "calls"
    _install(fake_gh, f"echo x >> {calls}\nexec sleep 8")
    real_sleep = asyncio.sleep

    async def no_backoff(_delay: float) -> None:
        await real_sleep(0)

    monkeypatch.setattr(gh_client.asyncio, "sleep", no_backoff)
    client = gh_client.GHClient(project_dir=tmp_path, max_retries=3, enable_rate_limiting=False)
    with pytest.raises(gh_client.GHTimeoutError) as caught:
        asyncio.run(client.run(args, timeout=0.3))
    return len(calls.read_text().splitlines()), str(caught.value)


@pytest.mark.parametrize("args", _WRITES, ids=" ".join)
def test_a_write_that_timed_out_is_not_repeated(
    fake_gh: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, args: list[str]
) -> None:
    tries, message = _timed_out_tries(fake_gh, tmp_path, monkeypatch, args)

    assert tries == 1
    assert "may have been done" in message
    if args[0] == "api":
        known = ("/repos/", "repos/", "graphql")
        endpoint = next((a for a in args if a.startswith(known)), "")
        assert f"{f'gh api {endpoint}'.rstrip()} timed out" in message


@pytest.mark.parametrize("args", _READS, ids=" ".join)
def test_a_read_that_timed_out_is_tried_again(
    fake_gh: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, args: list[str]
) -> None:
    tries, message = _timed_out_tries(fake_gh, tmp_path, monkeypatch, args)

    assert tries == 3
    assert "after 3 attempts" in message


_ONCE_OR_THRICE = [(["pr", "comment", "1"], 1), (["pr", "list"], 3)]


async def _no_backoff(_delay: float) -> None:
    return None


@pytest.mark.parametrize(("args", "tries"), _ONCE_OR_THRICE)
def test_a_write_is_not_repeated_after_an_unexpected_error(
    fake_gh: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, args: list[str], tries: int
) -> None:
    """gh may have done the write before its answer could not be read."""
    calls = fake_gh.parent / "calls"
    _install(fake_gh, f"echo x >> {calls}\nprintf '\\377'")  # not UTF-8
    monkeypatch.setattr(gh_client.asyncio, "sleep", _no_backoff)
    client = gh_client.GHClient(project_dir=tmp_path, enable_rate_limiting=False)
    with pytest.raises(gh_client.GHCommandError) as caught:
        asyncio.run(client.run(args))

    assert len(calls.read_text().splitlines()) == tries
    assert ("may have been done" in str(caught.value)) == (tries == 1)


@pytest.mark.parametrize(("args", "tries"), _ONCE_OR_THRICE)
def test_a_gh_that_never_started_wrote_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, args: list[str], tries: int
) -> None:
    spawn = MagicMock(side_effect=OSError("boom"))
    monkeypatch.setattr(gh_client.asyncio, "create_subprocess_exec", spawn)
    monkeypatch.setattr(gh_client.asyncio, "sleep", _no_backoff)
    client = gh_client.GHClient(project_dir=tmp_path, enable_rate_limiting=False)
    with pytest.raises(gh_client.GHCommandError) as caught:
        asyncio.run(client.run(args))

    assert spawn.call_count == tries
    assert "may have been done" not in str(caught.value)
