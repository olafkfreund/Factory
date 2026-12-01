---
status: approved
approved_digest: 9a9e63d87a156f67
intent_digest: d6013ce54a53030a
issue: 3882
intent: intent/2026-12-01-3882-isolated-designer-auth.md
---

# Spec — Authenticate the isolated acceptance designer

## Design

Make the opt-in designer accept one explicitly supplied, owner-approved Claude OAuth credential through the existing `CLAUDE_CODE_OAUTH_TOKEN` interface. Give the designer subprocess only that credential and the runtime variables needed to launch the SDK, such as PATH and certificate configuration. Establish its temporary home and working directory before constructing the SDK client. The acceptance-design branch in TFactory's `apps/backend/core/client.py` passes the credential directly to the SDK and fails with a fixed diagnostic if it is absent. It does not pick a credential from a TFactory profile, inherit an Anthropic proxy route, or fall back to a different account. Existing non-pilot client paths keep their credential behavior.

In Factory, reuse `scripts/e2e/acceptance.py` and the pinned designer launcher for a preflight on a tiny, local synthetic fixture with one acceptance criterion. Use the same input validation, model route, response validation, and child isolation as a live design. Require a valid test bundle, an SDK-observed provider and model, and a valid cost receipt. Run it before creating repos, onboarding services, or dispatching tasks. The actual journeys still generate their own bundles from their approved inputs. Use the existing clean-checkout pins and record the preflight revisions, served provider and model, elapsed time, and measured cost. Keep fixture output and credentials out of the evidence.

The preflight makes one bounded designer call per authorized live invocation. Reserve up to $1 of the campaign cap for it, use the SDK budget option plus the existing single-turn and timeout limits, and reconcile the returned cost before admitting any journey. The SDK ceiling is a provider control, not a guarantee of zero overrun. A missing receipt, excess cost, auth failure, or invalid bundle aborts the invocation. A designer-only smoke can exercise the same check under separately authorized metered access without invoking Factory services. Dry runs remain offline.

## Alternatives rejected

- Use `claude auth status` as the gate. The December 1 CLI check passed while both isolated SDK sessions failed.
- Copy the normal Claude home or use the normal project SDK session. The designer would inherit material outside its approved context.
- Fall back to another profile, a proxy route, or a different model. That could authorize billing or disclose the fixture under an unintended principal.

## Risks

An explicit OAuth credential may still be rejected or expire mid-campaign. The supported SDK interface is present, but the campaign principal's ability to use it remains unverified until a separately authorized smoke succeeds. A later journey auth failure remains a sanitized failed design and follows the existing dispatch guard. A valid preflight adds one measured model call, which reduces the available campaign allocation.

## Verification

- TFactory tests prove explicit credential selection, missing-credential refusal, and SDK options that prevent tool use, MCP, settings, and memory. Use synthetic credential values to assert they never appear in diagnostics or evidence.
- Factory tests use a fake designer to show failures prevent repository creation, onboarding, and dispatch. A successful receipt is recorded and counted exactly once before allocations. The dry run makes no provider call.
- With separate metered authorization, run the same pinned designer through the synthetic fixture. Verify the bundle, served provider/model, cost, and sanitized evidence before authorizing another four-arm pilot.
