"""A hub fetch survives one 429/5xx and still fails at once on a 404 (Factory#4064).

Runs the re-vendor snippet in standards/README.md against a local server.
"""

from __future__ import annotations

import os
import re
import subprocess
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

_README = Path(__file__).resolve().parents[1] / "standards" / "README.md"
_HUB = "https://raw.githubusercontent.com/olafkfreund/Factory"


def _section(title: str) -> str:
    """The first ```sh block under the ``### title`` heading."""
    section = _README.read_text().split(f"### {title}", 1)[1].split("\n## ", 1)[0]
    match = re.search(r"```sh\n(.*?)```", section.split("\n### ", 1)[0], re.DOTALL)
    assert match is not None, f"no shell snippet under '{title}'"
    return match.group(1)


@contextmanager
def _server(statuses: list[int]) -> Iterator[tuple[str, list[str]]]:
    """Answer with *statuses* in turn, then 200. Yields (url, requested paths)."""
    hits: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            hits.append(self.path)
            self.send_response(statuses[len(hits) - 1] if len(hits) <= len(statuses) else 200)
            self.send_header("Content-Length", "3")
            self.end_headers()
            self.wfile.write(b"ok\n")

        def log_message(self, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", hits
    finally:
        server.shutdown()
        server.server_close()


def _bash(script: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    """Run a documented snippet with a 1 s pause and ``set -e``.

    The README loop itself does not stop on a failed fetch; ``set -e`` is ours.
    """
    return subprocess.run(  # noqa: S603 - our own README snippet
        ["bash", "-c", "set -e\n" + script.replace("--retry-delay 5", "--retry-delay 1")],  # noqa: S607
        cwd=cwd,
        env={**os.environ, "no_proxy": "127.0.0.1"},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def _revendor(url: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    """Run the re-vendor loop with the hub replaced."""
    snippet = _section("Re-vendoring after a hub change")
    (cwd / "standards").mkdir()
    return _bash(snippet.replace("HUB=<hub commit sha>", "HUB=abc").replace(_HUB, url), cwd)


@pytest.mark.parametrize("status", [429, 500, 503])
def test_a_transient_status_is_retried(status: int, tmp_path: Path) -> None:
    with _server([status]) as (url, hits):
        run = _revendor(url, tmp_path)
    assert run.returncode == 0, run.stderr
    assert hits[0] == hits[1], "the failed file was not asked for again"
    assert (tmp_path / "standards" / "ruff.toml").read_text() == "ok\n"


def test_a_404_fails_at_once(tmp_path: Path) -> None:
    with _server([404]) as (url, hits):
        run = _revendor(url, tmp_path)
    assert run.returncode != 0
    assert len(hits) == 1


def test_the_gate_fetch_snippet_retries_the_same_way() -> None:
    """The line service gates copy. --retry-all-errors would retry a 404 too."""
    for title in ("Re-vendoring after a hub change", "The gate fails closed"):
        snippet = _section(title)
        assert "--retry 5 --retry-delay 5" in snippet, title
        assert "--retry-all-errors" not in snippet, title


@pytest.mark.parametrize(("statuses", "ok"), [([503], True), ([404], False)])
def test_the_gate_fetch_line_behaves_the_same(
    statuses: list[int], ok: bool, tmp_path: Path
) -> None:
    line = _section("The gate fails closed").replace("/tmp/hub-", f"{tmp_path}/hub-")  # noqa: S108
    with _server(statuses) as (url, hits):
        run = _bash(f"base={url}\nf=x\n{line}", tmp_path)
    assert (run.returncode == 0) is ok, run.stderr
    assert len(hits) == (2 if ok else 1)
    assert (tmp_path / "hub-x").exists() is ok
