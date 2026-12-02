---
status: draft
issue: 3882
spec: spec/2026-12-02-3882-native-subscription-designer.md
coders:
  2: codex # Implement the isolated native launcher and its negative controls.
  3: codex # Restore subscription defaults and share launcher selection across entry points.
tiers:
  1: "heavy — manager verifies native auth, isolation and paid fallback"
  2: "heavy — provider credentials, subprocess bounds and independent evidence"
  3: "heavy — billing selection, pilot admission and spend preservation"
  4: "heavy — manager verifies CI and authorizes provider enablement only against verified evidence"
reviewers:
  - claude # Independently check the plan's credential, billing and isolation gates.
  - claude # Independently check the implementation and negative controls.
files:
  - plan/2026-12-02-3882-native-subscription-designer.md
  - scripts/e2e/acceptance.py
  - scripts/e2e/acceptance_native.py
  - scripts/e2e/run.py
  - scripts/e2e/stages.py
  - tests/e2e/unit/test_acceptance.py
  - tests/e2e/unit/test_wiring.py
  - tests/e2e/unit/test_harness.py
dependencies: []
---

# Plan — Restore native subscription authentication for the acceptance designer

Restore the operator's keyless workflow on the local runner. Factory selects the native provider before any pilot mutation, validates the result independently, and records served identity and tokens. An unavailable subscription never falls back to Console. The explicitly selected metered Claude SDK path retains its pin, cap, and accounting. The current `agent-mcp` modes remain suitable for local build delegation and review. The acceptance pilot requires stronger pre-execution isolation and billing evidence.

## Steps

1. **Prove the launcher prerequisites on the actual runner.** Start with Claude. Check the version and native auth mode without printing account identity. Confirm support for a single print turn, structured output, an empty tool set, strict empty MCP, no session persistence, and settings that prevent inherited instructions and hooks. Establish that these controls cover user, project, and managed settings in the effective launch environment. Check Claude's provider account Usage setting for paid credits disabled and bind the result to the same native account used to launch. Document how the check can be repeated before use without copying or retaining account data. A sign-in flag, a lack of API-key variables, or a requested model alone does not prove included usage. Record evidence and blockers in Deviations. Repeat independently for Codex with ChatGPT login and paid credits excluded, and for Antigravity with native subscription sign-in, effective `useG1Credits: false`, and headless tool and settings isolation. For Antigravity, an available CLI and a terminal sandbox do not establish tool denial. If a prerequisite cannot be demonstrated for a provider, keep its route unavailable. This checkpoint authorizes no live model turn, credential transfer, host setting change, or paid fallback.
2. **Implement the native launcher and validate its result.** In `scripts/e2e/acceptance_native.py` add the local launcher for providers that pass step 1. In `scripts/e2e/acceptance.py:159–195,205–291,302–388` share the existing launch limits and independent design validator where the two paths have the same requirements. Keep user credentials in the native client. Pass only a deliberate allowlist of runtime variables and exclude API keys, forwarded OAuth, proxies and alternate provider settings. Use a clean temporary cwd and the verified client controls. Feed only the approved fixture and design instructions to stdin. Use a bounded execution deadline and process-group cleanup, cap the bytes read before parsing, and discard raw stdout and stderr after extracting allowed fields. Build the validated design from generated bundle fields and independent native metadata. Require provider-specific served model identity and finite observed token counts. Reject untrusted identity, missing usage, tool activity, quota exhaustion, and incomplete responses with fixed diagnostics. Never use model text, a requested model alias, or a client cost estimate as billing evidence. Support an offline candidate launcher for an authorized synthetic smoke without admitting full pilot runs before that smoke passes. Extend `tests/e2e/unit/test_acceptance.py` with fake processes for actual argument and environment control, metadata and malformed responses, timeouts, credentials, and denied routes. Run that file with pytest.
3. **Restore the CLI defaults and route-specific evidence.** In `scripts/e2e/run.py:980–1165,1500–1585` default pilot preflight and live runs to Claude subscription. A chosen Codex or Antigravity provider defaults to its subscription. Require both explicit Claude and explicit metered mode for Console. Keep TFactory checkout, interpreter, source marker and ancestry checks on that path. Resolve and use the same native launcher for both subscription entry points, without requiring a TFactory checkout. Fail before service construction or mutation if the route is unavailable. The subscription-only synthetic fixture and launcher use no dollar reservation; the explicitly metered preflight keeps its existing $1-or-less reservation. In `scripts/e2e/stages.py:118,529–562,825–879,1220–1242`, keep the active lane guard for all work, apply the SDK allowance only to metered designs, and carry validated subscription usage through the existing receipt and monitor fields without a cost. Keep the suite pinned and validated, and keep the existing rule that subscription designs omit all-in dollar deltas and ceiling claims. Preserve unrelated pilot and dry-run behavior. Extend `tests/e2e/unit/test_wiring.py` and `tests/e2e/unit/test_harness.py` for defaults, both entry points, exhausted allowance, zero outbound service operations after preflight refusal, verified receipt propagation, and unchanged metered accounting. Run the changed test files and full E2E unit suite.
4. **Verify and enable providers independently.** Run the checks below. Review the full diff, publish the Factory PR against main once the offline work passes, and link all three artifacts and the open campaign #3882. Obtain separate authorization before one synthetic designer-only call for each candidate provider. Capture only the bounded receipt with pinned harness revision, route, observed served model and tokens, status and elapsed time. Verify the bundle and absence of paid fallback and pilot mutations. Admit a provider to a live pilot only after its own verified call; keep unavailable providers explicit. This approval does not authorize a full four-arm campaign or a deployment.

## Tests

- `python -m pytest -q tests/e2e/unit` with a Nix-store Python on PATH for the acceptance sandbox. Cover fake launchers, missing profile and metadata, exhausted quota, attempted tool use, timeout, invalid output, and metered accounting.
- `ruff format --check scripts/e2e tests/e2e/unit`, followed by `python scripts/ratchet_lint.py --base origin/main --package scripts,tests` and the same command with `--tool mypy`. Use Factory CI's pinned Ruff 0.15.17 and mypy 1.18.2.
- `git diff --check origin/main...HEAD` and `python3 -I scripts/check_artifact_approvals.py --slug 2026-12-02-3882-native-subscription-designer`. Verify the changed file list against this plan.
- `unshare --user --map-root-user --net python3 -m scripts.e2e.run --slice acceptance-pilot --dry-run --cap-usd 60 --campaign native-designer-offline --evidence-root /tmp/factory-native-designer-offline`. Expect four planned arms and no driver launch.
- In the separately authorized smoke, use the new public preflight entry point with explicit provider and subscription mode, API and forwarded OAuth variables absent, and preflight-only scope. Require valid sanitized token evidence and no dollar charge in the receipt.

## Rollback

Disable the affected provider if a control or smoke fails. Revert the native launcher change through normal CI if an enabled route regresses. Preserve sanitized receipts and keep subscription mode closed until its checks pass again.

## Deviations

None yet.
