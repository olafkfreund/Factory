---
status: draft
issue: 3882
spec: spec/2026-12-01-3882-isolated-designer-auth.md
coders:
  1: codex # Preserve isolation at client construction and child launch.
  2: codex # Gate the live harness and account for the preflight call.
reviewers:
  - agy # Review the draft for credential boundaries and fail-closed admission.
  - agy # Review the final cross-repo diff independently.
files:
  - intent/2026-12-01-3882-isolated-designer-auth.md
  - spec/2026-12-01-3882-isolated-designer-auth.md
  - plan/2026-12-01-3882-isolated-designer-auth.md
  - scripts/e2e/acceptance.py
  - scripts/e2e/run.py
  - tests/e2e/unit/test_acceptance.py
  - tests/e2e/unit/test_wiring.py
dependencies: []
---

# Plan — Authenticate the isolated acceptance designer

The designer takes only an explicit, owner-approved Claude OAuth credential via `CLAUDE_CODE_OAUTH_TOKEN`. There is no profile, proxy, account, or model fallback. The single-turn SDK session runs from an isolated temporary home and cwd with empty settings, disabled tools, MCP, memory and persistence, and bounded diagnostics. A one-call preflight uses the live designer launcher on a tiny synthetic fixture, before any repository, service, or build mutation. The preflight consumes part of the authorized campaign cap and never substitutes for the four arms' own evidence.

Use Factory `1e4facb` and TFactory `5fd16bd6` as reference revisions. Branch from the current target branches. TFactory has its own artifact and push rules. Complete the required local gates before changing or publishing its source. Factory's `files:` list covers its PR only. Step 1 lists the additional TFactory scope.

## Steps

1. **Select credentials and isolate the SDK.** In Factory `scripts/e2e/acceptance.py:171`, give the child an allowlist containing the explicit OAuth credential and needed runtime variables (PATH, locale and TLS certificates). Reject a missing credential before starting it. In TFactory `apps/backend/agents/acceptance_design.py:280` and `apps/backend/core/client.py:591`, establish the temporary HOME, cwd and runtime allowlist before client construction. Pass the explicit token solely to the acceptance-design SDK options. Keep non-pilot authentication, disabled tools and servers, empty settings, and output redaction intact. Add an optional smoke budget to the validated designer request, accepted only as a finite positive value at most $1. Pass it to the SDK `max_budget_usd` option for the smoke path, keeping the existing timeout and one-turn limits. Missing credentials or provider rejection produce fixed diagnostics. Verify with Factory `tests/e2e/unit/test_acceptance.py` and TFactory `tests/test_acceptance_design.py`, including synthetic sentinels for ignored proxy settings and absence of OAuth data in failure output. TFactory source scope is those two Python modules and that test file, plus local workflow artifacts required by TFactory.
2. **Gate and account for the smoke.** In `scripts/e2e/acceptance.py:171`, build a fixed unprivileged synthetic input with one criterion and a small Python starter, binding its input identity to fixed fixture bytes. Use `Design.invoke` and the existing validation with no repository checkout or remote fixture. Require a validated test bundle, actual SDK provider and model, and a finite nonnegative measured cost. In `scripts/e2e/run.py:856,1249`, provide a designer-only mode that never constructs remote clients or dispatches, and invoke the same preflight in the live pilot before any repository or service mutation. Set the reservation to the smaller of $1 and remaining budget. Use the existing `Budget.reserve/release` in the live path, debit measured cost exactly once, and admit journeys only after a successful smoke leaves positive allocation. Abort on missing usage, excess cost, invalid result or timeout, with no retries. Preserve dry-run behavior. Write a sanitized preflight record in the campaign evidence directory with the two pinned revisions, status, served provider/model, elapsed time and measured cost when available. Exclude the test bundle, fixture contents, credential, and raw provider diagnostics. Verify these paths with `tests/e2e/unit/test_wiring.py` and retain the four-arm selection test. The SDK limit is a guard, not a guarantee against provider-side overrun.
3. **Verify the boundary before another campaign.** Run the offline checks below. A separately authorized designer-only smoke may then test the intended campaign credential with the same pinned revisions and launcher. Confirm a valid bundle receipt and accounted cost before any new request to authorize a four-arm campaign. No metered call, deployment, cluster mutation, or TFactory push is implied by approval of this plan.

## Tests

- Factory `python -m pytest -q tests/e2e/unit`. Cover missing and rejected credentials, invalid bundle, missing spend, over-limit result, successful single debit, insufficient remaining budget, and zero release on unknown spend. Assert no repo creation, service onboarding or task dispatch for failed preflight. Assert the designer-only path leaves Factory services untouched.
- TFactory backend `python -m pytest -q tests/test_acceptance_design.py tests/test_gen_functional_session.py tests/test_auth_refreshable.py`. Assert the SDK opens under the temporary HOME, only the explicit credential reaches it, isolation is preserved, and ordinary auth behavior still passes.
- Network-isolated Factory dry run via `unshare --user --map-root-user --net python3 -m scripts.e2e.run --slice acceptance-pilot --dry-run --cap-usd 60 --campaign 3882-auth-offline --evidence-root /tmp/factory-3882-auth-offline`. Expect four planned CLI arms and no SDK call.
- Run each repo's pinned Ruff, mypy ratchet and whitespace checks. Check Factory's approval chain and scope gate against its exact PR body, and confirm that the TFactory source diff stays within Step 1. Before the Factory PR lands, verify the compatible TFactory revision is fetchable from its approved target branch.

## Rollback

Revert the opt-in Factory harness change and compatible TFactory source change in reverse landing order. Keep prior campaign evidence. Existing service releases and the normal TFactory client do not require rollback.

## Deviations

None yet.
