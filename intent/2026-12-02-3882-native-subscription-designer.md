---
status: approved
approved_digest: f348090c0ca08eb0
issue: 3882
author: olafkfreund
---

# Intent — Run the acceptance designer on native subscriptions

## Problem

Factory's acceptance pilot asks for a Claude Console API key when it uses the metered designer. The owner wants the pilot to use the included allowance from their Claude, ChatGPT Codex, or Google Antigravity subscription. Factory currently refuses all three subscription routes even when the native client is signed in.

## Proposed outcome

On the local pilot runner, the owner can choose a signed-in provider and run the designer-only preflight using that provider's included subscription allowance. Factory records the provider, served model, and token usage from the client. It stops before pilot actions if it cannot verify the route or the included allowance is exhausted.

Verify Claude first because its native sign-in is already confirmed. Verify Codex and Antigravity independently before enabling each route.

## Affected users and systems

The owner-operated Factory acceptance pilot, its local runner, and the native Claude Code, Codex, and Antigravity clients.

## Constraints

- Use each provider's native sign-in. The owner supplies no API key or forwarded token for this workflow.
- Keep paid fallback disabled and retain the existing checks for tool isolation, acceptance bundle validation, and evidence.
- Verify each provider on a synthetic designer-only preflight before admitting the full pilot. Use offline fixtures until the relevant live smoke is authorized.

## Open questions

Which native account and usage signals can the local runner verify for each provider? Resolve that in the spec and keep unverified routes unavailable.
