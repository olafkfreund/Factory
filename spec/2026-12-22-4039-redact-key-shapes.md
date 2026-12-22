---
status: draft
issue: 4039
intent: intent/2026-12-22-4039-redact-key-shapes.md
---

# Spec: redact() leaves no part of a private key or credential behind

## Design

All changes are in `shared/factory-common/factory_common/secrets.py`.

### D1. The private-key pattern

```
-----BEGIN (?P<label>[A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?)-----(?:[\s\S]*?-----END (?P=label)-----|[\s\S]*)
```

- The label is any run of capitals, digits and spaces ending in `PRIVATE KEY`, with the PGP ` BLOCK` suffix. It covers every label listed today and `ENCRYPTED`, and a label nobody listed does not reopen the gap. `PUBLIC KEY` and `CERTIFICATE` do not match.
- `(?P=label)` ties the END line to its own BEGIN line. No such line: the second branch takes the rest of the text.
- Linear: the label class holds no dash, so one header's label run cannot reach the next header, and only one split of the run is followed by the five dashes. The first header without its END line takes the whole rest of the text.
- The group is named `label`, not `secret`, so the whole block is still replaced by one placeholder, and a caller that uses `.regex.sub` (AIFactory's task logger) is unaffected.

### D2. `redact()` reads the original text

1. Collect the span of every match of every rule on the untouched text (the `secret` group where the rule has one, else the whole match).
2. No span: return the text unchanged.
3. Sort the spans and merge the ones that overlap. Spans that only touch stay separate. Replace each with one placeholder.
4. Run today's sequential loop once over that result. It keeps the one kind of match that exists only after an earlier replacement: a URL password that spans a replaced block.

`scan()` and `contains_secret()` already read the original text; their code does not change. The table comment and the docstrings are updated to say what `redact()` now does.

### D3. Copies

`shared/factory-cli/factory_cli/_vendor/factory_common/secrets.py` is made with `cp`. The product repositories re-vendor after the merge, each in its own pull request. The re-vendor planned for #4023 and olafkfreund/AIFactory#2351 can then pin this commit.

## Alternatives rejected

- Add `ENCRYPTED ` to the label list: the next unlisted label repeats the gap.
- Move the private-key rule to the top of the table: fixes only the key case; a token before a URL or before an `Authorization` header still leaves a value.
- Span union without step 4: loses a match that `redact()` makes today.
- Close a block at the last END line of any label: would remove ordinary text between two keys.
- A second, local pattern in a product repository: two rules that drift apart is how these gaps arose.

## Risks

Accepted trade-offs, all toward removing more:

- A mismatched END line no longer closes a block, so the text after it is removed up to the matching END line, or to the end. This includes a cut key followed by a complete key with another label, where the later text survives today.
- A header line quoted in prose with no END line removes the rest of the text. That is true today for the listed labels and now also for `ENCRYPTED` and other labels.
- Overlapping matches become one placeholder, so output can hold fewer placeholders than today.
- Text that holds a secret is now read twice by each rule. Clean text costs what it did.
- Leak gates built on `contains_secret()` now also report encrypted keys.
- Product repositories keep today's behaviour until they re-vendor and release.

Not covered, unchanged from today:

- interleaved blocks (BEGIN A, BEGIN B, END A, END B): the tail of B stays;
- the four-dash SSH2 header form, PuTTY key files, lower-case labels;
- a key cut inside its header or at its start, and callers that redact one line at a time.

## Verification

- O1: new label cases in `test_secrets.py` for `scan`, `contains_secret` and `redact`; red before.
- O2: crossed and foreign END line cases; red before.
- O3: token-then-key, token-then-URL and token-then-header cases and a check that no `scan()` span survives, red before; the URL-password-around-a-key case, green before and after and failing without step 4.
- O4: public key, certificate, request, PGP public key and message, and prose cases; the existing between-two-keys and clean-text tests.
- O5: new long inputs under the existing time budget and the existing doubling test.
- O6: `cmp` and `test_vendored_factory_common_matches_canonical`.

A throwaway prototype of D1 and D2 (not committed) closed all the reproduced cases, passed the 96 tests in `test_secrets.py` and `test_org_context.py`, and kept seven long inputs (16 to 23 KB) within 2.6 times the short-lines baseline and close to linear up to four times that size.
