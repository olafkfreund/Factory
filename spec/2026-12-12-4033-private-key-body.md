---
status: approved
approved_digest: dec8fad144536395
intent_digest: cffe571f382fc1ca
issue: 4033
intent: intent/2026-12-12-4033-private-key-body.md
---

# Spec: redact() removes a private key's body, not only its first line

## Design

### D1. The pattern (`shared/factory-common/factory_common/secrets.py`, the `private-key-block` entry)

From

```
-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----
```

to

```
-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY(?: BLOCK)?-----(?:[\s\S]*?-----END (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY(?: BLOCK)?-----|[\s\S]*)
```

- The first branch runs from the BEGIN line to the nearest END line, so a whole block is one match and two blocks are two matches with the text between them untouched.
- The second branch applies only when no END line follows: the match then runs to the end of the text. This is the cut key. The org context pack reads a file only up to its byte cap plus an overlap, so a key that crosses that limit arrives without its END line.
- `[\s\S]` and not `.` with a flag: the table compiles patterns without flags, and a key inside a JSON string has `\n` escapes in place of newlines; both forms are covered.
- `(?: BLOCK)?` on both lines covers PGP armor, `-----BEGIN PGP PRIVATE KEY BLOCK-----`, the only form GnuPG writes. The old list's `PGP ` label never matched a real key, so a PGP private key passed `redact()`, `scan()` and `contains_secret()` whole (plan review F7).
- The END label is not tied to the BEGIN label. A block ends at the first private-key END line of any kind.
- The entry keeps its name `private-key-block`; its description becomes "PEM/OpenSSH private key, header through footer (or to the end of the text when the footer is missing).". A short comment above it says why the second branch exists and that removing it makes the pattern quadratic (D3).
- No named `secret` group: the whole match is replaced by one placeholder, as today.

### D2. `scan()` and `contains_secret()`

- No code change. Every text that matched before still matches, because the new pattern matches wherever the old one did. PGP armor is detected in addition.
- `scan()` now returns the whole block as the matched text for this pattern, not only the header line. Its docstring already says callers must redact before displaying a finding. No caller in the hub or the product repositories prints the span: PFactory's `factory_common_invariants.py` only tests whether the list is empty.

### D3. Linear time

- With the second branch, a text of many BEGIN lines and no END line is matched once: the first BEGIN takes everything. Without it, every BEGIN line would scan to the end of the text and fail, which is quadratic.
- Measured with the full `redact()` on about 17 KB inputs (many BEGIN lines without END; one BEGIN and a long body; BEGIN/END pairs; BEGIN lines with a near-miss END): 0.3 to 0.6 times the time of the 16.9 KB short-lines baseline, and doubling the input doubles the time (1.95 to 2.00).

### D4. The vendored copy

`shared/factory-cli/factory_cli/_vendor/factory_common/secrets.py` is copied from the canonical file (`cp`), never edited. `test_vendored_factory_common_matches_canonical` checks it.

### D5. The product repositories

AIFactory (two copies), CFactory, PFactory and TFactory vendor `factory_common` behind a pin file (`.hub-sha`) and a drift gate. There is no sync script in the hub or in those repositories; each copy is updated by a byte copy plus a pin bump in that repository's own pull request. That is post-merge work, so the issue is referenced (`Refs #4033`), not closed, by the hub change; it closes when all five copies hold the merged commit.

## Alternatives rejected

- **Match to the END line only, no fallback.** A cut key would keep its body, and many BEGIN lines without an END would take quadratic time.
- **Redact to the next blank line or a fixed number of lines.** PEM bodies have no blank line to rely on (OpenSSH keys have none; encrypted PEM has one after its headers), and any fixed count is wrong for some key size.
- **A second pattern for the body** (long base64 runs). That is the entropy scanner this module says it is not; it would redact ordinary base64 in docs.
- **Keep the BEGIN line and redact only the body** (a named `secret` group). The header carries no information worth keeping, and one placeholder for the whole block is simpler to reason about.
- **Tie the END label to the BEGIN label.** A backreference adds cost and a mislabelled END would then redact to the end of the text, which is a larger loss for no gain.
- **Add `ENCRYPTED PRIVATE KEY` now.** A real gap in the header list, but the key is passphrase-protected and it changes what is detected, not how much is redacted. See Risks. PGP armor is taken now (D1): its key is often unprotected and the list already meant to cover it.
- **Fix AIFactory's own `task_logger/transcript.py` `_PRIVATE_KEY` here.** It is a separate pattern in another repository (it needs a same-label END line, so a cut key and PGP armor pass). Filed as its own AIFactory issue.

## Risks

- **A BEGIN line without an END line redacts the rest of that text.** Accepted in the issue. In a file that merely quotes a header line (a doc explaining PEM), everything after it in that file is replaced by the placeholder. The org pack shows less; nothing leaks.
- **Log lines.** A caller that redacts a key one line at a time still keeps the body lines, because each line is a separate text. This change does not fix line-by-line callers; none is known in the hub.
- **A key cut at its start.** A body without its BEGIN line is not recognised. Out of scope.
- **Header kinds not in the list.** `-----BEGIN ENCRYPTED PRIVATE KEY-----` is not matched today and is not matched after this change. A follow-up issue is filed for it.
- **More texts trip the leak gates.** A text holding PGP private-key armor now fails `contains_secret()`. That is the intended detection.
- **Timing tests on a loaded machine.** The existing budget is 20 times the baseline; the measured values are below 1.

## Verification

- O1: a whole RSA key between two lines of text: the result is the text before, one placeholder, the text after; no body line and no END line remain. Red on `main`. The same for a PGP armor block, which is also one `scan()` finding. Red on `main`.
- O2: two keys with a line between them: two placeholders, the line kept. Red on `main`.
- O3: a key without its END line: everything from BEGIN on is one placeholder; the text before is kept. Red on `main`. The same through `build_org_context` is covered by the existing org-context tests staying green plus one case with a key in `CLAUDE.md`: the body is not in the pack.
- O4: the existing detection tests stay green; new timing cases in `_LONG_INPUTS` for many BEGIN lines without END, one BEGIN with a long body, BEGIN/END pairs and BEGIN with near-miss END lines; a key inside a JSON string (escaped newlines) is redacted.
- O5: `cmp` of the two files and `test_vendored_factory_common_matches_canonical`.
