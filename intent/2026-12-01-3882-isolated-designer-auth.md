---
status: approved
approved_digest: d6013ce54a53030a
issue: 3882
author: olafkfreund
---

# Intent — Authenticate the isolated acceptance designer

## Problem

On December 1, the pinned TFactory designer returned a provider authentication failure in both independent acceptance arms. The signed-in Claude CLI and scoped Factory service reads passed preflight, but those checks did not exercise the designer's isolated SDK session. Both arms stopped before candidate dispatch, leaving the paired result inconclusive. [December 1 campaign evidence](https://github.com/olafkfreund/Factory/issues/3882#issuecomment-7306466801)

## Proposed outcome

The pilot can verify that its pinned designer authenticates through the same isolated SDK launch it uses during a journey. A bounded designer-only check returns a valid test bundle and runtime provider and model evidence, or a sanitized failure before campaign repository creation or build dispatch.

## Affected users and systems

Operators of the opt-in independent acceptance pilot, the Factory harness, and TFactory's isolated designer.

## Constraints

Keep the empty settings, disabled tools and MCP servers, isolated working directory, and diagnostic redaction. Keep credential handling scoped to the intended provider and principal. Retain the campaign's existing spend and dispatch controls. Any metered live check needs scoped authorization.

## Open questions

Which supported credential path authenticates from the isolated process under the campaign principal is still unverified. The spec should resolve that before implementation.
