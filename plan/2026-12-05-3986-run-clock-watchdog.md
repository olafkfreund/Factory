---
status: approved
approved_digest: 6f21efba20b70f71
spec_digest: ca8eb61bd54fbc65
issue: 3986
spec: spec/2026-12-05-3986-run-clock-watchdog.md
coders:
  1: claude # this wave is Fable-only; the team's implementer agent builds it; Deps none
  2: claude # same agent, after step 1
  3: claude # same agent, after step 1
  4: claude # same agent; documentation, independent of the code steps
  5: claude # same agent, after steps 1 to 4
tiers:
  1: "standard — new local logic (about 200 lines) with its own regression file; the file lock guards one counter and has a test"
  2: "standard — one parser helper and one dispatch branch, checked by CLI tests"
  3: "standard — one tool-registration helper, checked by the pinned tool-name test and a tool test"
  4: "light — two documentation edits, checked by grep"
  5: "light — runs the existing package checks, changes no file"
reviewers:
  - codex (plan) # default plan reviewer; checks the steps against the real files and lint limits
  - codex (diff) # default diff reviewer; a provider other than the implementer
files:
  - plan/2026-12-05-3986-run-clock-watchdog.md
  - shared/factory-cli/factory_cli/runclock.py # new
  - shared/factory-cli/tests/test_runclock.py # new
  - shared/factory-cli/factory_cli/__main__.py
  - shared/factory-cli/factory_cli/mcp_server.py
  - shared/factory-cli/tests/test_factory_cli.py # pinned MCP tool-name set only
  - shared/factory-cli/README.md
  - NOTICE
dependencies: []
---

# Plan: run clock, fill gate and watchdog for unattended bulk runs

Everything needed to implement Factory#3986 is on this page. Line numbers are
from `origin/main` at `c181055`; re-read the lines before editing, because
#3985 may change the same files.

## Approved decisions (from the spec)

- All logic lives in one new standard-library module,
  `shared/factory-cli/factory_cli/runclock.py`. No JavaScript, no daemon, no
  scheduler, no new dependency. Every command reads the state file, answers
  and exits.
- The run-state file is a JSON object at a path the caller supplies. A
  relative path is resolved against the working directory (CLI: `rt.cwd or
  Path.cwd()`; MCP: the server's start directory).

  | Field | Rule |
  | ----- | ---- |
  | `started_at` | ISO 8601 string with offset, written in UTC |
  | `deadline` | ISO 8601 string with offset, written in UTC, later than `started_at` |
  | `wrap_up_fraction` | int or float (not bool), above 0 and at most 1; default 0.8 |
  | `fill` | bool; default false |
  | `status` | `running`, `idle`, `errored` or `finished` |
  | `token_budget` | int of 0 or more (not bool), or null |
  | `tokens_spent` | int of 0 or more (not bool) |
  | `early_stop_reason` | string; default empty |

  A file that is missing, is not a JSON object, lacks one of these eight
  fields or breaks a rule raises `RunClockError` (a `ValueError`). Nothing is
  defaulted for a damaged file.
- Writes: `tempfile.NamedTemporaryFile(dir=<parent>, delete=False)`, write,
  close, `Path.replace` onto the state file, unlink the temp file in
  `finally` (the pattern in `verification.py:499-509`). The commands that
  change the file (`start`, `mark`, `finish`, `spend`) hold
  `fcntl.flock(LOCK_EX)` on `<state file>.lock` around read-change-write.
  `status` and `tick` only read and take no lock. A state path whose file
  name ends in `.lock` is refused with error 2 by every operation, so one
  run's lock file can never be another run's state file (a replace would swap
  the locked inode). For the same reason the lock file is opened with
  `os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)`: a lock path
  that is a symbolic link fails with `OSError` and becomes error 2.
- A state path containing a control character (any character below U+0020,
  or U+007F) is refused with error 2 by every operation. The MCP serializer
  strips such characters and the CLI does not, so the two could otherwise
  report different `state_file` values.
- Pure functions, `now` always a timezone-aware `datetime` passed in:
  - `phase(state, now) -> str`: `expired` when `now >= deadline`; `wrap-up`
    when `now >= started_at + (deadline - started_at) * wrap_up_fraction`;
    else `work`.
  - `finish_refusal(state, now) -> str | None`: a message when `fill` is
    true, the phase is `work` and `early_stop_reason.strip()` is empty.
  - `tick_action(state, now) -> str`: `disarm` when status is `finished` or
    the phase is `expired` (checked first); else `resume` when status is
    `idle` or `errored`; else `noop`.
  - `may_start_worker(state) -> bool`: false when `token_budget` is not null
    and `tokens_spent >= token_budget`.
- One adapter for CLI and MCP:
  `operate(operation, state_file, now, **options) -> tuple[dict[str, Any], int]`
  with keyword-only options `deadline: str | None`, `minutes: int | None`,
  `fill: bool`, `token_budget: int | None`, `wrap_up_fraction: float`,
  `status: str`, `reason: str`, `tokens: int`. It catches `RunClockError`,
  `OSError` and `OverflowError` (a huge `minutes` overflows `timedelta`) and
  returns `({"error": <text>}, 2)`.
- Argument syntax that argparse rejects (a missing `--state`, a non-integer
  `--minutes`, an unknown `mark` value) exits 2 with argparse's usage text,
  as every other `factory` command does (`__main__.py:331-335`). The spec
  names this exception; every call that reaches `operate` prints one JSON
  object. To keep as much
  as possible on the JSON side, `--deadline` and `--minutes` are two plain
  optional arguments and `operate` rejects "neither" and "both".
- Exit codes: 0 success; 1 finish refused by the fill gate; 2 bad input or a
  missing or invalid state file (equal to `EXIT_PRECONDITION`, `submit.py:36`).
- Operations and their results:

  | Operation | CLI | MCP tool | Result |
  | --------- | --- | -------- | ------ |
  | `start` | `factory run start --state F (--deadline ISO \| --minutes N) [--fill] [--token-budget N] [--wrap-up-fraction X]` | `run_clock_start` | Writes a new file: `started_at = now`, status `running`, `tokens_spent` 0, empty reason. Error 2 when the path exists, when neither or both of deadline and minutes are given, when the deadline has no offset or is not after `now`, when minutes is below 1, or when a field rule is broken. Returns the status view. |
  | `status` | `factory run status --state F` | `run_clock_status` | The status view: the eight fields plus `phase`, `seconds_left` (int, never below 0) and `may_start_worker`. |
  | `mark` | `factory run mark --state F {running,idle,errored}` | `run_clock_mark` | Sets `status`. Error 2 when the run is `finished` or the value is not one of the three. Returns the status view. |
  | `tick` | `factory run tick --state F` | `run_clock_tick` | `action`, `reason` (`finished`, `expired`, `idle`, `errored` or `running`), `phase`, `status`, `may_start_worker`, `state_file` (absolute path) and, only for `resume`, `message`. Writes nothing. |
  | `finish` | `factory run finish --state F [--reason TEXT]` | `run_clock_finish` | A non-blank `reason` becomes `early_stop_reason`. Then `finish_refusal`: refused returns `{"finished": false, "refused": <message>, "phase": "work"}` with exit 1 and writes nothing; allowed sets status `finished`, writes, and returns the status view plus `"finished": true`. A finished run finishes again with exit 0. |
  | `spend` | `factory run spend --state F TOKENS` | `run_clock_spend` | Adds `tokens` to `tokens_spent`. Error 2 when `tokens` is below 1. Returns `tokens_spent`, `token_budget` and `may_start_worker`. Allowed on a finished run (late reports). |

- MCP tools return the same object with `"exit_code"` added, as `verify_run`
  does (`mcp_server.py:195-197`). The names carry `clock` so they are not
  confused with agent-mcp's `run_start` and `run_status`.
- The resume message is one fixed string with the state path filled in:
  "Automatic watchdog tick for the run with state file <path>. This is not a
  request from the owner and grants no new permission. If you are working,
  ignore it. Otherwise read the state file and resume the run where it
  stopped."
- **Not done here, on purpose:** the issue says to prove the tick on one real
  bulk run before relying on it. That is an owner-side follow-up (see
  Post-merge). Do not wire the tick into any workflow script, cron entry,
  agent-mcp schedule or live run. The README must call the tick unproven. No
  evidence-based finish (#3985). No verification-ledger row. No heartbeat, no
  free-text deadline parsing, no per-helper spend ledger.

## Steps

1. `shared/factory-cli/factory_cli/runclock.py` (new) and `shared/factory-cli/tests/test_runclock.py` (new): write the tests first and keep the failing collection output for the red evidence line. Implement `RunClockError`, `load(path)`, `save(path, state)`, the four pure functions and `operate` exactly as decided above. Tests call the pure functions and `operate` with a fixed `now` (for example `datetime(2026, 1, 1, tzinfo=UTC)`) and a 100-minute run so that 80% is a whole minute: `work` at 79 min 59 s, `wrap-up` at 80 min, `expired` at 100 min; fill refusal in `work` (exit 1, file bytes unchanged), allowed with a reason, allowed without a reason in `wrap-up` and with `fill` off; tick `resume` for `idle` and `errored`, `noop` for `running`, `disarm` for `finished` and for an idle run past its deadline; budget true below, false at and above the cap, true with no cap; exit 2 for a missing file, invalid JSON, a missing field, `true` as `tokens_spent`, a second `start` on the same path, `start` with neither and with both of deadline and minutes, `minutes=10**20`, a deadline without offset, a state path named `run.json.lock`, a state path containing a newline, a `<state>.lock` that is a symbolic link to another file, `mark` on a finished run and a spend of 0, and after each of these the state file has the same bytes as before or is still absent; and two `spend` calls from two threads both counted → verify by `nix develop -c pytest -q shared/factory-cli/tests/test_runclock.py`
   Deps: none
   Traps: stdlib only, and do not import `mcp` or `pydantic` here (`test_mcp_is_imported_only_in_mcp_server_module`, `tests/test_factory_cli.py:1066`). Ruff's baseline (`standards/ruff.toml`) applies: `DTZ` forbids naive datetimes, so use `datetime.now(UTC)` only in the callers and `datetime.fromisoformat` plus a `tzinfo is None` check when parsing; `PTH` wants `pathlib`; `PLR0913` allows 5 arguments, so `operate` takes its options keyword-only with `# noqa: PLR0913 - mirrors the run commands` as `mcp_server.py:169` does; `PLR0911` allows 6 returns and `PLR0912` 12 branches per function, so give each operation its own small function and let `operate` pick one from a dict. `isinstance(True, int)` is true: reject bool explicitly for the integer and number fields. mypy runs `--strict`: type the state as `dict[str, Any]`. Open the lock file with `os.open` and `O_NOFOLLOW` as decided above (this one call is why `PTH` does not apply; if ruff flags it, waive that line with the reason), wrap the descriptor so it is always closed, and never lock the state file itself, because `replace` swaps its inode. Do not create parent directories; a missing parent is an error 2. The plain `python3` on PATH lacks `pydantic`, so run the tests through `nix develop -c`.

2. `shared/factory-cli/factory_cli/__main__.py`: add `from factory_cli.runclock import operate as run_clock_operate` after line 28 (keep isort order); add `_add_run_parser(sub)` directly after `_add_verify_parser` (after line 70) with `run` and the six subcommands above (`dest="operation", required=True`; every subcommand takes `--state` as required; `start` takes `--deadline` and `--minutes` as plain optional arguments (no argparse group; `operate` rejects neither and both with a JSON error), `--minutes`, `--token-budget` and the `spend` positional are `type=int`, `--wrap-up-fraction` is `type=float, default=0.8`; `mark` takes a positional with `choices`); call it after line 129; in `_dispatch_command` (lines 222-236) handle `cmd == "run"` in the same early block as `verify`, before any portal key is resolved: resolve `Path(args.state)` against `rt.cwd or Path.cwd()`, call `run_clock_operate(args.operation, path, datetime.now(UTC), ...)` with the options read by `getattr(args, name, default)`, then share the existing `_emit(json.dumps(result), err=code != 0)` and `return code`. Add CLI tests to `tests/test_runclock.py` that drive `main(["run", ...], cwd=tmp_path, env={}, home=tmp_path)` with `capsys`: start then status, `start` without a deadline and with `--minutes 100000000000000000000` (each exit 2 with a JSON `error` on stderr and no file), a refused finish (exit 1, JSON on stderr), tick, and a relative `--state` landing under `cwd` → verify by `nix develop -c pytest -q shared/factory-cli/tests/test_runclock.py shared/factory-cli/tests/test_factory_cli.py`
   Deps: 1
   Traps: `_dispatch_command` already has 6 `return` statements and a `PLR0912` waiver; a seventh return fails `PLR0911`. Put the run call in a helper `_run_clock(args, rt) -> tuple[dict[str, Any], int]` and reach it from the existing verify block (`if cmd in ("verify", "run"):` with the verify body under `if cmd == "verify":`), so no return is added. If `PLR0915` (50 statements) then fires, move the whole verify-and-run block into one helper instead of adding a waiver. argparse errors already become exit 2 in `main` (lines 331-335). `_portals_for_command` must not be reached for `run`. `factory card run` is a different command; do not touch it. Keep the edit additive: #3985 is likely to add its own lines in the same places.

3. `shared/factory-cli/factory_cli/mcp_server.py`: import `operate as run_clock_operate` after line 27; add a module-level helper `_add_run_clock_tools(server: McpServerProtocol, cwd: Path) -> None` before `build_mcp_server` (line 184) that defines and registers `run_clock_start(state_file, deadline=None, minutes=None, fill=False, token_budget=None, wrap_up_fraction=0.8)`, `run_clock_status(state_file)`, `run_clock_mark(state_file, status)`, `run_clock_tick(state_file)`, `run_clock_finish(state_file, reason="")` and `run_clock_spend(state_file, tokens)`; each resolves `state_file` against `cwd`, calls `run_clock_operate` with `datetime.now(UTC)` and returns `dump_mcp_json({**result, "exit_code": code})`; integer parameters are `StrictInt` (or `StrictInt | None`) like `verify_mutate` (line 199), and `wrap_up_fraction` is pydantic's `StrictFloat`, because the SDK otherwise turns `true` into `1.0`, which would silently remove the wrap-up phase. Call the helper once from `build_mcp_server` after line 236 with `verify_cwd`. In `shared/factory-cli/tests/test_factory_cli.py:1990-2010` add the six names to the pinned set. Add one test to `tests/test_runclock.py` in the style of `test_mcp_binds_to_startup_checkout` (`tests/test_verification.py:165-181`): build the server with a stub, start a run through `run_clock_start`, mark it idle, assert `run_clock_tick` returns `action == "resume"` and `exit_code == 0`, assert that the tool's object without `exit_code` equals the JSON that `main(["run", "tick", "--state", ...])` prints for the same file, and that a tick on a missing file returns `exit_code == 2` → verify by `nix develop -c pytest -q shared/factory-cli/tests/`
   Deps: 1
   Traps: the pinned-set test (`test_factory_cli.py:1990`) fails until the six names are added; change only that set in that file. `run_clock_start` has 6 parameters: add `# noqa: PLR0913` with a reason, as line 251 does. Keep the tools in the helper so `build_mcp_server` gains one statement. The module docstring's tool list (lines 3-6) does not list the verify tools either; leave it. Do not add a path allowlist: run-state files live outside the checkout by design, and the spec accepts that risk because `start` never overwrites and the changing commands validate first. The tools are tested through a stub server like the verify tools; argument validation by the MCP SDK (`StrictInt`) is not exercised by this plan.

4. `NOTICE:8` and `shared/factory-cli/README.md` (end of file, after line 209): in `NOTICE`, after the paragraph ending "revision." on line 8 and before "MIT License", add one paragraph: "The run clock, fill gate, watchdog tick and token budget cap in shared/factory-cli/factory_cli/runclock.py adapt lib/clock.mjs, lib/watchdog.mjs and lib/spend.mjs at the same revision." (wrapped at the file's width). In the README add `## Run clock and watchdog` with: the six commands in one `sh` block, the phases and the 80% default, the fill gate and `--reason`, what the caller does with `resume`, `noop` and `disarm` and with an exit 2, the budget cap and that spend is self-reported, the exit codes, the MCP tool names, and this sentence: "The watchdog tick is unproven: it has not yet revived a real bulk run. Do not rely on it, and do not schedule it for live runs, until the owner has proven it on one bulk run (Factory#3986)." → verify by `grep -c "lib/clock.mjs" NOTICE`, `grep -c "lib/watchdog.mjs" NOTICE` and `grep -c "lib/spend.mjs" NOTICE` (1 each) and `grep -c "tick is unproven" shared/factory-cli/README.md` (1)
   Deps: none
   Traps: do not duplicate the MIT text or the source URL; the existing entry covers the same upstream and revision. #3985 may add its own NOTICE paragraph next to this one: add a paragraph, do not rewrite the existing one. README prose only; no change to other sections.

5. No file: run the full package checks from the repository root, then `graphify update .` → verify by `nix develop -c sh -c 'pytest -q shared/factory-cli/tests/ && ruff check shared/factory-cli && ruff format --check shared/factory-cli && mypy --strict shared/factory-cli/factory_cli'` (all pass; 128 tests passed before this change) and `python3 -I scripts/check_artifact_approvals.py --slug 2026-12-05-3986-run-clock-watchdog`
   Deps: 1, 2, 3, 4
   Traps: do not stage `graphify-out/`; it is not in `files:` and the scope check blocks paths outside it. Do not skip the pre-commit hook (gitleaks). Record each step's result under `### Evidence` and the diff review under `### Review triage`, both inside `## Deviations`, because this repository's approval digest ignores only that section. Never merge the PR.

## Post-merge

1. Owner: prove the tick on one real bulk run before relying on it. Start a run with `factory run start`, let the coordinator's existing loop call `factory run tick` every N minutes, stop the run on purpose once, and confirm that the `resume` message brings it back and that the schedule is removed on `disarm`. Record the result on Factory#3986 or a follow-up issue. Until then the README's "unproven" sentence stays.

## Tests

- `nix develop -c pytest -q shared/factory-cli/tests/` passes, including the new `test_runclock.py` and the widened tool-name set.
- `nix develop -c ruff check shared/factory-cli`, `ruff format --check shared/factory-cli` and `mypy --strict shared/factory-cli/factory_cli` pass (the CI job in `.github/workflows/contracts.yml:172-178` runs the same four).
- `python3 -I scripts/check_artifact_approvals.py --slug 2026-12-05-3986-run-clock-watchdog` passes.
- By hand, once, with the branch's code: `d=$(mktemp -d)`, then from `shared/factory-cli` run `nix develop -c python3 -m factory_cli run start --state "$d/run.json" --minutes 100 --fill`; `... run finish --state "$d/run.json"` exits 1, and with `--reason "queue empty"` exits 0.

## Rollback

Revert the PR. The module has no caller outside the new commands and tools,
nothing persistent is migrated, and existing run-state files are plain JSON
that nothing else reads.

## Draft review

Codex (`codex exec --sandbox read-only`, reviewer contract), 2026-12-05.

Round 1: NOT READY, 4 findings, all marked CONFIRMED by the reviewer.

- F1 (high) `<state>.lock` can itself be another run's state file, so a
  replace swaps the locked inode and a spend update can be lost. Fixed: a
  state path ending in `.lock` is refused; step 1 tests it.
- F2 (high) a huge `minutes` raises `OverflowError` outside the exit-2
  contract, and argparse errors print usage text, not JSON. Fixed:
  `operate` catches `OverflowError`; deadline and minutes are plain options
  checked in `operate`; the plan now states that remaining argparse syntax
  errors exit 2 with usage text like every other `factory` command; steps 1
  and 2 test both paths.
- F3 (medium) the checks did not compare CLI and MCP tick payloads, did not
  go through the MCP SDK, and checked unchanged bytes only for the fill
  refusal. Fixed in part: step 3 compares the full tick payloads and step 1
  asserts unchanged or absent state after every rejected write. Not taken:
  a test through the MCP SDK; the existing verify tools are tested with the
  same stub and the plan now says SDK validation is not exercised.
- F4 (medium) the NOTICE grep passed without `lib/spend.mjs`, and the smoke
  test used a fixed `/tmp` path. Fixed: three greps; `mktemp -d` and the
  branch's module.
- The reviewer left "128 tests passed" unverified (it only collected them).
  The planner ran the suite, ruff and mypy through `nix develop` on
  `c181055`: 128 passed, no findings.

Round 2 (final): NOT READY, 4 findings, all marked CONFIRMED by the reviewer.
The fixes below were made after it and have not been reviewed again; the
diff review covers them.

- F1 (blocking) a `<state>.lock` that is a symbolic link could still lock
  another run's inode. Fixed: the lock is opened with `O_NOFOLLOW`; step 1
  tests it.
- F2 (blocking) the approved spec promised one JSON object for all bad
  input, while argparse syntax errors print usage text. Fixed by narrowing
  the contract in the open: the spec was amended to name the argparse
  exception and approved again before this plan was approved.
- F3 (blocking) the MCP SDK coerces `true` to `1.0` for `wrap_up_fraction`.
  Fixed: the tool parameter is `StrictFloat`. Not taken: a regression
  through the real SDK. The package supports `mcp` 1.x and 2.x behind one
  protocol and has no SDK-level test harness today; adding one is larger
  than this issue. The risk that remains is that SDK validation of the new
  tools is untested here.
- F4 (blocking, new) a state path with a newline is reported differently by
  the CLI and the MCP serializer. Fixed: paths with control characters are
  refused; step 1 tests it.

## Deviations

- Step 1 check: `pytest -q shared/factory-cli/tests/test_runclock.py` run alone
  from the repository root cannot import `factory_cli` (only
  `test_factory_cli.py` puts the package on `sys.path`; `test_verification.py`
  alone fails the same way on `main`). The file follows `test_verification.py`
  and adds no path code. Run alone it is checked from the package directory:
  `cd shared/factory-cli && nix develop -c python -m pytest -q tests/test_runclock.py`.
  Together with the rest of the directory the plan's command works unchanged.
- Step 1, small additions inside the approved decisions: the changing commands
  read the state file once before they open the lock, so a mistyped path leaves
  no `.lock` file behind; `start` checks that the parent directory exists
  before it opens the lock (clearer error, same exit 2); `start` also refuses
  a state path that is a dangling symbolic link; `operate` refuses a `now`
  without an offset and an unknown operation with error 2. Fields other than
  the eight are kept and ignored.
- Step 2: adding the `_add_run_parser(sub)` call made `build_parser` 51
  statements (`PLR0915`, limit 50). Instead of a waiver, the existing
  `_add_verify_parser(sub)` call became `_add_local_parsers(sub)`, a
  two-line helper that calls both. `_dispatch_command` gained no return and
  no waiver. The import also takes `MARKS` for the `mark` choices. The step's
  check lists `test_factory_cli.py` first, for the import reason above.
- After the PR opened: CodeQL flagged `tick.pop("exit_code")` inside an
  `assert` in `test_runclock.py` (side effect in an assert). The pop moved to
  its own line; the test checks the same values.
- After review of PR #4003, step 1 opens the state with `O_NONBLOCK` and
  `O_NOFOLLOW` and checks the opened descriptor is a regular file. Writers
  repeat that read under the sidecar lock. Finish reasons follow the approved
  string rule again. The state file preserves nonblank reasons verbatim and
  the status view strips control characters for CLI and MCP parity. The README
  now says the same.
- Review regressions for steps 1 and 3 cover a FIFO without a writer, a state
  swapped to a symbolic link during lock contention, exclusive locking during
  spend writes, the exact watchdog message, the deadline at a wrap-up fraction
  of 1, and rejection of a JSON boolean by the registered FastMCP validator.
- After the PR's hub pytest check failed: `test_runclock.py` imported
  `mcp.server.fastmcp` at module level, and CI resolves `mcp>=1.0,<3.0` to
  mcp 2.x, which has no such module, so the whole suite stopped at collection.
  The JSON-boolean test now builds its server with the package's own
  `_create_mcp_server`, which picks `MCPServer` (2.x) or `FastMCP` (1.x), and
  expects any exception naming `wrap_up_fraction`. Checked on mcp 2.3.0 and
  1.30.0: 53 passed each. No production code changed.

### Evidence

- Step 1 red: `cd shared/factory-cli && nix develop -c python -m pytest -q tests/test_runclock.py`
  before `runclock.py` existed: `ModuleNotFoundError: No module named
  'factory_cli.runclock'`, 1 error during collection, exit 2.
- Step 1 green: the same command: 41 passed, exit 0. From the root:
  `nix develop -c pytest -q shared/factory-cli/tests/`: 169 passed, exit 0;
  `ruff check shared/factory-cli`, `ruff format --check shared/factory-cli`
  and `mypy --strict shared/factory-cli/factory_cli`: exit 0 each.
- Step 2: `nix develop -c pytest -q shared/factory-cli/tests/test_factory_cli.py
  shared/factory-cli/tests/test_runclock.py`: 132 passed, exit 0; ruff check,
  ruff format --check and mypy --strict as above: exit 0 each.
- Step 3: `nix develop -c pytest -q shared/factory-cli/tests/`: 174 passed,
  exit 0; ruff check, ruff format --check and mypy --strict: exit 0 each. Not
  in the plan, run once by hand: the six tools through the real SDK in the
  dev shell (`mcp.server.fastmcp.FastMCP`, `list_tools` and `call_tool`).
  All six are listed; `wrap_up_fraction: true` and `minutes: true` are
  rejected by the SDK's validation; start, refused finish (`exit_code` 1),
  spend and tick return the same objects as the CLI.
- Step 4: `grep -c` for `lib/clock.mjs`, `lib/watchdog.mjs` and
  `lib/spend.mjs` in `NOTICE`: 1 each; `grep -c "tick is unproven"
  shared/factory-cli/README.md`: 1.

- Step 5: 174 passed before the diff review; ruff check, ruff format --check,
  mypy --strict and `check_artifact_approvals.py --slug`: no findings.
  `graphify update .` was not run: the worktree's graph is not staged and
  the run was told to save tokens.
- After the review fixes: `cd shared/factory-cli && nix develop -c python -m
  pytest -q tests/test_runclock.py`: 47 passed; ruff check, ruff format
  --check and mypy --strict: no findings.
- PR #4003 review fixes: `nix develop -c env PYTHONPATH="$PWD/shared/factory-cli"
  python -m pytest shared/factory-cli/tests/test_runclock.py -q`: 53 passed.
  Removing the exclusive `flock` in memory made the spend-lock test fail.
  Ruff check and format passed on both Python files, and
  `python scripts/ratchet_lint.py --base origin/main --package shared` passed.

### Review triage

Codex diff review, round 1 (NOT READY), four findings, all confirmed and fixed
in `runclock.py` with one regression test (`test_review_findings_stay_fixed`
and an added case in the repeat-finish test):

1. `start` could overwrite a file another program created between the
   existence check and the write. Fixed: `start` now publishes the new file
   with `os.link`, which fails when the path exists.
2. A repeated `finish` ran the fill gate again and could return exit 1 after a
   clock step back. Fixed: a finished run returns its view with exit 0 before
   the gate and writes nothing.
3. A state file nested too deep (`RecursionError`) and a counter too large to
   write (`ValueError`) escaped `operate`. Fixed: both return a JSON error
   with exit 2.
4. A control character in the reason was kept by the CLI and dropped by the
   MCP serializer. The initial refusal was superseded by stripping controls
   in the status view while preserving the string in the state file.

Codex diff review, round 2 (NOT READY; round 1 fixes 1-3 confirmed), three
findings:

1. Confirmed, fixed: the control-character check missed U+0080 to U+009F,
   which the MCP serializer also drops. The path check and reason output
   filter cover the same ranges as `transport._CONTROL_RE`.
2. Confirmed, fixed: through a symbolic link, `load` read the target but
   `save` replaced the link. Every operation now refuses a state path that is
   a symbolic link (`start` already did). README says so.
3. Confirmed, fixed after review of PR #4003: finish reasons and stored state
   follow the approved string rule.

Round 2 was the last review round allowed; its fixes were checked by tests
only (47 passed in `test_runclock.py`; ruff, format and mypy clean).

Not changed: the MCP SDK accepts the whole number `1` for `wrap_up_fraction`
(reviewer's note, not a finding); the value is still validated as a fraction.
