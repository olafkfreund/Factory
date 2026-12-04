---
status: approved
approved_digest: 0e99c65301674544
intent_digest: 319ec5226bba05b2
issue: 3982
intent: intent/2026-12-03-3982-verification-ledger.md
---

# Spec: Keep verification evidence current with the code it covers

## Design

- Implement one Python ledger in the existing `shared/factory-cli/factory_cli` package. The CLI exposes `factory verify status`, `factory verify cover <path>`, and `factory verify run <id> --note <reason>`. The existing stdio MCP server exposes `verify_status`, `verify_cover`, and `verify_run` through the same implementation. Operations use the Git checkout from the invocation directory. MCP callers supply property IDs and paths for lookup, with the checkout selected by the server's working directory. A coverage lookup without a matching property returns `NO RULE`.
- Keep the current property records in `verify/ledger.tsv` with fields `id, kind, property, covers, covers_hash, command, level, red, status, checked_at, commit`. Keep an append-only `verify/history.tsv` with the property ID, rule identity, covered hash, tested commit, timestamp, result and operator note. The rule identity covers the property definition, command, assurance level and red-evidence reference. Each property names the spec that defines it through a linked plan and the `red` field points to committed evidence of a nonzero check against a known failing case. Match that evidence to the property and command. Seed one hub property with genuine failing and passing evidence. Automated mutation and model checking follow in #3983 and #3984.
- Compute the coverage hash with SHA-256 over sorted repository-relative file paths and bytes using unambiguous length framing. Coverage accepts explicit files and directory prefixes with at least one tracked match. Validate paths and exclude symlink traversal, Git metadata and the ledger's own records. A covered edit, addition, deletion or changed rule invalidates its proof. An untracked file in a covered directory enters scope when added to Git. Local status reads the checkout, so an unstaged edit to a tracked file can make a row stale.
- A local run checks the tracked code as committed in the selected checkout, with the recorded command executed as an argument vector. Run on a temporary copy of that commit with a short timeout, temporary home and an explicit minimal environment that carries no ambient credentials. Only use this execution entry point with trusted checkouts. Treat a working tree whose covered content or rule differs from the tested commit as stale until the relevant source changes are committed and checked. A successful run and a meaningful note advance the evidence together. Failure records the property as broken, and a concurrent change must be detected before saving. Require JSON with the literal boolean `exhaustive: true` in successful exhaustive runs. Bounded, absent or malformed structured output cannot satisfy an exhaustive claim.
- Add a read-only hub PR check for changed `scripts/` and `shared/` code or changed ledger data. Check properties matched by paths in the base or head, including removed covered paths. Refuse invalid, broken, stale or never-red affected rows, rewritten history, or removal of an existing rule during the pilot. Uncovered paths remain eligible for `NO RULE` lookup and do not block CI. Use read-only workflow permissions and validate the checked-in evidence as data. CI does not execute a ledger command from a PR. The first PR introduces the workflow without changing branch protection.
- Attribute the upstream MIT reference in a NOTICE entry pinned to the source revision. Keep property definitions and their evidence discoverable through the existing spec and plan artifacts.

## Alternatives rejected

- Store the outcome only in the plan. A static plan can keep reporting a passing check after its covered code changes.
- Execute ledger commands in hosted PR validation. PR-controlled commands would cross the CI trust boundary.
- Require coverage for every changed file in the pilot. This would force blanket or superficial properties before the ledger has been exercised on a real check.

## Risks

Evidence can be written by repository authors. It is reviewable provenance and can go stale when the code changes. It does not authenticate who ran the command. The minimal environment protects ambient credentials. Local commands still have the permissions of the process that launches them, so check execution is restricted to trusted checkouts. A broken path or malformed row must fail visibly rather than quietly dropping a property.

## Verification

- Confirm the seeded property fails on a known failing case, passes on the correct revision, and links both results from its plan.
- In temporary Git repositories, exercise tracked edits, directory additions, deletion, symlink and traversal rejection, changed commands, prior-history rewrites, rule removal, broken results, and missing red evidence. Prove uncovered and unrelated files do not block the PR check.
- Exercise the public CLI and MCP entry points with the same ledger. Check that an environment secret canary is absent from the child, an argument reaches the command literally, captured output is handled safely, and successful sync records the tested revision. Assert that only an exact boolean true satisfies exhaustive verification.
- Run the hub tests and workflow lint, validate the artifacts, and confirm the hosted PR check runs with read-only permissions.
