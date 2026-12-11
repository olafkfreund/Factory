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

## Finish check

```sh
factory finish check 2026-12-05-3985-finish-gate
factory finish check 2026-12-05-3985-finish-gate --summary
```

The check reads `plan/<slug>.md` and the verification ledger from the commit at
`HEAD` only and writes nothing. It exits 0 when clean, 1 with blockers and 2 on
an error; `--summary` prints the generated markdown. `--base` (default
`origin/main`) names the commit the ledger is compared with.

Each numbered step needs an evidence line `- <step>: ...` that carries at least
one checkable form: a command in backticks followed by `→` or `->` and its
result, the hash of a commit in the repository, the path of a file in the
commit, or a number such as `exit 1.` or `33%`.

Blockers are: no steps or steps not numbered 1 to n, a step with no evidence
line or only uncheckable or `red` evidence, a declared review finding that is
missing, a finding without a valid outcome (`fixed (...)`, `rejected: ...` or
`deferred: #<issue>`), findings without a round line, a deferred `[blocker]`
finding, and any ledger problem such as `stale` or `never-red`. Uncheckable
lines beside checkable ones are warnings.

The stdio MCP tool `finish_check` takes only a slug and compares with
`origin/main`. It returns the summary as a list of lines. The artifact gate prints the same result as a report-only
section.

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
