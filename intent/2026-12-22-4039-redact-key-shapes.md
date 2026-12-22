---
status: approved
approved_digest: d50b49995108d939
issue: 4039
author: olafkfreund
---

# Intent: redact() leaves no part of a private key or credential behind

## Problem

`factory_common.secrets`, the hub's redaction helper, can leave part of a value in its output. Reproduced on `origin/main` (`3b8aa364`) with fake values:

1. A key whose header label is `ENCRYPTED PRIVATE KEY` is not recognised at all: `redact()` returns it unchanged and `contains_secret()` says clean.
2. A block whose END line carries a different label from its BEGIN line is cut at that first END line, and what follows stays.
3. The rules run one after another on text already changed. A rule that runs earlier can consume the start of what a later rule needs: a token directly followed by a key header leaves the key body, a token directly followed by a URL leaves the URL password.

The gaps were found while planning the re-vendor into the portals (branch `docs/revendor-4023-4029`) and olafkfreund/AIFactory#2351. #4033, which made the key body part of the match, is closed.

## Proposed outcome

- **O1.** A block with any upper-case private-key label, `ENCRYPTED` included, is reported by `scan()` and `contains_secret()` and removed whole by `redact()`.
- **O2.** A block is closed only by an END marker with its own label. When there is none, `redact()` removes everything from the BEGIN line to the end of the text.
- **O3.** `redact()` removes every span that any rule finds in the original text, whatever the order of the rules, and still removes everything it removes today.
- **O4.** Public keys, certificates, certificate requests, messages and ordinary text, including text between two complete blocks, come out unchanged.
- **O5.** Matching and redaction stay linear in the length of the text.
- **O6.** The copy vendored into `factory-cli` is byte-identical to the canonical file.

## Affected users and systems

Every `redact()`, `scan()` and `contains_secret()` caller: the hub (org context pack), `factory-cli`, and, after a later re-vendor, AIFactory, CFactory, PFactory and TFactory.

## Constraints

- Where a choice is needed, fail closed: redact more, not less.
- One source of truth: the fix is in the hub; product repositories re-vendor it in their own pull requests.
- Stdlib only.
- The repository is public: test values are clearly fake and no test file holds a key-shaped line.
- No deploy from the hub.

## Open questions

None.
