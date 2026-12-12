---
status: approved
approved_digest: cffe571f382fc1ca
issue: 4033
author: olafkfreund
---

# Intent: redact() removes a private key's body, not only its first line

## Problem

`factory_common.secrets.redact()` is the fleet's one function for taking secrets out of text. Its `private-key-block` pattern matches only the `-----BEGIN ... PRIVATE KEY-----` line. `redact()` replaces that line with the placeholder and leaves everything after it: the base64 body and the END line.

So the key itself survives redaction. Reproduced on `main` at `c6d40a26`: `redact()` of a text holding a 25-line RSA key returns the placeholder followed by all 25 body lines.

Where that matters:

- **Agent prompts.** The org context pack reads `CLAUDE.md`, CONTRIBUTING, AGENTS.md, ADRs and templates, runs them through `redact()` and puts the result in the agent system prompt (TFactory, AIFactory, PFactory, behind their org-context flags). A key pasted into one of those files reaches the model whole. A 1,950-byte key did in the probe that found this.
- **Logs and error strings.** Every caller that redacts a multi-line string holding a key keeps the body.

Not affected: `scan()` and `contains_secret()` see the header, so the leak gates that refuse such text still fire.

## Proposed outcome

- **O1.** `redact()` replaces a whole private key block, from its BEGIN line through its END line, with one placeholder. Text before and after the block is kept.
- **O2.** Two keys in one text are each replaced, and the text between them is kept.
- **O3.** A key that is cut off before its END line (the org context pack truncates at a byte cap) is replaced from its BEGIN line to the end of the text.
- **O4.** `scan()` and `contains_secret()` still report every text they report today, and redaction time stays linear in the length of the text.
- **O5.** The copy vendored into `factory-cli` is byte-identical to the canonical file.

## Affected users and systems

- Every `redact()` caller in the hub and, after the next pin bump, in AIFactory, CFactory, PFactory and TFactory.
- Agents that receive an org context pack; people reading logs.

## Constraints

- `secrets.py` stays stdlib-only and keeps its public names.
- No pattern may become super-linear: `redact()` runs on every org file and on log lines (Factory#4023).
- The vendored copy under `shared/factory-cli/factory_cli/_vendor/factory_common` is a byte copy, checked by a test.
- The product repositories hold their own vendored copies behind pin files and drift gates. They are updated by the normal pin bump after this merges, not in this change.

## Open questions

None. The issue names the trade-off and accepts it: a BEGIN line with no END line redacts the rest of that text.
