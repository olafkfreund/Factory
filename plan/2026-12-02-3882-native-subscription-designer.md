---
status: approved
approved_digest: ee91c281dd616ee2
spec_digest: 28cf88c0aecdad25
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

1. **Prove the launcher prerequisites on the actual runner.** Start with Claude. Check the version and native auth mode without printing account identity. Confirm support for a single print turn, structured output, an empty tool set, strict empty MCP, no session persistence, and settings that prevent inherited instructions and hooks. Establish that these controls cover user, project, and managed settings in the effective launch environment. Check Claude's provider account Usage setting for paid credits disabled and bind the result to the same native account used to launch. Prefer a native, machine-readable billing signal tied to the chosen account. Otherwise, on an interactive owner-operated run, show the native account in the private terminal and require the operator to match it to the provider's own billing page and confirm included-only use for that invocation. Keep the native account identity and confirmation in process memory only. Immediately before each model call, query the native status again under the same effective launcher configuration and compare profile, account, auth mode, and policy with the verified snapshot. Noninteractive automation requires a machine-readable signal. Missing, changed, and mismatched evidence fail before launching. A sign-in flag, a lack of API-key variables, or a requested model alone does not prove included usage. The current host has managed hooks, an env block, and managed Claude instructions. Claude's setting-source flag leaves managed settings active, while its bare mode bypasses native sign-in. Do not inject settings that bypass managed policy. For Claude, verify an owner-authorized local runner with compatible policy or keep its route unavailable and record the infrastructure blocker. Host policy changes are outside this task. Record evidence and blockers in Deviations. Repeat independently for Codex with ChatGPT login and paid credits excluded, and for Antigravity with native subscription sign-in, effective `useG1Credits: false`, and headless tool and settings isolation. For Antigravity, an available CLI and a terminal sandbox do not establish tool denial. If a prerequisite cannot be demonstrated for a provider, keep its route unavailable. This checkpoint authorizes no live model turn, credential transfer, host setting change, or paid fallback.
2. **Implement the native launcher and validate its result.** In `scripts/e2e/acceptance_native.py` add the local launcher for providers that pass step 1. In `scripts/e2e/acceptance.py:159–195,205–291,302–388` share the existing launch limits and independent design validator where the two paths have the same requirements. Keep user credentials in the native client. Pass only a deliberate allowlist of runtime variables and exclude API keys, forwarded OAuth, proxies and alternate provider settings. Use a clean temporary cwd and the verified client controls. Feed only the approved fixture and design instructions to stdin. Use a bounded execution deadline and process-group cleanup, cap the bytes read before parsing, and discard raw stdout and stderr after extracting allowed fields. Build the validated design from generated bundle fields and independent native metadata. Require provider-specific served model identity and finite observed token counts. Reject untrusted identity, missing usage, tool activity, quota exhaustion, and incomplete responses with fixed diagnostics. Never use model text, a requested model alias, or a client cost estimate as billing evidence. Keep candidate profiles separate from a checked-in provider capability map in `acceptance_native.py`. Until a provider has a verified smoke, only the existing designer-only preflight may select its candidate profile and only after native account, billing, and isolation checks succeed. The live path checks the capability map and also repeats the per-run controls. Reject a live candidate before creating services. Bind the map entry to the approved launcher and verified client version. Test both candidate and enabled branches with fake clients. Scan generated bundle text with the existing Factory secret detector without attempting to retrieve the native credentials. Extend `tests/e2e/unit/test_acceptance.py` with fake processes for actual argument and environment control, metadata and malformed responses, timeouts, credentials, and denied routes. Run that file with pytest.
3. **Restore the CLI defaults and route-specific evidence.** In `scripts/e2e/run.py:980–1165,1500–1585` default pilot preflight and live runs to Claude subscription. A chosen Codex or Antigravity provider defaults to its subscription. Require both explicit Claude and explicit metered mode for Console. Keep TFactory checkout, interpreter, source marker and ancestry checks on that path. Resolve and use the same native launcher for both subscription entry points, without requiring a TFactory checkout. Fail before service construction or mutation if the route is unavailable. Use the selected route to populate the receipt's billing mode and identity requirements. For subscriptions, require verified served identity and token usage without a cost; skip reserve and release for the designer-only call. For metered calls, retain the pinned TFactory launcher, the existing $1-or-less reservation, Claude identity check, and measured-cost enforcement. In `scripts/e2e/stages.py:118,529–562,825–879,1220–1242`, keep the active lane guard for all work, apply the SDK allowance only to metered designs, and carry validated subscription usage through the existing receipt and monitor fields without a cost. Keep the suite pinned and validated, and keep the existing rule that subscription designs omit all-in dollar deltas and ceiling claims. Preserve unrelated pilot and dry-run behavior. Extend `tests/e2e/unit/test_wiring.py` and `tests/e2e/unit/test_harness.py` for defaults, both entry points, exhausted allowance, zero outbound service operations after preflight refusal, verified receipt propagation, and unchanged metered accounting. Run the changed test files and full E2E unit suite.
4. **Verify and enable providers independently.** Run the checks below. Review the full diff, prepare the PR against main and link all three artifacts and the open campaign #3882. Obtain separate authorization before one synthetic designer-only call for each candidate provider. Capture only the bounded receipt with pinned harness revision, route, observed served model and tokens, status and elapsed time. Verify the bundle and absence of paid fallback and pilot mutations. For each verified provider, update the capability map in a separate activation commit on the same PR, attach the sanitized smoke evidence, and rerun the offline gates and diff review for that commit. Publish the PR after offline checks, with only the providers whose smoke passed enabled. If approval or runner evidence is missing, publish only the offline work with that provider's live route disabled. Keep unavailable providers explicit. This approval does not authorize a full four-arm campaign or a deployment.

## Tests

- `python -m pytest -q tests/e2e/unit` with a Nix-store Python on PATH for the acceptance sandbox. Cover fake launchers, missing and mismatched profile, unproven paid fallback, missing metadata, exhausted quota, attempted tool use, timeout, invalid output, and metered accounting.
- `ruff format --check scripts/e2e tests/e2e/unit`, followed by `python scripts/ratchet_lint.py --base origin/main --package scripts,tests` and the same command with `--tool mypy`. Use Factory CI's pinned Ruff 0.15.17 and mypy 1.18.2.
- `git diff --check origin/main...HEAD` and `python3 -I scripts/check_artifact_approvals.py --slug 2026-12-02-3882-native-subscription-designer`. Verify the changed file list against this plan.
- `unshare --user --map-root-user --net python3 -m scripts.e2e.run --slice acceptance-pilot --dry-run --cap-usd 60 --campaign native-designer-offline --evidence-root /tmp/factory-native-designer-offline`. Expect four planned arms and no driver launch.
- In the separately authorized smoke, use the existing `--designer-preflight` entry point with explicit provider and subscription mode, API and forwarded OAuth variables absent, and preflight-only scope. Require valid sanitized token evidence and no dollar charge in the receipt.

## Rollback

Disable the affected provider if a control or smoke fails. Revert the native launcher change through normal CI if an enabled route regresses. Preserve sanitized receipts and keep subscription mode closed until its checks pass again.

## Draft review

Claude Opus rated the first draft NOT READY. The review found that the activation gate and per-run evidence inputs were unspecified, and that managed Claude settings can override assumptions about isolation. The manager confirmed the managed hooks, env block, and instruction file on the current host using names only. This draft adds separate candidate and live gates, a fresh account and billing check, a compatible-runner requirement, and explicit route-specific preflight and receipt checks. Claude is the independent reviewer because the Antigravity backend is disabled on this runner. Provider behavior and paid fallback remain unverified until their checkpoints.

## Deviations

### Step 1 runner checkpoint

- On p620, Claude Code 2.1.334 can see a first-party Claude native sign-in. Its CLI exposes empty built-in tools, strict empty MCP, and no session persistence. Its native launch still applies managed settings. The machine's active managed configuration includes hooks and an env block, and managed instructions are present. Claude documents that user-level overrides cannot disable managed hooks. The installed client's bare mode excludes native OAuth and keychain login. This host has not qualified for the approved Claude isolation requirement. [Claude hook controls](https://code.claude.com/docs/en/hooks#disable-or-remove-hooks)
- The owner selected an existing compatible runner. Read-only probes for p510 and razer could not establish either SSH host identity through the LAN or Tailscale routes. A trusted connection to an existing compatible runner remains required before validating its policy and native subscription profile.
- Codex 0.173.0 reports ChatGPT login. Its local app-server schemas provide typed account and usage metadata. Effective tool isolation, paid-credit exclusion, and observed served identity remain unverified. Antigravity 1.5.20 provides structured output and permission settings, and the agent-mcp backend is disabled locally. No native subscription account, effective credit setting, or complete headless tool isolation has been verified for that provider.

### Step 3 offline defaults

- The owner selected p620. Read-only checks found no running local guest or existing pilot container available for verification. The native launcher and receipt work remains gated by step 1. The independently testable part of step 3 restores subscription defaults for both pilot entry points and requires explicit Claude and metered flags before the Console adapter can be selected. All subscription routes continue to refuse before service setup on this runner.
