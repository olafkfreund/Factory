---
status: approved
approved_digest: 28cf88c0aecdad25
intent_digest: f348090c0ca08eb0
issue: 3882
intent: intent/2026-12-02-3882-native-subscription-designer.md
---

# Spec — Restore native subscription authentication for the acceptance designer

## Design

Restore the acceptance-pilot workflow that uses the operator's subscription without asking for a Console key. Factory #3979 introduced explicit billing selection but enabled only Claude Console. The preceding designer passed `CLAUDE_CODE_OAUTH_TOKEN` to TFactory, and its recorded smoke returned HTTP 400 without a confirmed cause. Restore the subscription behavior by using native sign-in on the local runner.

For `--designer-preflight` and live `--slice acceptance-pilot`, default to Claude with subscription billing. Selecting `--designer-provider codex` or `agy` also defaults to subscription billing. Require an explicit Claude provider and explicit metered mode for the existing Console adapter. Select and check the requested route before preflight or any pilot mutation. A refused or exhausted subscription route ends the run.

Use the unmodified native client under the operator's own sign-in. Start with Claude Code and its structured print output. Verify first-party Claude sign-in in the same profile and effective launch environment. Use a temporary working directory and prove that the selected client flags and settings disable tools, MCP, hooks, unrelated instructions, and session persistence. Pass the synthetic design input on stdin. Exclude API credentials, forwarded OAuth, and alternate providers or gateways from the child environment. The native client handles its credential store. [Claude CLI reference](https://code.claude.com/docs/en/cli-reference) · [Claude plan usage](https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan)

Verify included usage separately from sign-in. For Claude, check that paid usage credits are disabled for the selected account. For Codex, verify ChatGPT sign-in and establish that paid credits cannot be consumed by the chosen profile. For Antigravity, verify native Google subscription sign-in, the effective `useG1Credits: false` setting, and isolation for headless execution. Require positive evidence tied to the selected profile and effective launch settings. Each provider remains unavailable until its checks and synthetic smoke pass. [Claude usage credits](https://support.claude.com/en/articles/12429409-manage-usage-credits-for-paid-claude-plans) · [Codex credits](https://help.openai.com/en/articles/12642688-using-credits-for-flexible-usage-in-chatgpt-plus-pro) · [Antigravity credits](https://antigravity.google/docs/cli/credits/)

Use the same checked launcher for a preflight and its journey designs. Reuse Factory's existing input and output limits, timeout, process cleanup, independent bundle validator, and sanitized evidence. Read the served model and observed token usage from native client metadata. A requested model or a claim inside the generated bundle cannot supply those values. Record successful subscription usage without a dollar figure. Keep the existing budget and reporting checks for explicitly metered designs and other metered work. The native route lives in Factory and has no TFactory checkout or SDK dependency.

## Alternatives rejected

- Revert the entire Factory or TFactory PR. That would reintroduce the failed forwarded-token path and remove the billing selection and evidence checks.
- Inherit the interactive shell environment or use native login status by itself. A client can load alternate credentials or configuration, and login status cannot establish whether paid fallback is disabled.
- Use the current `agent-mcp` review or ask mode as the acceptance designer. It can select a native backend, enforce a child MCP allowlist, and return structured output and usage. Its review modes still allow local reads and load global settings and hooks, and its result provides no independent proof of the served model or billing mode. Reuse for this pilot requires a launcher mode that satisfies the same preflight checks. Owner-operated build delegation and review can use the existing routing interface separately.

## Risks

Client upgrades or changed account configuration can invalidate the evidence. Recheck the selected route before launching it. A missing or ambiguous identity, billing control, isolation control, or usage result fails the design. Preserve sanitized diagnostics and keep raw client output out of evidence.

## Verification

- Run offline fixtures for native login and argument construction, missing and mismatched profiles, ambient credentials, unproven paid fallback, exhausted quota, denied tools, timeout, invalid bundles, and missing served model or usage. Verify subscription defaults and prove that refusal never launches a metered route or starts a pilot mutation.
- Run the existing E2E unit suite, format and lint checks, mypy ratchet, artifact checks, and network-isolated dry run. Confirm that explicitly metered designs preserve their existing budget and evidence behavior.
- After separate authorization, verify one designer-only synthetic call per provider. Require an independently validated bundle and a sanitized subscription receipt containing the served model and observed token usage. Enable providers independently on the evidence from their own smoke.
