---
status: approved
approved_digest: 8cf2235a351dc0d4
intent_digest: b948605db6781167
issue: 4024
intent: intent/2026-12-12-4024-uppercase-scheme.md
---

# Spec: a URL credential is redacted whatever the case of its scheme

## Design

Stacked on #4023 (`fix/4023-redact-linear`), which left the pattern as `(?P<scheme>[a-z][0-9+.-]*://)(?P<user>[^:@/\s]+):(?P<secret>[^@/\s]+)@`.

- **D1 The pattern.** In `shared/factory-common/factory_common/secrets.py`, the first class of `url-userinfo` becomes `[A-Za-z]`:

  `(?P<scheme>[A-Za-z][0-9+.-]*://)(?P<user>[^:@/\s]+):(?P<secret>[^@/\s]+)@`

  The scheme part still starts at the last letter before `://`, now of either case. The comment from #4023 is updated to name `[A-Za-z0-9+.-]` as the class not to widen back to.
- **D2 What it matches.** Exactly what the plain form `[A-Za-z][A-Za-z0-9+.-]*://…` matches: a `://` preceded by a run of scheme characters that holds a letter of either case. That is the #4023 argument with uppercase letters added to the run. Every URL the old pattern matched still matches, with the same `secret`.
- **D3 Still linear.** An attempt starts at a letter and reads only the digits and `+ . -` after it, so each character is read by at most one attempt.
- **D4 The vendored copy.** `shared/factory-cli/factory_cli/_vendor/factory_common/secrets.py` gets the same bytes. `transport.py` is not changed: `_URL_USERINFO_RE` already uses `[a-zA-Z]`.
- **D5 Tests**, in `shared/factory-common/tests/test_secrets.py`:
  - New: `HTTPS://`, `httpS://` and `GIT+SSH://` URLs (each ends in an uppercase letter, so each leaks today) are redacted with their context kept, and reported by `scan` and `contains_secret`.
  - The #4023 equivalence tests compare against a reference pattern. The reference becomes the plain form of the new rule, `[A-Za-z][A-Za-z0-9+.-]*://…`, and the `HTTP://u:p@h` case loses its "not matched" comment. A separate test keeps the old lowercase reference and asserts that every lowercase-scheme match is unchanged.
  - Two more timing cases, `"X" * 17000` and `"aB" * 8500`.

## Alternatives rejected

- `re.IGNORECASE` on the pattern: also makes the `user` and `secret` classes and every later edit case-insensitive by accident, and `_p` is shared by the whole table.
- `(?i:[a-z])` inline: the same result, harder to read than `[A-Za-z]`.
- Lowercase the text before matching: the redacted output must keep the original text.

## Risks

- More text matches: `X://a:b@` with an uppercase letter before `://` is now redacted. That is the intended widening; a false positive costs a placeholder in a log line.
- The portals keep the gap until their pin bump.

## Verification

- O1: the three new redaction cases and their `scan` and `contains_secret` assertions. They fail before the change.
- O2: the lowercase-unchanged test, the equivalence tests against the plain form, the timing tests including `"X" * 17000` and `"aB" * 8500`, and the existing tests in `test_secrets.py`, `test_org_context.py` and `test_factory_cli.py`.
- O3: `cmp` of the two files and `test_vendored_factory_common_matches_canonical`.
