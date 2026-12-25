---
status: approved
approved_digest: 3107aa21267faf5e
intent_digest: b21cacebe6f697cb
issue: 4064
intent: intent/2026-12-25-4064-hub-fetch-retry.md
---

# Spec: bounded retry on hub file fetches

## Design

Decided by the manager on the owner's pre-approval of 2026-12-23.

The flags are `--retry 5 --retry-delay 5`, added to the existing
`curl -fsSL`. curl retries HTTP 408, 429, 500, 502, 503, 504 (522 and 524 on
newer versions) and timeouts (a failed DNS lookup included). It waits 5 s, or
longer when the server sends `Retry-After`. With `-f` a 404 is not in that list, so it fails at once.

In the hub:

- `standards/README.md`, "Re-vendoring after a hub change": add the flags to the
  documented loop.
- `standards/README.md`, "The gate fails closed": state the rule and give the
  one fetch line a gate copies. This README is not vendored, so no service gate
  turns red from the edit.
- `tests/test_hub_fetch_retry.py`: run the documented loop against a local
  server that answers 429, 500, 503 or 404.

In the services and factory-gitops (listed in the plan): the same two flags on
every hub `curl`, and in TFactory and PFactory a bounded retry on 429 and 5xx in
`scripts/check_schema_drift.py`, which today fails on one 503.

## Alternatives rejected

- `--retry-all-errors`, which the services use for release downloads: it also
  retries a 404.
- `--retry-connrefused`: the failure seen is an HTTP 503. Add it if a refused
  connection is ever seen.
- `--retry-max-time`: five tries already bound the wait; job timeouts bound a
  very long `Retry-After`.
- A shared fetch script or composite action: it would itself have to be fetched
  from the hub, or vendored and drift-gated, for two flags.
- A new hub gate that reads service workflows for the flags: more machinery than
  the problem needs.

## Risks

- A real outage now takes at least 25 s per file to fail instead of failing at
  once.
- Refused connections and broken transfers are still not retried.
- The service copies can drift from the documented line; nothing checks them.
- The `gh api` pin check (`assert-hub-pin-on-main.sh`) is an API call, not a
  file fetch. It is not retried, so one 503 there still fails a drift gate.
- CFactory's `pip` install of `factory-cli` from the hub is a git fetch and is
  not retried.
- The re-vendor loop does not stop on a failed fetch and still writes the pin
  (unchanged). The service drift gate then fails on the stale file.

## Verification

- O1: `tests/test_hub_fetch_retry.py`, cases 429, 500 and 503.
- O2: `tests/test_hub_fetch_retry.py::test_a_404_fails_at_once`.
- O3: a `git grep` in each service's `dev` (factory-gitops: `main`) after its
  pull request merges, and in
  TFactory and PFactory a schema-drift test that retries a 503 and fails on the
  first 404.
