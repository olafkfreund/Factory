---
status: approved
approved_digest: 8cf68ed13dcff0ab
spec_digest: a7af3779bf25c80b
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
  - scripts/e2e/journey.py
  - scripts/e2e/stages.py
  - scripts/e2e/report.py
  - scripts/e2e/evidence.py # Preserve the verified design billing mode in archived reports.
  - tests/e2e/unit/test_acceptance.py
  - tests/e2e/unit/test_wiring.py
  - tests/e2e/unit/test_harness.py
dependencies: []
---

# Plan — Authenticate the acceptance designer with provider subscriptions

The owner-operated Factory pilot explicitly selects a designer provider and billing mode for each run. Support Claude Code, Codex and Antigravity subscriptions with provider-native sign-in. Keep the Claude Console API-key route explicitly metered. A route is unavailable until it can prove the selected account mode, isolation and served identity. Preserve the synthetic preflight, independent bundle validation, pins, clean Git identity, and the gate before repository creation, onboarding and dispatch.

## Steps

1. **Prove launcher prerequisites without a live design call.** Inspect the installed native client interface and existing guards before implementing each route. Claude subscription uses the owner's direct Claude.ai login on unmodified Claude Code for eligible local individual use. Check native `claude auth status`, temporary cwd, neutral settings, empty tools, strict empty MCP and no session persistence. Do not pass a forwarded subscription token in this route. Codex uses the operator's ChatGPT-authenticated client with forced ChatGPT login, checks native account mode, and consumes typed account and turn output under tool-denying, ephemeral execution. Antigravity uses the operator's explicit Google subscription profile and native structured headless output. Verify a trusted subscription-mode signal and controls that prevent tool calls, hooks, MCP, user/project rules and retained sessions. The local agent-mcp `agy` backend is disabled. Reuse a verified native launcher where it satisfies these controls. An available binary, read-only workspace, prompt instruction or post-call tool-event rejection alone is insufficient. Every subscription route must exclude API, proxy and alternate credential sources and prove overage or pay-as-you-go cannot be selected silently. Use the native credential store only from the owner-authorized dedicated profile. Factory does not read, copy or broker credential files. Require independently sourced observed model, usage and billing mode. Do not infer these from requested values or assistant text. In `## Deviations`, record the client version, exact native status signal for each route's profile and billing, sources of served model and usage, verified isolation controls, and specific blockers. Keep profile names, account identities and raw output out of the record. The manager checks these results before handing off step 2. A blocked route stays disabled. This step authorizes no provider call, login change, host configuration edit or alternate billing.
2. **Implement the bounded designer routes.** In `scripts/e2e/acceptance.py:157–195,203–370`, retain the existing fixture identity and bundle validator. Generalize the existing launcher for the verified native routes and pass provider profile references without retaining them in artifacts. Use the same isolation guarantees for the preflight and journey designs. Normalize native launcher metadata before combining it with model-generated bundle fields. Discard raw output after extracting the bundle and allowlisted metadata. Accept only verified provider, served model and billing mode and finite observed usage. Use existing input and output limits, deadlines, process cleanup and sanitized failure handling. Emit fixed categories for unavailable runtime, sign-in, entitlement, request rejection, quota, timeout, bundle validation and missing evidence only when a trusted signal establishes the category. Otherwise use unclassified. Preserve an observed metered charge on an invalid bundle. Retire the forwarded `CLAUDE_CODE_OAUTH_TOKEN` designer path in Factory and the isolated TFactory designer profile. Add offline fake-launcher cases in `tests/e2e/unit/test_acceptance.py` for all four routes, mismatch, guard refusal, credential leakage, malformed output, timeout, unknown fields and a subscription reply that includes an SDK dollar estimate. The subscription receipt must discard that estimate.

   The metered route retains the isolated TFactory SDK adapter and `max_budget_usd` guard. The merged TFactory adapter currently accepts only the OAuth variable. Open a companion TFactory task under its own artifact and approval workflow before editing its source. Its scope is the explicit runtime `ANTHROPIC_API_KEY` allowlist in `apps/backend/agents/acceptance_design.py`, the isolated SDK env in `apps/backend/core/client.py`, and focused cases in `tests/test_acceptance_design.py`. Require the Console key and refuse the old forwarded OAuth variable on the acceptance-design path, including when both are present. Test both refusals and keep ordinary TFactory auth intact. Factory may develop and verify the interface offline using a fake launcher. Require a green merged TFactory revision on `dev` before making the real metered route available. Keep the prior failed HTTP 400 unclassified.
3. **Bind mode to admission and evidence.** At `scripts/e2e/run.py:972–1080,1441–1510`, require explicit `--designer-provider` and `--designer-billing-mode` for live acceptance-pilot or `--designer-preflight`. Validate checkout/interpreter for the metered SDK. Validate the native profile and launcher identity for a subscription route. Keep dry runs and unrelated live slices unchanged. Share provider and mode across preflight and journey designs. A subscription preflight requires observed token usage and records no USD charge. Metered preflight reserves at most the smaller of $1 and remaining cap, reconciles measured spend once, retains the reservation if unknown, and refuses overruns or exhausted allocation. In `scripts/e2e/journey.py:65–70,128–160` and `scripts/e2e/stages.py:815–850,1208–1215`, pass the active journey allocation remaining after observed charges into the metered design invocation. Pass at most the smaller of $1 and that positive remaining allocation as the SDK guard. Refuse unavailable or exhausted allocation before the call. Record the full observed charge once via existing design accounting, including invalid output or overrun. Refuse downstream submit on overrun or unknown cost and retain the unknown reservation. Verify one debit against the active lane and preserve other metered journey checks. Write only revisions, status, safe category and stage, provider, verified model, billing mode, observed usage and elapsed time. Include measured charge only for metered use. In `scripts/e2e/stages.py:545–555,815–850` and `scripts/e2e/run.py:851–921`, carry verified mode into the journey evidence and admission, preserving the independent bundle digest and controls. Mark validated subscription usage terminal in the stage monitor independently of the cost accumulator. In `scripts/e2e/evidence.py:105–139,260–274`, carry the bounded design billing mode through the pilot and usage allowlists, dropping unknown values. In `scripts/e2e/report.py:129–147,215–279,326–378`, distinguish complete subscription usage from cost reconciliation. If either arm uses a subscription designer, omit the all-in dollar comparison and suppress both arm and pair ceiling claims with the reason `subscription_design`. Preserve metered subtotals as partial evidence and keep unmeasured usage unknown. Verify that a subscription design with otherwise complete telemetry cannot produce a dollar delta or a ceiling claim. Preserve readability of older evidence with missing billing mode. Extend `tests/e2e/unit/test_wiring.py` and `tests/e2e/unit/test_harness.py` with offline checks for these cases and zero remote mutations on failed designer-only and live preflight paths.
4. **Verify and publish offline first.** Run the local tests and compare the implementation to declared paths. The manager opens a Factory PR with `Closes #3978` and links all three artifacts once applicable companion source is published and the Factory gates are ready. Separately request authorization for one designer-only synthetic-fixture smoke per enabled route using explicit mode and the verified runtime reference. The metered test uses `--cap-usd 1`. A subscription test records observed usage and no dollar figure. Verify sanitized receipts and absence of remote mutations. A failed or unavailable route does not count as verified. No deployment or four-arm campaign is authorized by this plan.

## Tests

- `python -m pytest -q tests/e2e/unit`. Include independent negative controls for wrong provider/model/mode, expired or wrong sign-in, possible metered fallback, unavailable guard, missing usage, rejected request, injected provider text, invalid bundle, timeout, and each metered cost branch. Exercise both the normal and designer-only entry points. Fake executables must never contact a provider.
- `ruff format --check scripts/e2e tests/e2e/unit`, `python3 scripts/ratchet_lint.py --base origin/main --package scripts,tests`, `python3 scripts/ratchet_lint.py --tool mypy --base origin/main --package scripts,tests`, `git diff --check origin/main...HEAD`, and `python3 -I scripts/check_artifact_approvals.py --slug 2026-12-02-3978-designer-subscription-auth`.
- Run `unshare --user --map-root-user --net python3 -m scripts.e2e.run --slice acceptance-pilot --dry-run --cap-usd 60 --campaign 3978-offline --evidence-root /tmp/factory-3978-offline`. Expect four planned CLI arms and no provider call.
- Check the companion TFactory scope and its focused credential tests through its approved plan and CI. Refetch `origin/dev` and verify ancestry of the tested TFactory source before pinning the metered route.

## Rollback

Stop new pilot admission, then revert the Factory change through normal CI. Revert an independent TFactory change separately if it caused a regression. Retain sanitized evidence and spend totals. A reverted launcher requires fresh authorization and a valid preflight before remote work resumes.

## Draft review

Claude Opus rated the initial draft NOT READY because a subscription design could yield a misleading all-in dollar delta. Source inspection confirmed that report calculations and the journey monitor assumed completed design usage had a dollar amount. The revised plan omits full dollar comparisons and ceiling claims, retires the forwarded designer OAuth route, adds a recorded per-route launcher checkpoint, uses the existing report test file, and applies the SDK guard to metered journey designs as well as the smoke. The network-isolated dry run independently produced four planned arms. TFactory source inspection confirmed its OAuth-only adapter, and local agent-mcp reports Antigravity disabled. Native account eligibility, isolation and served evidence on real routes remain to be verified.

## Deviations

### Step 1 launcher checkpoint

- Claude Code 2.1.334 reports `loggedIn`, `authMethod: claude.ai` and `apiProvider: firstParty` on the current local login. It exposes empty tools, strict MCP, settings source and no-persistence flags. Its `--bare` mode requires API-key authentication. The approved dedicated profile, absence of managed configuration or hooks, overage control and authoritative per-call evidence are unverified. Keep the subscription route unavailable.
- Codex CLI 0.173.0 reports ChatGPT sign-in with forced ChatGPT login and API environment variables unset. Its local app-server schemas expose account type and plan, the thread-start model, and per-turn usage. A selected thread model alone does not prove served identity. A tool-denying profile, no metered credits fallback and authoritative served identity are unverified. Keep the subscription route unavailable.
- Antigravity 1.5.20 exposes structured output and sandbox controls. The existing agent-mcp backend is disabled. There is no verified subscription-profile signal or pre-execution tool denial on the current runner. Keep the subscription route unavailable.
- The manager confirms these blockers and permits offline work on the metered adapter interface only. The current TFactory adapter accepts only OAuth. The compatible SDK revision is tracked by [TFactory #1736](https://github.com/olafkfreund/TFactory/issues/1736) and is still required before live use. No provider call or login change was made.


### Offline implementation checkpoint

- The manager implemented step 3 after the guarded Codex worker timed out without edits. Step 2's Codex handoff succeeded. No live adapter was enabled for a subscription route. The corresponding native launcher fixtures and live evidence remain open.
- The metered launcher checks the exact Console-key source marker in the clean pinned Git revision and requires it to be reachable from the local TFactory `origin/dev` ref. Factory's tests use synthetic pins. TFactory #1737 must publish the marker before the real route can run.
- The owner approved adding the evidence allowlist to preserve metered and subscription modes. A report with a subscription designer drops notional provider dollars and withholds all-in cost and ceiling claims. The follow-up tests cover archived filtering, subscription usage completeness and blocked unpublished TFactory revisions.
