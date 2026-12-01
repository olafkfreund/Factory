---
status: approved
approved_digest: 305fc44fe91d203a
spec_digest: 9a9e63d87a156f67
issue: 3882
spec: spec/2026-12-01-3882-isolated-designer-auth.md
coders:
  1: codex # Restrict credentials at the Factory child launch boundary.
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

Use Factory `1e4facb` and TFactory `5fd16bd6` as reference revisions. Branch from the current target branches. TFactory has its own artifact and push rules. Complete the required local gates before changing or publishing its source. Factory's `files:` list covers its PR only. The service-local handoff below lists the TFactory scope.

## Steps

1. **Select credentials and isolate the SDK.** In Factory `scripts/e2e/acceptance.py:171`, give the child an allowlist containing the explicit OAuth credential and needed runtime variables (PATH, locale and TLS certificates). Reject an absent, empty or whitespace-only credential before starting it. Verify the allowlist and fixed errors in Factory `tests/e2e/unit/test_acceptance.py` using fake tokens.
2. **Gate and account for the smoke.** In `scripts/e2e/acceptance.py:171`, build a fixed unprivileged synthetic input with one criterion and a small Python starter, binding its input identity to fixed fixture bytes. Use `Design.invoke` and the existing validation with no repository checkout or remote fixture. Require a validated test bundle, actual SDK provider and model, and a finite nonnegative measured cost. In `scripts/e2e/run.py:856,1249`, add mutually exclusive `--designer-preflight` mode that never constructs remote clients or dispatches, and invoke the same preflight in the live pilot before any repository or service mutation. Refuse a nonpositive remaining budget before starting the designer. Reserve the smaller of $1 and remaining budget in `Budget`, and pass that amount in the validated request. Reconcile a valid observed charge once with `Budget.release`. If it exceeds the reservation, retain the full observed charge and abort. If cost is unknown, retain the reservation and abort without a zero-cost release. Admit journeys only after valid preflight leaves positive allocation. Abort on invalid results or timeout, with no retries. Preserve dry-run behavior. Write a sanitized preflight record in the campaign evidence directory with the two pinned revisions, status, served provider/model, elapsed time and measured cost when available. Exclude the test bundle, fixture contents, credential, and raw provider diagnostics. Verify these paths with `tests/e2e/unit/test_wiring.py` and retain the four-arm selection test. The SDK limit is a guard, not a guarantee against provider-side overrun.
3. **Verify the boundary before another campaign.** Run the offline checks below. Use the separately authorized designer-only command below against the post-fix TFactory revision. Factory receives the pinned TFactory checkout via `--designer-checkout` and derives the clean Git identity in `Design.invoke` and `run_live`. The caller supplies the checkout, so there is no revision file to update. Fetch TFactory `dev` and prove the intended implementation commit is an ancestor of `origin/dev` before accepting the pin. Confirm a valid bundle receipt and accounted cost before any new request to authorize a four-arm campaign. No metered call, deployment, cluster mutation, or TFactory push is implied by approval of this plan.

## TFactory handoff

Open the service-local artifact chain for `apps/backend/agents/acceptance_design.py:280`, `apps/backend/core/client.py:591` and `tests/test_acceptance_design.py`. Establish the temporary HOME, cwd and runtime allowlist before constructing the SDK client. Use the explicit nonblank token in the acceptance-design options, preserving ordinary auth and SDK isolation. Reject malformed, non-finite, nonpositive or greater-than-$1 smoke limits in the designer request. Pass a valid optional smoke limit to the SDK's `max_budget_usd`. Run the service checks below. The TFactory owner authorizes publication to `dev` through its normal workflow.

## Tests

- Factory `python -m pytest -q tests/e2e/unit`. Cover missing and rejected credentials, invalid bundle, missing spend, over-limit result, successful single debit, insufficient remaining budget, and preservation of the reservation on unknown spend. Assert overrun records the full charge and refuses dispatch. Check all allowlisted evidence fields and redaction on success and failure. The smoke bundle is never used by a live arm. Assert no repo creation, service onboarding or task dispatch for failed preflight. Assert the designer-only path leaves Factory services untouched.
- TFactory backend `python -m pytest -q tests/test_acceptance_design.py tests/test_gen_functional_session.py tests/test_auth_refreshable.py`. Assert the SDK opens under the temporary HOME, only the explicit credential reaches it, isolation is preserved, and ordinary auth behavior still passes.
- Network-isolated Factory dry run via `unshare --user --map-root-user --net python3 -m scripts.e2e.run --slice acceptance-pilot --dry-run --cap-usd 60 --campaign 3882-auth-offline --evidence-root /tmp/factory-3882-auth-offline`. Expect four planned CLI arms and no SDK call.
- With the credential supplied through the approved runtime mechanism and under separate metered approval, run `python3 -m scripts.e2e.run --slice acceptance-pilot --designer-preflight --cap-usd 1 --designer-checkout "$TF_CHECKOUT" --designer-python "$TF_PYTHON" --campaign 3882-auth-smoke --evidence-root "$EVIDENCE_ROOT"`. Verify a fresh sanitized receipt and no remote mutation.
- Factory pinned tools: `ruff format --check scripts/e2e tests/e2e/unit`, `python3 scripts/ratchet_lint.py --base origin/main --package scripts,tests`, `python3 scripts/ratchet_lint.py --tool mypy --base origin/main --package scripts,tests`, `git diff --check origin/main...HEAD`, `python3 -I scripts/check_artifact_approvals.py --slug 2026-12-01-3882-isolated-designer-auth`, and `env BASE_SHA="$(git rev-parse origin/main)" HEAD_SHA="$(git rev-parse HEAD)" HEAD_DIR="$PWD" HEAD_REF="$(git branch --show-current)" PR_AUTHOR=olafkfreund PR_BODY="$(cat "$PR_BODY_FILE")" python3 -I scripts/artifact_gate.py`.
- TFactory pinned tools: `ruff format --check apps/backend/agents/acceptance_design.py apps/backend/core/client.py tests/test_acceptance_design.py`, `python3 scripts/ratchet_lint.py --base origin/dev --package apps/backend --package apps/web-server --package scripts`, the same command with `--tool mypy`, `git diff --check origin/dev...HEAD`, and `git diff --name-only origin/dev...HEAD`. Before the Factory PR lands, run `git fetch origin dev` in TFactory and `git merge-base --is-ancestor "$TF_DESIGNER_SHA" origin/dev`.

## Rollback

Revert the opt-in Factory harness change and compatible TFactory source change in reverse landing order. Keep prior campaign evidence. Existing service releases and the normal TFactory client do not require rollback.

## Draft review

Gemini 4 Neon Medium confirmed the explicit credential and isolation requirements. It found that the pin, budget edge cases, smoke command, and evidence assertions needed more detail. The plan now supplies them. Source inspection confirmed the pin is derived from the caller's clean checkout, so a committed pin edit is unnecessary. The review did not inspect source or execute tests.

## Deviations

None yet.
