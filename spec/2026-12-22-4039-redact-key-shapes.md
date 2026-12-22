---
status: approved
approved_digest: 39f6a9a9e67edbb4
intent_digest: d50b49995108d939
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

- The label is a run of capitals, digits and spaces that ends in `PRIVATE KEY`, with the PGP ` BLOCK` suffix. It covers every label listed today and `ENCRYPTED`, and a new label of that form does not reopen the gap. `PUBLIC KEY` and `CERTIFICATE` do not match. The class is not word-aware: a label such as `NONPRIVATE KEY` matches (removes more), and a hyphenated label does not match (the missing dash is what keeps matching linear).
- `(?P=label)` ties the END marker to its own BEGIN line. No such marker: the second branch takes the rest of the text. As today, the marker is not required to start a line, so that keys inside JSON strings, indented blocks and one-line keys still close.
- Linear: the label class holds no dash, so one header's label run cannot reach the next header, and only one split of the run is followed by the five dashes. The first header without its END line takes the whole rest of the text.
- The group is named `label`, not `secret`, so the whole block is still replaced by one placeholder, and a caller that uses `.regex.sub` (AIFactory's task logger) is unaffected.

### D2. `redact()` reads the original text

`redact()` collects spans, in the offsets of the untouched text, from two views, and removes their union:

1. every match of every rule on the **original** text (the `secret` group where the rule has one, else the whole match);
2. **what `redact()` removes today**: the rules applied one after another, with the private-key rule as it is before this change (a block ends at the first END marker of any listed label), on a working copy where each removed character becomes `*`, so the offsets do not move. On the same copy the current rules are then applied one after another.

The first pass of view 2 is today's behaviour by construction, so nothing removed today survives. The second pass lets a later rule see past a block that only the new key rule removes, so a URL password around such a block is removed for every label (diff review). A third view follows: the original text with every span found by views 1 and 2 masked, with the current rules applied to it one after another. It is needed because a token in view 2 can run into a key's header and hide the key from its rule, and the URL rule then cannot see past the block (diff review). It only adds spans. View 1 closes the three gaps. The old private-key regex stays in the module as a private rule used only by view 2.

The spans are sorted and the overlapping ones merged; spans that only touch stay separate. Each becomes one placeholder. The span collection is a private helper, `_spans(text)`, so the tests can compare it with applying the rules one after another.

`*` behaves like the placeholder for every rule: no token, header or scheme class matches either, and both hold no space, `/` or `@`.

`scan()` and `contains_secret()` already read the original text; their code does not change. `SecretPattern.redacted` stays as it is. The table comment and the docstrings are updated to say what `redact()` now does.

### D3. Copies

`shared/factory-cli/factory_cli/_vendor/factory_common/secrets.py` is made with `cp`. The product repositories re-vendor after the merge, each in its own pull request. The re-vendor planned for #4023 and olafkfreund/AIFactory#2351 can then pin this commit.

## Alternatives rejected

- Add `ENCRYPTED ` to the label list: the next unlisted label repeats the gap.
- Move the private-key rule to the top of the table: fixes only the key case; a token before a URL or before an `Authorization` header still leaves a value.
- Original-text spans, then today's loop over the output, or view 2 with the new private-key rule (masking everything, or keeping `@`): the two plan reviews showed inputs where each leaves part of a URL password that is removed today.
- Original-text spans only: simpler, but a URL password that spans a key block would no longer be removed.
- Require an END marker to start a line: breaks keys inside JSON strings and indented or one-line keys, and does not stop a quoted marker that sits on its own line.
- Close a block at the last END line of any label: would remove ordinary text between two keys.
- A second, local pattern in a product repository: two rules that drift apart is how these gaps arose.

## Risks

Accepted trade-offs, all toward removing more:

- A mismatched END line no longer closes a block, so the text after it is removed up to the matching END line, or to the end. This includes a cut key followed by a complete key with another label, where the later text survives today.
- A header line quoted in prose with no END line removes the rest of the text. That is true today for the listed labels and now also for `ENCRYPTED` and other labels.
- Overlapping matches become one placeholder, so output can hold fewer placeholders than today.
- Each rule now reads the text several times (original and masked copies), and the module holds a second, private form of the key rule.
- Leak gates built on `contains_secret()` now also report encrypted keys.
- Product repositories keep today's behaviour until they re-vendor and release.

Not covered, unchanged from today:

- interleaved blocks (BEGIN A, BEGIN B, END A, END B): the tail of B stays;
- an END marker with the block's own label quoted inside the block closes it there;
- the start of a URL password that holds a block with a foreign END line before its own: the URL rule does not see past the rest of the block;
- two key blocks used as two dictionary keys in `factory-cli`'s `redact_structure()` collapse into one entry, as any two secrets used as keys do today;
- the four-dash SSH2 header form, PuTTY key files, lower-case labels;
- a key cut inside its header or at its start, and callers that redact one line at a time.

## Verification

- O1: new label cases in `test_secrets.py` for `scan`, `contains_secret` and `redact`; red before.
- O2: crossed and foreign END line cases; red before.
- O3: exact-output cases for token-then-key, token-then-URL, token-then-header and URL credentials around a key block; a seeded comparison, with the old key rule written out in the test, showing that nothing removed today survives.
- O4: public key, certificate, request, PGP public key and message, and prose cases; the existing between-two-keys and clean-text tests.
- O5: new long inputs under the existing time budget and the existing doubling test.
- O6: `cmp` and `test_vendored_factory_common_matches_canonical`.

A throwaway prototype of D1 and D2 (not committed) passed the existing tests and the plan's new ones in `test_secrets.py` and `test_org_context.py` (130 cases; the new ones for the three gaps fail on `main`), left nothing that today's `redact()` removes in 300,000 seeded strings, and kept six long inputs (16 to 23 KB) within 3.4 times the short-lines baseline, each close to linear at four times the size.
