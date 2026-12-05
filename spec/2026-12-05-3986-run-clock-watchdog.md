---
status: approved
approved_digest: ca8eb61bd54fbc65
intent_digest: 5891b931bc2a1756
issue: 3986
intent: intent/2026-12-05-3986-run-clock-watchdog.md
---

# Spec: run clock, fill gate and watchdog for unattended bulk runs

## Design

One new standard-library module, `shared/factory-cli/factory_cli/runclock.py`,
holds all the logic. It is wired the way the verify commands are: a `factory
run` subcommand group in `factory_cli/__main__.py` (next to
`_add_verify_parser`) and matching tools in `factory_cli/mcp_server.py`
(`build_mcp_server`). Nothing runs in the background. Every command reads the
state file, answers, and exits.

### Run-state file

A JSON object at a path the caller supplies (`--state FILE`; a relative path
is resolved against the working directory, for MCP the server's start
directory). A bulk run keeps it next to its other run files, usually outside
the checkout.

| Field | Type | Meaning |
| ----- | ---- | ------- |
| `started_at` | ISO 8601 with offset, UTC | when `start` ran |
| `deadline` | ISO 8601 with offset, UTC | end of the run's time, after `started_at` |
| `wrap_up_fraction` | number, above 0 and at most 1, default 0.8 | share of the time that is work |
| `fill` | boolean, default false | the fill gate is on |
| `status` | `running`, `idle`, `errored` or `finished` | what the caller last observed |
| `token_budget` | integer of 0 or more, or null | cap on tokens; null means no cap |
| `tokens_spent` | integer of 0 or more | sum of reported spend |
| `early_stop_reason` | string, default empty | why the run may finish in the work phase |

A file that is missing, is not a JSON object, lacks a field or holds a value
outside these rules is an error. No command guesses a default for a damaged
file, because the file holds the deadline.

Writes go to a temporary file in the same directory and replace the state
file, so a reader never sees half a file. Commands that change the file
(`start`, `mark`, `finish`, `spend`) hold an exclusive `fcntl.flock` on
`<state file>.lock` for the read-change-write, so two workers reporting spend
at once do not lose an update. `status` and `tick` only read and take no lock.
A state path is refused when its file name ends in `.lock` or it contains a
control character, and a lock file that is a symbolic link is refused.

### Pure functions

Each takes the loaded state, and `now` as a parameter where time matters, so
tests need no clock patching.

- `phase(state, now)` returns `expired` when `now >= deadline`; `wrap-up`
  when `now >= started_at + (deadline - started_at) * wrap_up_fraction`;
  otherwise `work`. A `now` before `started_at` is `work`.
- `finish_refusal(state, now)` returns a message when `fill` is true, the
  phase is `work` and `early_stop_reason` is empty after stripping; otherwise
  `None`.
- `tick_action(state, now)` returns `disarm` when the status is `finished` or
  the phase is `expired`; else `resume` when the status is `idle` or
  `errored`; else `noop`. Disarm is checked first.
- `may_start_worker(state)` is false when `token_budget` is not null and
  `tokens_spent >= token_budget`; otherwise true.

### Commands

All print one JSON object. Exit code 0 is success, 1 is a finish refused by
the fill gate, 2 is bad input or a missing or invalid state file (the same
value as `EXIT_PRECONDITION`). Errors go to stderr like the verify commands.
The one exception is argument syntax that argparse itself rejects (a missing
`--state`, a word where a number belongs): that exits 2 with argparse's usage
text, as every other `factory` command does.

| CLI | MCP tool | Behaviour |
| --- | -------- | --------- |
| `factory run start --state F (--deadline ISO \| --minutes N) [--fill] [--token-budget N] [--wrap-up-fraction X]` | `run_clock_start` | Creates the file with status `running` and zero spend. Refuses if the path exists. `--deadline` must carry an offset and be in the future; `--minutes` is a positive integer. |
| `factory run status --state F` | `run_clock_status` | The state plus `phase`, `seconds_left` and `may_start_worker`. Read-only. |
| `factory run mark --state F {running,idle,errored}` | `run_clock_mark` | Records what the caller observed. Refused once the run is `finished`. |
| `factory run tick --state F` | `run_clock_tick` | `action` (`resume`, `noop` or `disarm`), `reason`, `phase`, `status`, `may_start_worker`, the absolute `state_file`, and for `resume` a fixed `message`. Read-only. |
| `factory run finish --state F [--reason TEXT]` | `run_clock_finish` | Stores a non-empty `--reason` as `early_stop_reason`, then asks the fill gate. Refused: exit 1, `finished: false` and the refusal text; a refused call writes nothing. Allowed: status becomes `finished`. Finishing a finished run succeeds. |
| `factory run spend --state F TOKENS` | `run_clock_spend` | Adds a positive integer to `tokens_spent`; returns the totals and `may_start_worker`. |

The MCP tools return the same object with an added `exit_code`, as
`verify_run` does. The tool names carry `clock` so they are not confused with
agent-mcp's own `run_start` and `run_status`.

The resume `message` says that the tick is automatic, is not a request from
the owner, grants no new permission, and that the run should continue from
the named state file. This follows upstream's tick prompt.

`mark` is the one command beyond the issue's four features. Without it
nothing can set `idle` or `errored`, and the tick could never answer
`resume`. The caller's outer loop sets it from what it already knows (for
example an agent-mcp run status).

### How a caller uses it

The coordinator runs `start` once. Its existing loop, cron entry or agent-mcp
schedule calls `tick` every N minutes and acts on `action`: on `resume` it
sends `message` to the run, on `disarm` it removes its own schedule, on an
error exit it keeps the schedule and reports. Before starting a worker it
reads `may_start_worker`; workers or the coordinator report tokens with
`spend`. The run ends with `finish`.

### Not done here

- **The tick is unproven.** The issue requires proving it on one real bulk run
  before relying on it. That run is an owner-side follow-up. This change does
  not wire the tick into any live run, workflow script, cron or agent-mcp
  schedule, and the README says so.
- No evidence-based finish; that is #3985.
- No verification-ledger row for the new module.

### Attribution

`NOTICE` gets one paragraph under the existing 100x-engineer-skill entry (same
revision, same MIT text) naming `lib/clock.mjs`, `lib/watchdog.mjs` and
`lib/spend.mjs`. `shared/factory-cli/README.md` gets a short "Run clock and
watchdog" section.

## Alternatives rejected

- **Port the JavaScript as it is, or call it from Node.** The coordinator
  asked for Python in the factory CLI and MCP server; a second runtime for
  some 150 lines is not worth it.
- **A daemon, systemd timer or scheduler inside Factory.** The issue forbids a
  new scheduler, and every agent host already has a loop or cron.
- **Detect a dead run from a stale heartbeat.** A run that died cannot mark
  itself idle, so this looks attractive. It adds a second timer and a
  threshold to tune, and the caller's loop already knows the run's state.
  Reconsider after the proving run.
- **Upstream's reserve of 10% capped at 60 minutes.** The issue asks for
  wrap-up at about 80%. One fraction, stored in the file, covers both.
- **Parse deadlines from free text ("5pm", "for 10 hours").** Callers are
  agents and scripts; an ISO time or a number of minutes is enough.
- **A per-helper spend ledger (`helpers.jsonl`).** The cap needs one total.
- **A fixed state path inside the checkout.** Bulk-run files live in a
  scratch directory, and several runs can share one checkout.

## Risks

- **Unproven revival.** The tick may not revive a run in practice (a host
  that sleeps, a loop that died with the run). Nothing depends on it until
  the owner's proving run.
- **Status is only as good as the caller.** If nobody calls `mark`, the tick
  answers `noop` for a dead run until the deadline, then `disarm`.
- **Spend is self-reported.** A worker that reports nothing is not counted, so
  the total is a floor and the cap can be passed.
- **Wall-clock time.** A wrong system clock moves the phase. The functions
  take `now`, so this is the caller's clock and nothing more.
- **File writes at a caller-chosen path, including over MCP.** `start` never
  overwrites an existing path, and the changing commands refuse a file that
  is not a valid run state. A `<file>.lock` sidecar is left next to it.
- **Overlap with #3985** in `__main__.py`, `mcp_server.py` and `NOTICE`. The
  edits are additive: one parser helper, one dispatch branch, one tool
  registration helper, one paragraph.
- No host, service or cluster is touched.

## Verification

- `shared/factory-cli/tests/test_runclock.py` shows the phase is `work` just before 80% of the time, `wrap-up` at exactly 80%, and `expired` at the deadline.
- With `fill` on, `factory run finish` in the work phase exits 1 and leaves the status unchanged; with `--reason` it exits 0 and the status is `finished`.
- With `fill` off, or in wrap-up, `factory run finish` exits 0 without a reason.
- `factory run tick` answers `resume` for an idle and for an errored run, `noop` for a running one, and `disarm` for a finished run and for an expired one.
- `may_start_worker` is true below the budget, false once `factory run spend` brings `tokens_spent` to the budget, and true when there is no budget.
- A missing or damaged state file, a second `start` on the same path and a non-positive spend each exit 2 and write nothing.
- The MCP server registers `run_clock_start`, `run_clock_status`, `run_clock_mark`, `run_clock_tick`, `run_clock_finish` and `run_clock_spend`, and a tick through the tool matches the CLI.
- `pytest -q shared/factory-cli/tests/`, `ruff check shared/factory-cli`, `ruff format --check shared/factory-cli` and `mypy --strict shared/factory-cli/factory_cli` pass.
- `NOTICE` names the three upstream files and the README states that the tick is unproven.
