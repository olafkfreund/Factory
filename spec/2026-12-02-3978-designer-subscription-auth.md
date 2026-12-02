---
status: approved
approved_digest: a7af3779bf25c80b
intent_digest: 20103991c2c15000
issue: 3978
intent: intent/2026-12-02-3978-designer-subscription-auth.md
---

# Spec — Authenticate the acceptance designer with provider subscriptions

## Design

Require an explicit designer provider and billing mode for a live run. Support Claude, Codex and Antigravity in subscription mode on the operator's local pilot runner. Support Claude Console as the separately selected metered route. Leave the dry-run entry point independent of credentials.

Run one bounded design through the provider-native client. The owner signs in directly with that client in a dedicated runtime profile. Factory receives a profile reference and non-secret auth status. It does not read, copy or broker credential files. Reuse the existing Factory designer input, fixture, subprocess boundary, response validation, revision pins and evidence writer. Reuse an existing provider launcher where it can enforce the required isolation and return the required evidence. Keep the designer process on an isolated temporary cwd with only the explicitly selected credential or authentication back end available. Disable tool execution, MCP, project and user instructions, and session persistence. Bound output, runtime and attempts. A launcher that cannot demonstrate these guarantees remains unavailable.

| Route | Auth and evidence required before admission |
| --- | --- |
| Claude subscription | Use the owner's direct login on unmodified Claude Code for eligible individual use. Confirm Claude.ai sign-in and subscription billing on the actual runner. Keep the route unavailable for service use the provider does not support. |
| Codex subscription | Use the operator's ChatGPT sign-in on the local Codex client and force ChatGPT login. Require matching native account-mode evidence. |
| Antigravity subscription | Use `agy` with its native Google sign-in and an explicitly selected subscription profile. Require evidence of that billing choice. The existing agent-mcp Antigravity backend is disabled on this host, so a launcher must be proven before enabling the route. |
| Claude metered | Accept a Console API key via runtime injection for the isolated Claude launcher. Use the existing budget reservation, SDK guard and measured-cost reconciliation, including failure handling. |

Reject ambient API keys, gateway credentials, pay-as-you-go settings and other profiles on subscription routes. Check that the selected profile does not permit metered fallback or overage on the launch surface. Refuse an unknown billing mode or an unexplained model change instead of guessing or retrying on another route. A successful record includes the provider, verified model and billing mode, observed usage and duration. Subscription evidence uses observed usage without a dollar figure. A missing required value blocks admission. Keep the existing accounting distinction between an unknown metered charge and zero spend.

Capture the failure stage and a fixed category from trusted launcher status or known structured provider fields. Distinguish unavailable runtime, sign-in, entitlement, request rejection, quota, deadline, invalid bundle and missing evidence when the provider supplies a reliable signal. Keep an unclassified failure for ambiguous cases. Discard raw output and diagnostics. The previous HTTP 400 remains unclassified.

Provider references: [Claude usage and authentication](https://code.claude.com/docs/en/legal-and-compliance), [Codex authentication](https://developers.openai.com/codex/auth/), [Antigravity authentication](https://antigravity.google/docs/cli/install/) and [Antigravity headless mode](https://antigravity.google/docs/cli/headless/).

## Alternatives rejected

- Repeat the same forwarded Claude token smoke. It would neither diagnose the prior HTTP 400 nor prove the other two routes.
- Share a provider credential or silently fall back to metered billing. This loses account and spend attribution.
- Introduce a provider gateway or generic credential broker. The pilot requires native sign-in on owner-controlled launch surfaces.

## Risks

Native CLI support for account status or streamed usage does not prove entitlement, isolation, served identity or subscription billing in this harness. Profiles can expire or acquire metered overage settings. The provider may suppress failure detail or omit usage. Treat every affected route as unavailable until those checks pass. Standardized failure evidence must never contain direct provider text, profile data, or secrets.

## Verification

Use offline launcher fixtures to exercise all four routes, provider/model and mode mismatches, missing or expired sign-in, unknown usage, capped metered cost, timeout, credential isolation and safe diagnostics. Verify failed preflights block repository creation, onboarding and dispatch. Preserve the dry-run behavior and the existing bundle validation checks.

With separate authorization for each launch, run one designer-only smoke per route against the same synthetic fixture and verify the sanitized receipt. Keep the API-key smoke within the existing $1 reservation and account for any observed charge. Subscription smoke results demonstrate only the authenticated route tested. A failed or unverified provider stays unavailable. No deployment or four-arm campaign is part of this verification.
