---
status: draft
issue: 3978
spec: spec/2026-12-02-3978-designer-subscription-auth.md
coders:
  2: codex # Shared Factory launcher and validator, with offline boundary fixtures.
  3: codex # Wire the choice through pilot admission, design stages and reports.
tiers:
  1: "heavy — manager verifies isolation, native auth evidence and billing before selecting a launcher"
  2: "heavy — provider credential boundaries, parser trust and metered accounting"
  3: "heavy — a failed preflight must block remote mutation and ambiguous billing"
  4: "heavy — manager checks authorization, published pins and live smoke evidence"
reviewers:
  - claude # Review the plan for launcher viability, trust boundaries and spend.
  - claude # Review the implementation against the plan and offline evidence.
files:
  - intent/2026-12-02-3978-designer-subscription-auth.md
  - spec/2026-12-02-3978-designer-subscription-auth.md
  - plan/2026-12-02-3978-designer-subscription-auth.md
  - scripts/e2e/acceptance.py
  - scripts/e2e/run.py
  - scripts/e2e/stages.py
  - scripts/e2e/report.py
  - tests/e2e/unit/test_acceptance.py
  - tests/e2e/unit/test_wiring.py
  - tests/e2e/unit/test_report.py
dependencies: []
---

# Plan — Authenticate the acceptance designer with provider subscriptions

The owner-operated Factory pilot explicitly selects a designer provider and billing mode for each run. Support Claude Code, Codex and Antigravity subscriptions with provider-native sign-in. Keep the Claude Console API-key route explicitly metered. A route is unavailable until it can prove the selected account mode, isolation and served identity. Preserve the synthetic preflight, independent bundle validation, pins, clean Git identity, and the gate before repository creation, onboarding and dispatch.

## Steps

1. **Prove launcher prerequisites without a live design call.** Inspect the installed native client interface and existing guards before implementing each route. Claude subscription uses the owner's direct Claude.ai login on unmodified Claude Code for eligible local individual use. Check native `claude auth status`, temporary cwd, neutral settings, empty tools, strict empty MCP and no session persistence. Do not pass a forwarded subscription token in this route. Codex uses the operator's ChatGPT-authenticated client with forced ChatGPT login, checks native account mode, and consumes typed account and turn output under tool-denying, ephemeral execution. Antigravity uses the operator's explicit Google subscription profile and native structured headless output. Verify a trusted subscription-mode signal and controls that prevent tool calls, hooks, MCP, user/project rules and retained sessions. The local agent-mcp `agy` backend is disabled. Reuse a verified native launcher where it satisfies these controls. An available binary, read-only workspace, prompt instruction or post-call tool-event rejection alone is insufficient. Every subscription route must exclude API, proxy and alternate credential sources and prove overage or pay-as-you-go cannot be selected silently. Use the native credential store only from the owner-authorized dedicated profile. Factory does not read, copy or broker credential files. Require independently sourced observed model, usage and billing mode. Do not infer these from requested values or assistant text. Where the client cannot prove a prerequisite, record the specific blocker and keep only that route unavailable. This step authorizes no provider call, login change, host configuration edit or alternate billing.
2. **Implement the bounded designer routes.** In `scripts/e2e/acceptance.py:157–195,203–370`, retain the existing fixture identity and bundle validator. Generalize the existing launcher for the verified native routes and pass provider profile references without retaining them in artifacts. Use the same isolation guarantees for the preflight and journey designs. Normalize native launcher metadata before combining it with model-generated bundle fields. Discard raw output after extracting the bundle and allowlisted metadata. Accept only verified provider, served model and billing mode and finite observed usage. Use existing input and output limits, deadlines, process cleanup and sanitized failure handling. Emit fixed categories for unavailable runtime, sign-in, entitlement, request rejection, quota, timeout, bundle validation and missing evidence only when a trusted signal establishes the category. Otherwise use unclassified. Preserve an observed metered charge on an invalid bundle. Add offline fake-launcher cases in `tests/e2e/unit/test_acceptance.py` for all four routes, mismatch, guard refusal, credential leakage, malformed output, timeout and unknown fields.

   The metered route retains the isolated TFactory SDK adapter and `max_budget_usd` guard. The merged TFactory adapter currently accepts only the OAuth variable. Open a companion TFactory task under its own artifact and approval workflow before editing its source. Its scope is the explicit runtime `ANTHROPIC_API_KEY` allowlist in `apps/backend/agents/acceptance_design.py`, the isolated SDK env in `apps/backend/core/client.py`, and focused cases in `tests/test_acceptance_design.py`. Refuse competing credentials and keep ordinary TFactory auth intact. Factory may develop and verify the interface offline using a fake launcher. Require a green merged TFactory revision on `dev` before making the real metered route available. Keep the prior failed HTTP 400 unclassified.
3. **Bind mode to admission and evidence.** At `scripts/e2e/run.py:972–1080,1441–1510`, require explicit `--designer-provider` and `--designer-billing-mode` for live acceptance-pilot or `--designer-preflight`. Validate checkout/interpreter for the metered SDK. Validate the native profile and launcher identity for a subscription route. Keep dry runs and unrelated live slices unchanged. Share provider and mode across preflight and journey designs. A subscription preflight requires observed token usage and records no USD charge. Metered preflight reserves at most the smaller of $1 and remaining cap, reconciles measured spend once, retains the reservation if unknown, and refuses overruns or exhausted allocation. Keep independent budget checks for other metered journey work. Write only revisions, status, safe category and stage, provider, verified model, billing mode, observed usage and elapsed time. Include measured charge only for metered use. In `scripts/e2e/stages.py:815–850` and `scripts/e2e/run.py:851–921`, carry verified mode into the journey evidence and admission, preserving the independent bundle digest and controls. In `scripts/e2e/report.py:215–255,360–377`, mark observed subscription usage complete without creating a notional dollar value. Keep missing usage unknown and measured metered cost visible. Preserve readability of older evidence with missing billing mode. Extend `tests/e2e/unit/test_wiring.py` and `tests/e2e/unit/test_report.py` with offline checks for these cases and zero remote mutations on failed designer-only and live preflight paths.
4. **Verify and publish offline first.** Run the local tests and compare the implementation to declared paths. The manager opens a Factory PR with `Closes #3978` and links all three artifacts once applicable companion source is published and the Factory gates are ready. Separately request authorization for one designer-only synthetic-fixture smoke per enabled route using explicit mode and the verified runtime reference. The metered test uses `--cap-usd 1`. A subscription test records observed usage and no dollar figure. Verify sanitized receipts and absence of remote mutations. A failed or unavailable route does not count as verified. No deployment or four-arm campaign is authorized by this plan.

## Tests

- `python -m pytest -q tests/e2e/unit`. Include independent negative controls for wrong provider/model/mode, expired or wrong sign-in, possible metered fallback, unavailable guard, missing usage, rejected request, injected provider text, invalid bundle, timeout, and each metered cost branch. Exercise both the normal and designer-only entry points. Fake executables must never contact a provider.
- `ruff format --check scripts/e2e tests/e2e/unit`, the existing Ruff and mypy ratchets for `scripts,tests` against `origin/main`, `git diff --check origin/main...HEAD`, and `python3 -I scripts/check_artifact_approvals.py --slug 2026-12-02-3978-designer-subscription-auth`.
- Run `unshare --user --map-root-user --net python3 -m scripts.e2e.run --slice acceptance-pilot --dry-run --cap-usd 60 --campaign 3978-offline --evidence-root /tmp/factory-3978-offline`. Expect four planned CLI arms and no provider call.
- Check the companion TFactory scope and its focused credential tests through its approved plan and CI. Refetch `origin/dev` and verify ancestry of the tested TFactory source before pinning the metered route.

## Rollback

Stop new pilot admission, then revert the Factory change through normal CI. Revert an independent TFactory change separately if it caused a regression. Retain sanitized evidence and spend totals. A reverted launcher requires fresh authorization and a valid preflight before remote work resumes.

## Deviations

None yet.
