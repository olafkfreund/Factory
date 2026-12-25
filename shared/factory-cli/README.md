# `factory` CLI and MCP Front Door (`shared/factory-cli`)

`factory` is the unified command-line and stdio MCP entry point for the four
Factory portals (PFactory, AIFactory, TFactory, CFactory).

## Installation

### NixOS / Nix Flakes

Build or run directly from the Factory repository root:

```bash
nix build .#factory-cli
./result/bin/factory --help

nix run .#factory -- --help
```

### Non-NixOS (`uv`)

Install from the local package directory (all required `factory_common` modules
are vendored under `factory_cli/_vendor/factory_common`):

```bash
uv tool install --force ./shared/factory-cli
factory --help
```

## Configuration and Keys

### Portal URLs

For each portal (`pfactory`, `aifactory`, `tfactory`, `cfactory`), the base URL
is resolved in order:

1. Environment variable: `PFACTORY_API_URL`, `AIFACTORY_API_URL`,
   `TFACTORY_API_URL`, `CFACTORY_API_URL`.
2. `~/.config/factory/config.toml` under `[portals.<portal>] url = "..."`.
   This configuration file holds URLs only; never store API keys in it.
3. Defaults:
   - `https://pfactory.freundcloud.org.uk`
   - `https://aifactory.freundcloud.org.uk`
   - `https://tfactory.freundcloud.org.uk`
   - `https://cfactory-mcp.freundcloud.org.uk`

Only `https://` URLs or `http://` URLs whose host resolves exclusively to a
loopback IP address (`127.0.0.0/8`, `::1`) are permitted; loopback `http://`
ignores environment HTTP proxies. URLs with userinfo (`user:pass@host` or
`user@host`), query strings or fragments on configured base URLs, and HTTP
redirects are rejected.

### API Keys

For PFactory, AIFactory, and TFactory, keys are resolved in order:

1. `$<PORTAL>_MCP_KEY`
2. `~/.<portal>/.mcp-key`
3. `$<PORTAL>_API_TOKEN_FILE` (path to token file)
4. `~/.<portal>/.token`

For CFactory, keys are resolved in order:

1. `$CFACTORY_API_KEY`
2. `~/.cfactory/.mcp-key`
3. `~/.cfactory/.token`

Loaded key values and recognized secret patterns are redacted from all CLI and
MCP outputs and error messages.

## Commands

### `factory doctor`

Inspects every portal's resolved URL, key source name (never the value), key
kind (`acw` vs `legacy`), health version (`/api/health`; CFactory `/health`),
and a protected read (`/api/mcp-stdio/projects`; CFactory `/api/workitems`):

```bash
factory doctor
```

Notes reported by `doctor`:

- A legacy shared token on PFactory can only run `factory submit --dry-run`;
  live contract emission requires a user `acw_` key.
- A CFactory key has a tenant-wide view across work items.

### `factory mcp-config` and `factory mcp`

Print the secret-free MCP server configuration entry (`command: "factory"`,
`args: ["mcp"]`) for Claude Code, Codex, or Antigravity (`agy`):

```bash
factory mcp-config claude
factory mcp-config codex
factory mcp-config agy
```

Pass `--write` to merge the `factory` entry into the agent's configuration file
(`.mcp.json` for Claude, `~/.codex/config.toml` for Codex, and the user's agy
`config/mcp_config.json` for `agy`). If an entry already exists, `--write`
refuses unless `--force` is also passed. When modifying an existing file,
`factory mcp-config --write` writes a `.bak` backup with mode `0600` and
atomically replaces the target while preserving its file mode.

To launch the stdio MCP server directly (exposing `factory_submit`,
`factory_test`, `factory_status`, and `factory_doctor`):

```bash
factory mcp
```

Note: `factory_submit` defaults to `dry_run=true` over MCP. A dry-run submission
still ingests the approved triple and records an approval on the PFactory
session before running `emit-contract` with `dry_run=true` (so no downstream POST
is sent to AIFactory).

### `factory submit`

Verify a committed, approved `intent/<slug>.md`, `spec/<slug>.md`, and
`plan/<slug>.md` triple in a SHA-1 git worktree, ingest it into PFactory,
record user approval, and emit a signed task contract to AIFactory:

```bash
factory submit <slug | plan/<slug>.md> [--base REF] [--project ID] [--dry-run]
```

Exit codes:

- `0`: Contract emitted (or assembled in `--dry-run`) with `contract_result.ok`.
- `1`: Portal 4xx rejection or readiness hard failure.
- `2`: Local precondition failure (missing file, uncommitted change, missing
  `draft` to `approved` commit transition, edit after approval, SHA-256 repo).
- `3`: Outcome unknown (timeout, disconnect, 5xx after emit was sent, or
  PFactory `outcome="unknown"`). Reconcile with `factory status pf:<session>`.

### `factory test`

Extract verification bullets from `spec/<slug>.md` (`## Verification`) or a
criteria file, rewrite them as `## Acceptance Criteria` (`AC1..ACn`), and
schedule a TFactory verification run without auto-registering unknown projects:

```bash
factory test --project ID (--spec SLUG | --criteria FILE) --branch B [--pr N]
```

### `factory status`

Follow status by portal identifier or correlation key:

```bash
factory status pf:<session-id>
factory status af:<task-id>
factory status tf:<project-id>/<spec-id>
factory status <correlation-key>
```

### `factory approve`, `reject`, `retry`, `archive` and `card`

```bash
factory approve pf:<session-id> | af:<task-id>
factory reject pf:<session-id> | af:<task-id> --feedback TEXT
factory retry af:<task-id> | tf:<project-id>/<spec-id>
factory archive af:<project-id>:<spec-id> | tf:<project-id>/<spec-id>
factory card create <title> [--card-key K] [--tier low|medium|hard] [--status S]
factory card move <card-key> <status>
factory card list [--status S] [--tier T]
factory card run <card-key>
```

Exit codes are 0 done, 1 refused, 2 local precondition and 3 not done or not
known; read `factory status` or the card before repeating a command that exits 3.
The MCP tools report the same `outcome`. A portal that accepts a request can
still start nothing, and that is not reported as `ok`:

- `approve af:` exits 3 when the plan is approved but no build was started, or
  the task was delegated but Copilot was not assigned. A queued build is `ok`.
  The approval is recorded: do not approve again, start it from the task page.
- `retry` exits 3 when the task was recovered but not restarted. A queued task
  keeps its place and is `ok`.
- `card run` exits 1 when the stage was refused, and 3 when the portal did not
  answer or failed, or the card changed during the dispatch (the stage may or
  may not have been accepted). After a failed dispatch CFactory leaves the card
  blocked.
- `card create` and `card move` to `ready` exit 3 when the card is saved but
  comes back `blocked`. A `ready` card with no tier is saved but not dispatched,
  and exits 0. So does a `move` that CFactory refuses without blocking the card
  (a stop still running, or another send of the same stage): read the card.

A task held by AIFactory's content scan is refused by `approve`: read the
findings and approve on the task page.

## Finish check

`factory finish <slug> [--base origin/main]`, and the read-only MCP tool
`finish_check`, judge `plan/<slug>.md` as committed at `HEAD`. They write and
run nothing.

Each step under `## Steps` needs at least one `- <n>: <item>` line under an
Evidence heading, where `<item>` is:

- `ledger <id>`: a verification ledger row that holds, was run on a commit of
  this change and covers a file the change touches; or
- a commit SHA (7-40 hex) of this change that touches a file the change still
  changes. Files under `intent/`, `spec/`, `plan/` and `verify/` do not count.

Commands, numbers and paths are quoted as written and close nothing. A cited
item that fails these rules is refused even when another line closes the step,
and so is an item that starts like a citation (`ledger`, or a hex SHA) but has
more text.

Limits, also printed in the summary:

- Only ledger rows go stale; a commit citation does not, so one commit may close
  every step even if its files change later.
- `- O<n>:` outcome lines are listed and not gated.

A plan with no `<n>. ` line under Steps is refused, and so is a top-level
`<n>)` or bullet line there. A `fixed (...)` or `rejected: ...` outcome needs
text; the text of a fix is quoted and not checked.

Also refused: untriaged review findings, any other non-blank line under Review
triage, a round recorded twice, a listed reviewer with no round (`reviewers:`
must be a block list), an unclosed code fence, and ledger rows touched by the
change that do not hold. Steps end at the next heading of the same or a higher
level. The command and the MCP tool (not the gate) also refuse uncommitted
changes to tracked files, `graphify-out/` excepted.

Exit 0 prints the summary, for the PR body or a verdict (the MCP tool returns it
as a list of lines). Exit 1 lists the
blockers and prints no summary. Exit 2 means no verdict. Run it before the
merge: after a rebase, update the cited commits and rerun the ledger rows.
The artifact gate shows the first 20 blockers as an advisory section, with a
count of the rest, and does not change its verdict. A commit or a ledger row shows that something was done or
checked, not that it is right; review stays the last check.

## Verification ledger

Run these commands from a trusted Git checkout:

```sh
factory verify status
factory verify cover scripts/check_artifact_approvals.py
factory verify run approved-artifact-integrity --note 'Reviewed the checker and its failing control'
```

Commit the selected rule, its red proof, and covered changes before running the
check. The command runs the committed snapshot with a temporary home and a
minimal environment. Local check commands have ordinary user process
permissions, so use this command only with trusted checkouts. Commit the
updated ledger and appended history after a run. The GitHub check validates
records and binds them to the covered source. Executable-bit changes alone
are outside the coverage hash.

The stdio MCP server binds `verify_status`, `verify_cover`, and `verify_run` to
its startup checkout. The run tool returns its result and exit code.

Run the mutation pilot with `factory verify mutate approved-artifact-integrity`
or the stdio tool `verify_mutate`. Both accept a budget of 1–32 candidates
(default 16) and an unsigned 32-bit seed (default 0). The checker gets up to
five seconds per run within a 60-second pilot, including snapshot preparation.
The score divides attributable kills by the total of kills and survivors.
Invalid runs and timeouts are reported separately. The score is informational.

A qualifying kill writes red evidence under `verify/red/`. Commit the new proof,
then run `factory verify run` again to refresh the ledger against that proof.
The writer lock coordinates ledger commands. Avoid editing covered files, the
ledger or the proof while the pilot runs. Hosted CI reads evidence records.

## Bounded state models

Run `factory verify model-check scripts/models/artifact-approval.json` or call
the bound stdio tool `model_check` with that path as `model_file`. Both use
the same committed checkout and accept lower `states`, `transitions`, `depth`
and `seconds` limits. The defaults are 20,000 states, 250,000 attempts, depth
64 and 30 seconds of exploration and progress analysis. Use only a trusted
local checkout with committed model inputs.

An exhaustive result covers the reachable graph of the specified finite model.
It reports any counterexample with the shortest failing prefix and a repeating
walk for progress failures. An incomplete search reports bounded and leaves
progress undecided. For the approval model, progress assumes the bodies stop
changing and continuously available approval stages eventually run.

Ad hoc reports do not write evidence. Use `factory verify run
model-artifact-approval --note "Reviewed the committed approval model"`
to record the default-bound run in the ledger. Each model has a separate
committed red control. Hosted checks read the committed evidence as data.

## Run clock and watchdog

An unattended bulk run keeps its clock in one JSON run-state file. Each
command reads the file, answers with one JSON object and exits. Nothing runs
in the background, and no portal key is needed.

```sh
factory run start --state run.json --minutes 480 --fill --token-budget 2000000
factory run status --state run.json
factory run mark --state run.json idle
factory run tick --state run.json
factory run spend --state run.json 15000
factory run finish --state run.json --reason 'queue empty'
```

`start` takes `--deadline` (an ISO 8601 time with an offset) or `--minutes`,
and never overwrites an existing file. A `finish` reason is stored as
given; the status view strips control characters (a line break, for example),
so the CLI and MCP show the same text. A state path that is a symbolic link is refused too. A relative `--state` path is resolved
against the working directory. Keep the file outside the checkout. A
`<state>.lock` file appears beside it and stays there.

A run has three phases: `work`, then `wrap-up` once 80% of the time between
start and deadline has passed (`--wrap-up-fraction` changes this), then
`expired` at the deadline. `status` reports the phase, `seconds_left` and
`may_start_worker`.

With `--fill`, `finish` is refused during the `work` phase: the run was asked
to use its time. Finish early only with `--reason`, which is stored in the
file. From `wrap-up` on, and without `--fill`, `finish` needs no reason.

`mark` records what the coordinator is doing: `running`, `idle` or `errored`.
`tick` is the watchdog. It changes nothing and returns an `action`:

- `resume`: the run is idle or errored and has time left. Send the returned
  `message` to the coordinator.
- `noop`: the run is working. Do nothing.
- `disarm`: the run is finished or past its deadline. Remove the schedule
  that calls `tick`.

The watchdog tick is unproven: it has not yet revived a real bulk run. Do not rely on it, and do not schedule it for live runs, until the owner has proven it on one bulk run (Factory#3986).

`spend` adds tokens to `tokens_spent`. Once the spend reaches
`--token-budget`, `may_start_worker` is false: start no new worker. Spend is
self-reported, so the cap only holds if every worker's use is reported.

Exit codes: 0 success; 1 `finish` refused by the fill gate; 2 bad input or a
missing or invalid run-state file. After an exit 2 from `tick`, keep the
schedule and report the error: do not resume and do not disarm on a state
that could not be read. The error is a JSON object with `error` on stderr,
except for argument syntax errors, which print the usual usage text.

The MCP tools `run_clock_start`, `run_clock_status`, `run_clock_mark`,
`run_clock_tick`, `run_clock_finish` and `run_clock_spend` return the same
objects with `exit_code` added. Their relative paths are resolved against
the directory the server started in. Over MCP, `wrap_up_fraction` must be a
decimal number such as `1.0`.
