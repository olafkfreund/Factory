---
status: approved
approved_digest: 20103991c2c15000
issue: 3978
author: olafkfreund
---

# Intent — Verify subscription authentication for the acceptance designer

## Problem

The isolated acceptance designer's live smoke reached Claude and returned HTTP 400. The sanitized receipt established neither a served model nor spend, and the error category was too broad to identify what failed. The pilot needs to work with the owner's Claude, ChatGPT Codex, and Google Antigravity subscriptions. Each provider and execution surface must be verified independently.

## Proposed outcome

On the owner-operated pilot, select Claude Code, Codex, or Antigravity (`agy`) explicitly. Each available subscription route uses the owner's corresponding provider-native sign-in and produces a validated bundle with verifiable provider, model, billing mode, and usage evidence. A missing, inaccessible, or ineligible subscription leaves the pilot blocked and produces a safe, actionable diagnostic. Claude also has a separately selected Console API-key route for deliberately metered runs. Success on that route provides evidence only for metered authentication.

## Affected users and systems

The Factory acceptance pilot operator, the Factory harness, and whichever provider launchers implement the approved routes. The service repositories are affected only where their designer boundaries need a change.

## Constraints

- Use published provider authentication flows and prove entitlement on the actual launch surface. Keep provider credentials out of Factory storage, diagnostics and artifacts.
- Preserve the isolated synthetic preflight, bounded execution, bundle validation, and the gate ahead of repository creation, service onboarding and dispatch.
- Require explicit provider and billing selection. Refuse silent fallback to an API key, pay-as-you-go billing, another account, provider, or model. Subscription evidence records observed usage and selected mode. Unknown usage or billing mode stays unknown.
- Keep the existing capped accounting for the deliberately metered route. Any new live verification requires scope and authorization for the chosen route. No production deployment or four-arm run is part of this issue's initial verification.

## Open questions

- Which provider-supported launch surface can prove entitlement and isolation for each of the desired subscriptions in the pilot's runtime?
- Which structured information can each launcher expose to distinguish authentication, entitlement, request validation, and missing usage without retaining sensitive diagnostics?
