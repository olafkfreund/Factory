---
status: approved
approved_digest: 178c3e89c833d44f
spec_digest: 3107aa21267faf5e
issue: 4064
spec: spec/2026-12-25-4064-hub-fetch-retry.md
tiers:
  1: "standard — new regression test with a local server, plus two snippet edits it checks"
reviewers:
  - agy (plan) # independent read of the retry flags before approval
  - agy (diff) # every task gets a diff review, by a provider other than the implementer
files:
  - intent/2026-12-25-4064-hub-fetch-retry.md
  - spec/2026-12-25-4064-hub-fetch-retry.md
  - plan/2026-12-25-4064-hub-fetch-retry.md
  - standards/README.md
  - tests/test_hub_fetch_retry.py
dependencies: []
---

# Plan: bounded retry on hub file fetches

Factory hub, branch off `origin/main` for #4064. The pull request targets `main`
and says `Refs #4064`, because O3 is closed after the merge. The manager session
does the step; no coders.

Decided by the manager on the owner's pre-approval of 2026-12-23. A hub fetch uses `curl -fsSL --retry 5 --retry-delay 5`. That retries 429,
500, 502, 503, 504 and timeouts (a failed DNS lookup included); a 404 fails on
the first request. Do not use
`--retry-all-errors` (it retries the 404). No new script, action or dependency.
`standards/README.md` is the guide for this behaviour; the hub has no changelog,
and the README is not vendored into services.

## Done when

| Outcome | Proven by | When |
|---|---|---|
| O1 The documented fetch commands survive a passing 429 or 5xx | `tests/test_hub_fetch_retry.py`, cases 429, 500, 503 and the gate line's 503 | pre-merge |
| O2 A 404 still fails on the first request | `tests/test_hub_fetch_retry.py::test_a_404_fails_at_once` and the gate line's 404 | pre-merge |
| O3 Every hub-file fetch in the four services and factory-gitops (curl and `check_schema_drift.py`) retries the same way | the grep and the schema-drift tests under Post-merge, on each service's `dev` and factory-gitops `main` | post-merge |

## Steps

1. Test first, then the README. Deps: none. Skills: none.
   Traps: the test reads the first `sh` block under each of the two headings, so
   keep both headings and put the new block directly under "The gate fails
   closed".

   a. Create `tests/test_hub_fetch_retry.py`:

   ```python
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
   ```

   b. `standards/README.md`, "Re-vendoring after a hub change" (line 77): replace
   the `curl` line in the loop with

   ```sh
     curl -fsSL --retry 5 --retry-delay 5 \
       "https://raw.githubusercontent.com/olafkfreund/Factory/$HUB/standards/$f" -o "standards/$f"
   ```

   c. Same file, at the end of "The gate fails closed" (after "do not `continue`
   past a failed download."), add:

   ````markdown
   Failing closed is not failing on the first hiccup (Factory#4064). Every fetch of
   a hub file in a gate retries, a bounded number of times with a pause:

   ```sh
   curl -fsSL --retry 5 --retry-delay 5 "${base}/${f}" -o "/tmp/hub-${f}"
   ```

   `--retry` covers HTTP 408, 429, 500, 502, 503, 504 (522 and 524 on newer curl)
   and timeouts (a failed DNS lookup included), and waits longer when the server
   sends `Retry-After`. A 404 still fails at once, and a fetched file that differs
   from the vendored copy still fails the diff. Do not add `--retry-all-errors`: it
   retries the 404 too. Write to a file with `-o`, never into a pipe, where a retry
   would append to the partial output of the first attempt.
   A `curl: (22)` line in a step that passes is a retried attempt, not a failure.
   A script that fetches with `urllib` follows the same rule: retry 429 and 5xx a few
   times with a pause, and fail at once on a 404.
   ````

   Check: `pytest tests/test_hub_fetch_retry.py tests/test_standards_vendored_contract.py`
   → 9 passed. Before the README edit, 6 of the 7 new tests fail.

## Post-merge

1. One pull request in each service repository (its own artifacts, branch off
   `dev`) and one in factory-gitops (branch off `main`, it has no `dev`): insert `--retry 5 --retry-delay 5` after `curl -fsSL` on these lines
   (read on 2026-12-25 from each `origin/dev`, factory-gitops from `origin/main`;
   re-grep before editing). Change
   nothing else.

   | Repository | Workflow (`.github/workflows/`) and line of the `curl` |
   |---|---|
   | AIFactory (e94ed5de) | `agent-sandbox-drift.yml` 69, 79, 86; `cq-factory-common-drift.yml` 163; `factory-github-drift.yml` 69, 79, 86; `security-cleanup-gates.yml` 81; `security-lint.yml` 100; `test-collection.yml` 121; `workflow-duplication.yml` 72 |
   | TFactory (f9754a4b) | `agent-sandbox-drift.yml` 73, 83, 90; `factory-common-drift.yml` 122; `factory-github-drift.yml` 73, 83, 90; `security-cleanup-gates.yml` 78; `security-lint.yml` 103; `test-collection.yml` 150; `workflow-duplication.yml` 72 |
   | PFactory (448d7127) | `agent-sandbox-drift.yml` 70, 80, 87; `cq-ratchet.yml` 236; `factory-github-drift.yml` 70, 80, 87; `security-cleanup-gates.yml` 78; `security-lint.yml` 102; `test-collection.yml` 125; `workflow-duplication.yml` 72 |
   | CFactory (38f6c3e) | `factory-common-drift.yml` 117; `factory-github-drift.yml` 69, 79, 86; `security-cleanup-gates.yml` 76; `security-lint.yml` 100; `test-collection.yml` 131; `workflow-duplication.yml` 72 |
   | factory-gitops (aeb82d6e) | `model-gateway-tools.yml` 36; `workflow-duplication.yml` 105 |

   Already covered or not in scope:
   - `actions/checkout` of the hub retries by itself.
   - Release and tool downloads are not hub files.
   - `.github/scripts/assert-hub-pin-on-main.sh` in all four calls `gh api` once.
     It is an API call, not a file fetch, and is not retried here. One 503 there
     still fails the gate. A follow-up issue if the owner wants one.
   - CFactory installs `factory-cli` from the hub with `pip` over git
     (`scripts/models/requirements-model-check.txt`). That is a git fetch.

2. In the TFactory and PFactory pull requests, also retry in
   `scripts/check_schema_drift.py`, `fetch_canonical` (the `urlopen` at line 120
   in TFactory, 173 in PFactory). Today one 503 fails the gate: `is_transient`
   returns False for an `HTTPError`. On HTTP 429, 500, 502, 503 and 504 try again,
   at most 5 more times, 5 s apart; after the last try the error is raised and the
   gate fails as today. A 404, a TLS error and bad JSON still fail at once. The
   timeout and DNS soft skip and `is_transient` do not change. Add two tests to
   each `tests/test_schema_drift.py`, with the pause patched out: one 503 then
   200 passes; a 404 fails after one request.

3. Check O3 in each repository. In TFactory and PFactory the two new tests pass.
   In all five, run this in bash at the repository root (factory-gitops: replace
   `origin/dev` with `origin/main`). It takes every file that
   names the hub and lists each `curl` there that lacks the retry flags, whether a
   flag, a quote, a variable or a URL follows it. Release downloads are left out.
   It expects no output (a `curl` split over lines has its flags on the first
   line):

   ```sh
   files=$(git grep -lE '(raw\.githubusercontent|codeload\.github)\.com/(olafkfreund/Factory|\$\{?HUB)' \
     origin/dev -- .github scripts | sed 's|^origin/dev:||')
   git grep -nE 'curl +([^a-z ]|http)' origin/dev -- $files \
     | grep -vE -e '--retry 5 --retry-delay 5' -e '/releases/download/' -e ':[0-9]+: *#'
   ```

   Then tick O3 on #4064 and close it.

## Tests

`pytest tests/test_hub_fetch_retry.py tests/test_standards_vendored_contract.py`
→ 9 passed (about 7 s).

## Risks

The re-vendor loop in the README does not stop on a failed fetch and still
writes the pin. That is unchanged: the test adds `set -e` itself, and O2 covers
only curl. The service drift gate then fails on the stale file.

## Rollback

Revert the pull request. Service pull requests revert on their own.

## Deviations

None yet.

## Evidence

- 1 red: `pytest tests/test_hub_fetch_retry.py` with the old README → 6 failed, 1 passed
- 1: `pytest tests/test_hub_fetch_retry.py tests/test_standards_vendored_contract.py` → 9 passed
- O1: `pytest tests/test_hub_fetch_retry.py` → passed within the 9 (429, 500, 503 and the gate line)
- O2: `pytest tests/test_hub_fetch_retry.py` → passed within the 9 (404)

## Review triage

- agy-plan r1: 4 findings
- agy-plan r1 F1 [blocker] verbatim test in Step 1a fails ruff, ruff format and E501 => rejected: the plan's test block matches tests/test_hub_fetch_retry.py as reported by the reviser, and ruff 0.15.17 with the repo config passes `ruff check` and `ruff format --check` on that file (re-run now). Ruff exempts `do_GET` on a BaseHTTPRequestHandler, and a trailing `# noqa` is not counted in line length.
- agy-plan r1 F2 O3 verification grep has blind spots (flag order, quoting, ci.yml, scripts) => fixed (plan/2026-12-25-4064-hub-fetch-retry.md, Post-merge step 3: it checks every curl in every .github or scripts file that names the hub. The pattern is now `curl +([^a-z ]|http)`, so it also catches single-quoted and unquoted URLs. Before the edits it lists AIFactory 11, TFactory 11, PFactory 11, CFactory 8 and factory-gitops 2 lines, the same counts as the plan's table.)
- agy-plan r1 F3 README curl line is 80, not 77 => rejected: `git show HEAD:standards/README.md | grep -n curl` gives line 77 (reviser's check, not repeated).
- agy-plan r1 F4 curl --retry does not retry an immediate DNS failure (exit 6) => rejected: reviser's local trial with curl 8.20.0, `curl -fsS --retry 2 --retry-delay 1 http://nxdomain-trial.invalid/x`, printed `curl: (6)` three times over 2.0 s, and curl 8.5.0 src/tool_operate.c retries CURLE_COULDNT_RESOLVE_HOST in the same branch as a timeout.
- agy-diff r1: 3 findings
- agy-diff r1 F1 the README loop has no set -e, the test adds it => rejected: known and written under Risks of the approved plan; the loop's own handling of a failed file is not part of this change
- agy-diff r1 F2 the test waits 1 second between tries, the document says 5 => rejected: it only keeps the test short; the documented flags are checked as written by test_the_gate_fetch_snippet_retries_the_same_way
- agy-diff r1 F3 two 404 cases pass without the change => rejected: they are there to catch a retry on 404 later; six other cases fail without the change
