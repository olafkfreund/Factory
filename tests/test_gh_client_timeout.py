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
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[1]
# The canonical tree lives under a hyphenated directory, so it is imported via
# sys.path, as the other provider guards do.
sys.path.insert(0, str(_REPO_ROOT / "shared" / "factory-github"))
import gh_client  # noqa: E402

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
