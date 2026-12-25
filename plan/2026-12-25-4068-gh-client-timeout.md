---
status: approved
approved_digest: 001af4011884635c
spec_digest: a54254032740e9e7
issue: 4068
spec: spec/2026-12-25-4068-gh-client-timeout.md
tiers:
  1: "heavy — signals a process group and handles cancellation in a file four services copy"
reviewers:
  - agy (plan) # independent read of the process-group design before approval
  - agy (diff) # every task gets a diff review, by a provider other than the implementer
files:
  - intent/2026-12-25-4068-gh-client-timeout.md
  - spec/2026-12-25-4068-gh-client-timeout.md
  - plan/2026-12-25-4068-gh-client-timeout.md
  - shared/factory-github/gh_client.py
  - shared/factory-github/README.md
  - tests/test_gh_client_timeout.py
dependencies: []
---

# Plan: a timed-out gh call ends

Factory hub, branch off `origin/main` for #4068. The pull request targets `main`
and says `Refs #4068`, because O3 is closed after the merge. The manager session
does the step; no coders.

Today `GHClient.run` kills only `gh` on timeout and then calls `proc.wait()`
with no limit, which also waits for the pipes. A child of `gh` that holds a pipe
hangs the caller.

Decided by the manager on the owner's pre-approval of 2026-12-23:

- `gh` starts in its own session. On timeout and on cancel the whole group gets
  SIGKILL (`proc.kill()` off POSIX, or if the pid is not an int above 1).
- After a timeout the wait for `proc.wait()` is limited to 5 s.
- A child that left the group (`setsid`) is not killed.
- A signal to the caller's process group no longer reaches `gh`. Accepted: the
  cancel branch covers Ctrl-C; a caller killed outright can leave a `gh` behind.
- Standard library only. No setting. No walk over `/proc` (it misses children
  once `gh` has exited).

`shared/factory-github/README.md` is the guide for this behaviour. The hub has
no changelog.

## Done when

| Outcome | Proven by | When |
|---|---|---|
| O1 A timed-out call returns: each attempt ends within its timeout plus at most 5 s (retry backoff unchanged) | `tests/test_gh_client_timeout.py`, the three timeout process cases | pre-merge |
| O2 A timeout or a cancel ends `gh` and every process left in its group | `tests/test_gh_client_timeout.py`, the two children cases and the cancel case | pre-merge |
| O3 The four services carry the fixed file and the new `HUB_SHA` | the `factory-github drift` check on each service pull request | post-merge |

## Steps

1. Test first, then the fix, then the README. Deps: none. Skills: none.
   Traps: `shared/factory-github` is outside the hub ruff config and must stay
   byte-exact for services, so do not reformat other lines of `gh_client.py`.
   It may import only the standard library. The hub runs `ruff format --check`
   on `scripts/` and `tests/`. Do not commit `graphify-out/`.

   a. Create `tests/test_gh_client_timeout.py`:

   ```python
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
   ```

   Run it on the old code. All seven cases fail: the four process cases on 8 s
   waits or a live child, the three `_kill_group` cases because it is missing.

   b. `shared/factory-github/gh_client.py`. Add after `import logging`:

   ```python
   import os
   import signal
   ```

   Add above `@dataclass class GHCommandResult`:

   ```python
   # How long to wait for a killed gh before giving up on it: a child that left the
   # process group can hold the pipes open, and wait() waits for the pipes too.
   _REAP_SECONDS = 5.0


   def _kill_group(proc: asyncio.subprocess.Process) -> None:
       """SIGKILL gh and everything it started. gh leads its own session."""
       try:
           # A mocked pid converts to 1, and killpg(1) signals every process.
           if os.name == "posix" and isinstance(proc.pid, int) and proc.pid > 1:
               os.killpg(proc.pid, signal.SIGKILL)
           else:
               proc.kill()
       except (ProcessLookupError, PermissionError):
           pass  # already gone, or nothing left that we may signal
   ```

   In `GHClient.run` (lines 155-160), add to `create_subprocess_exec` after the
   `stderr=` argument:

   ```python
   start_new_session=True,  # so _kill_group reaches gh's children
   ```

   Replace the `except TimeoutError:` head and its `try` block (lines 167-173)
   with the following (shown at the file's own depth plus three spaces); the
   backoff and retry code below it does not change:

   ```python
                   except asyncio.CancelledError:
                       _kill_group(proc)  # Ctrl-C no longer reaches gh by itself
                       raise
                   except TimeoutError:
                       # Kill the hung process
                       try:
                           _kill_group(proc)
                           await asyncio.wait_for(proc.wait(), _REAP_SECONDS)
                       except TimeoutError:
                           logger.warning(
                               "gh was killed, but a child that was not killed still holds "
                               f"its pipes; stopped waiting after {_REAP_SECONDS:g} s"
                           )
                       except Exception as e:
                           logger.warning(f"Failed to kill hung process: {e}")
   ```

   c. `shared/factory-github/README.md`, above "## Provenance and the
   reconciliation that was done":

   ```markdown
   ## Timeouts

   `GHClient` starts `gh` in its own session. When a call times out, or is
   cancelled, it kills that whole process group. After a timeout it waits at most
   5 s for the kill to finish, so a child that left the group (`setsid`) cannot
   hold the call. Such a child is not killed. A signal sent to the caller's
   process group does not reach `gh`. Off POSIX only `gh` itself is killed.
   ```

   Verify with the commands under Tests.

## Post-merge

1. One pull request in each of AIFactory, PFactory, TFactory and CFactory (its
   own artifacts, branch off `dev`), as for the hub changes before it. Call the
   merged commit on Factory `main` `<new>` and the service's current `HUB_SHA`
   `<pin>` (`.github/workflows/factory-github-drift.yml`, line 37):
   - list what moved: `git diff --name-only <pin> <new> -- shared/factory-github`;
   - copy every listed file that is in `CANONICAL_FILES`
     (`scripts/check_factory_github_drift.py`) from `<new>` over the same path
     under `apps/backend/runners/github/`, byte for byte;
   - set `HUB_SHA` to `<new>`;
   - run `python3 <Factory at new>/scripts/check_factory_github_drift.py
     --service apps/backend/runners/github`, and the service tests for every
     copied file.
   On 2026-12-25 PFactory, TFactory and CFactory are pinned at `12f48141` and
   need only `gh_client.py`. AIFactory is pinned at `2b8c9b84` and also needs
   `providers/azure_devops_provider.py` and `providers/gitlab_provider.py`
   (Factory#4062), unless another task has taken them first. Each service's
   `gh_client.py` then equalled the hub file before this change.
2. Check O3: the `factory-github drift` check and the service tests are green on
   each pull request. When all four are merged, close #4068 with links to them.
   AIFactory's `runners/github/test_gh_client.py` passed with the new
   `gh_client.py` in the trial.
3. Before closing #4068, the manager files a follow-up issue for retrying
   timed-out writes (comment, review, merge), which can then happen twice.
4. No deploy. Running portals get the fix with their next release.

## Tests

```sh
python3 -m pytest tests/test_gh_client_timeout.py tests/test_gh_client_repo.py \
  tests/test_github_provider_repo_flag.py tests/test_http_github_provider.py \
  tests/test_provider_comments.py tests/test_check_factory_github_drift.py \
  tests/test_github_assign_to_user.py
ruff check tests/test_gh_client_timeout.py
ruff format --check scripts/ tests/
```

Expected: all pass (119 tests in the trial).

## Rollback

Revert the merge commit. A service that already took the copy reverts its own
pull request, which restores the old file and `HUB_SHA`.

## Deviations

- The test imports `gh_client` through `tests/conftest.py`. The `sys.path` block shown in
  step 1 was one copied block more than the duplicate budget allows.

## Evidence

- 1 red: `pytest tests/test_gh_client_timeout.py` with main's client → 7 failed
- 1: `pytest` over the client, provider and drift tests → 274 passed
- 1: `pytest tests` → 1890 passed, 2 skipped, 1 failed (test_sandboxed_pytest_reports_real_starter_and_reference, which fails on this computer without the change too)
- 1: `ruff check tests/test_gh_client_timeout.py` → passed
- 1: `ruff format --check scripts tests` → 192 files already formatted
- 1: 83796524
- O1: `pytest tests/test_gh_client_timeout.py` → passed
- O2: `pytest tests/test_gh_client_timeout.py` → passed

## Review triage

- agy-plan r1: 3 findings
- agy-plan r1 F1 the test sets sys.path although conftest.py does it => fixed (tests/test_gh_client_timeout.py)
- agy-plan r1 F2 no test names the real limit of 5 s or the retry backoff => rejected: the limit is one visible constant and the backoff is not touched
- agy-plan r1 F3 a service test that fakes a process with a real-looking pid would signal that group => rejected: searched the tests of the hub and all four services, no test fakes the process of this client
- agy-diff r1: 2 findings
- agy-diff r1 F1 the number of an ended gh could belong to another process when the timeout comes => rejected: numbers are handed out in turn from about four million, so reuse within one timeout does not happen in practice
- agy-diff r1 F2 the evidence leaves out ruff check => fixed (plan/2026-12-25-4068-gh-client-timeout.md)
