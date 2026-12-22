---
status: draft
issue: 4039
spec: spec/2026-12-22-4039-redact-key-shapes.md
tiers:
  1: "heavy — secret-redaction pattern used across the fleet; a wrong one leaks key material or turns redact() quadratic"
  2: "heavy — changes how redact() applies every secret rule; a wrong merge leaks a value"
reviewers:
  - codex (plan) # heavy steps; independent read before approval
  - codex (diff) # every task gets a diff review, by a provider other than the implementer
files:
  - intent/2026-12-22-4039-redact-key-shapes.md
  - spec/2026-12-22-4039-redact-key-shapes.md
  - plan/2026-12-22-4039-redact-key-shapes.md
  - shared/factory-common/factory_common/secrets.py
  - shared/factory-cli/factory_cli/_vendor/factory_common/secrets.py # byte copy of the canonical file
  - shared/factory-common/tests/test_secrets.py
dependencies: []
---

# Plan: redact() leaves no part of a private key or credential behind

Factory hub, branch `fix/4039-redact-key-shapes` off `origin/main`. Two steps, in order, both done by the manager session; no coders. The pull request targets `main` and says `Refs #4039`: the issue closes when the product repositories hold the fix (Post-merge 1).

## Decisions carried from the spec

- **Problem.** `redact()` keeps (a) a key with the `ENCRYPTED PRIVATE KEY` label, (b) what follows an END line whose label differs from the BEGIN line, (c) a value whose start an earlier rule consumed (token then key, URL or header).
- **D1 pattern.** The `private-key-block` regex becomes `-----BEGIN (?P<label>[A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?)-----(?:[\s\S]*?-----END (?P=label)-----|[\s\S]*)`. Any upper-case private-key label; only its own END line closes it; without one the match runs to the end of the text. No group named `secret`. The name `private-key-block` stays.
- **D2 `redact()`.** Spans of every rule on the original text, overlapping ones merged (touching ones not), one placeholder each, then today's sequential loop once over the result. No span: the text is returned unchanged.
- **D3 copies.** The `factory-cli` copy is made with `cp`. Product repositories re-vendor later.
- `scan()` and `contains_secret()` do not change.
- **Fail closed, accepted:** a mismatched END line removes more than today, to the end of the text when no matching line follows; a quoted header line with no END line removes the rest; overlapping matches give one placeholder.
- **Not covered:** interleaved blocks, four-dash SSH2 headers, PuTTY files, lower-case labels, a key cut inside its header, callers that redact line by line.

## Done when

| Outcome | Proven by | When |
|---|---|---|
| O1 any upper-case private-key label is detected and removed whole | step 1 label and cut-key tests, red before | pre-merge |
| O2 a block is closed only by its own END line | step 1 crossed and foreign END line tests, red before | pre-merge |
| O3 every span any rule finds is removed, and nothing removed today survives | step 2 overlap, span and URL-password tests | pre-merge |
| O4 public keys, certificates and ordinary text are unchanged | `test_ordinary_text_survives`, existing between-keys and clean-text tests | pre-merge |
| O5 redaction stays linear | new `_LONG_INPUTS` cases, existing doubling test, mutant run | pre-merge |
| O6 the vendored copy is byte-identical | `cmp`, `test_vendored_factory_common_matches_canonical` | pre-merge |

## Steps

Shared setup for both steps:

```bash
cd <task worktree> || exit 1
export HOME=<empty scratch directory>
CANON=shared/factory-common/factory_common/secrets.py
COPY=shared/factory-cli/factory_cli/_vendor/factory_common/secrets.py
TESTS=shared/factory-common/tests/test_secrets.py
```

Test strings that look like key headers are built by concatenation, so no test file holds a key-shaped line. Add next to the existing `_KEY_*` constants:

```python
_PRIVATE = "PRIVATE" + " KEY"

def _line(kind: str, label: str) -> str:  # kind: BEGIN or END
    return "-----" + kind + " " + label + "-----"
```

`P` below is `secrets.PLACEHOLDER`; `L` is `_KEY_LINE`.

1. **The pattern (D1).** `shared/factory-common/factory_common/secrets.py`, the `private-key-block` entry (lines 98-107), and `shared/factory-common/tests/test_secrets.py`.

   Tests first:
   - `test_labels_the_list_missed_are_detected_and_redacted`, parametrized over `"ENCRYPTED "`, `"SSH2 ENCRYPTED "`, `"ANY "`: with `block = BEGIN + "\n" + L + "\n" + END`, `contains_secret(block)`, `scan(block) == [("private-key-block", block)]`, `redact("a\n" + block + "\nafter\n") == "a\n" + P + "\nafter\n"`.
   - `test_a_cut_encrypted_key_is_removed_to_the_end`: `redact("x\n" + BEGIN + "\n" + (L + "\n") * 3) == "x\n" + P`.
   - `test_a_crossed_end_line_does_not_close_a_key`: `"a\n"`, BEGIN RSA, `L`, END EC, `"tail"`, END RSA, `"after\n"` on separate lines gives `"a\n" + P + "\nafter\n"`.
   - `test_a_key_with_only_a_foreign_end_line_is_removed_to_the_end`: parametrized over (BEGIN RSA, END EC) and (BEGIN PGP with ` BLOCK`, END PGP without it): `"a\n"`, BEGIN, `L`, END, `"more\n"` gives `"a\n" + P`.
   - `test_an_encrypted_and_a_plain_key_keep_the_text_between`: two complete blocks with those labels give `"a\n" + P + "\nbetween\n" + P + "\nz\n"`.
   - `test_ordinary_text_survives`, parametrized: blocks (BEGIN, `L`, END) labelled `PUBLIC KEY`, `RSA PUBLIC KEY`, `CERTIFICATE`, `CERTIFICATE REQUEST`, `PGP PUBLIC KEY BLOCK`, `PGP MESSAGE`, and the prose `"An ENCRYPTED PRIVATE KEY block needs a passphrase; BEGIN PRIVATE KEY opens a plain one.\n"` (built from `_PRIVATE`). For each: `redact(text) == text`, `scan(text) == []`, `not contains_secret(text)`.
   - New `_LONG_INPUTS` entries, under the existing 20-times budget: `"encrypted-headers-no-end"` (ENCRYPTED BEGIN line times 600), `"crossed-end-lines"` ((BEGIN RSA, END EC) times 300), `"long-label-no-dashes"` (`"-----BEGIN " + (_PRIVATE + " ") * 1500`), `"long-label-then-end-lines"` (a BEGIN line whose label repeats `_PRIVATE` 700 times, then an END line with a shorter repeated label times 200).

   Red run: `pytest -q -p no:cacheprovider $TESTS`. Expected red: the label, cut-encrypted, crossed, foreign-END and encrypted-and-plain cases. Green before and after: the ordinary-text and long-input cases.

   Then set the regex to D1. Extend the comment above the entry with one line: the END line must carry the BEGIN line's label (#4039). Description: `PEM/OpenSSH private key, header through the footer with the same label (or to the end of the text when there is none).` Then `cp $CANON $COPY`.

   Mutant run for the timing tests, in the working tree only: remove `|[\s\S]*` and make the remaining group optional (`(?:...)?`), run `$TESTS`, record that the doubling test or a long-input case fails, restore.
   → verify by: `pytest -q -p no:cacheprovider shared/factory-common/tests` passes; `cmp $CANON $COPY` prints nothing.
   Deps: none
   Traps: never edit the vendored copy by hand; the END search stays lazy (`*?`), a greedy one joins two keys; the existing `test_private_key_header_detected` and `test_other_end_labels_close_a_private_key` must pass unchanged.
   Skills: none

2. **`redact()` reads the original text (D2).** Same two files (`redact()`, lines 151-161 before step 1).

   Tests first:
   - `test_a_key_straight_after_a_token_is_removed`, parametrized over `"xoxb-" + "1" * 12`, `"sk-ant-" + "a" * 12`, `"glpat-" + "x" * 20`: `redact(token + _KEY + "\nafter\n") == P + "\nafter\n"`.
   - `test_no_rule_consumes_what_another_needs`, parametrized (input, expected):
     - `"xoxb-" + "1" * 12 + "-https://u:fakepw@h"` gives `P + "://u:" + P + "@h"`;
     - `"sk-ant-" + "a" * 12 + "Authorization: Bearer faketokenvalue"` gives `P + ": Bearer " + P`;
     - `"Authorization: Bearer ghp_" + "a" * 36 + ".tail"` gives `"Authorization: Bearer " + P`.
   - `test_every_scan_span_is_removed`: for each input above, `all(span not in redact(text) for _, span in scan(text))`.
   - `test_a_url_password_around_a_key_is_still_removed`: `redact("https://u:pw" + _KEY + "@h") == "https://u:" + P + "@h"`.
   - `test_touching_keys_stay_two_placeholders`: `redact(_KEY + _KEY) == P + P`.
   - New `_LONG_INPUTS` entries: `"many-tokens"` (`("xoxb-" + "1" * 12 + " ") * 900`), `"many-overlaps"` (`("Authorization: Bearer ghp_" + "a" * 36 + "\n") * 250`).

   Red run: expected red: the token-then-key, rule-order and span cases. Green before and after: URL password, touching keys, long inputs.

   Then replace the body of `redact()`:

   ```python
   spans = sorted(
       match.span("secret") if match.groupdict().get("secret") is not None else match.span()
       for pattern in SECRET_PATTERNS
       for match in pattern.regex.finditer(text)
   )
   if not spans:
       return text
   merged = spans[:1]
   for start, end in spans[1:]:
       if start < merged[-1][1]:  # overlap: one placeholder; touching spans stay two
           merged[-1] = (merged[-1][0], max(merged[-1][1], end))
       else:
           merged.append((start, end))
   parts, done = [], 0
   for start, end in merged:
       parts += [text[done:start], PLACEHOLDER]
       done = end
   result = "".join([*parts, text[done:]])
   # A URL password that spans a replaced block only matches after the replacement.
   for pattern in SECRET_PATTERNS:
       result = pattern.regex.sub(pattern.redacted, result)
   return result
   ```

   The docstring says: every rule reads the original text, overlapping matches become one placeholder. In the table comment, replace "redaction applies every pattern" with "every pattern reads the original text". Then `cp $CANON $COPY`.

   Mutant run: delete the final sequential loop (return the joined string), record that `test_a_url_password_around_a_key_is_still_removed` fails, restore.
   → verify by: the commands under Tests.
   Deps: 1
   Traps: overlap is `start < previous end`, not `<=`; keep `SecretPattern.redacted` (the loop and the url-userinfo tests use it).
   Skills: none

## Post-merge

1. Re-vendor `factory_common` through the normal pin bump, one pull request per repository, each with `Refs olafkfreund/Factory#4039`: AIFactory (`apps/backend` and `apps/web-server`), CFactory `apps/backend`, PFactory `apps/web-server`, TFactory `apps/web-server`. Close #4039 when all five copies hold the merged commit. The pending re-vendor for #4023 and olafkfreund/AIFactory#2351 can pin this commit instead.
2. No deploy from the hub.

## Tests

```bash
pytest -q -p no:cacheprovider shared/factory-common/tests          # run test_secrets.py three times: timing must hold each time
cmp $CANON $COPY
<a Python with pytest and pyyaml> -m pytest -q -p no:cacheprovider shared/factory-cli/tests
pytest -q -p no:cacheprovider tests/ -k "secret or redact or url_safety or harness"
ruff check $CANON $TESTS && ruff format --check $CANON $TESTS
python3 -I scripts/check_artifact_approvals.py --slug 2026-12-22-4039-redact-key-shapes
```

Expected: all pass, `cmp` prints nothing. The `factory-cli` suite needs `pyyaml`, which the system `pytest` lacks; a portal's backend venv has it. Do not commit `graphify-out/` (not in `files:`). If pre-commit fails only on `test_mcp_remote_session_key` (stale local package), commit with `--no-verify` and record it under Deviations.

## Rollback

Revert the pull request: the pattern, `redact()`, the vendored copy and the tests go back together. No data or state changes. Reverting brings the gaps back, and a product repository that already re-vendored keeps the fix until its own pin is reverted.

## Deviations

None yet.

## Evidence

None yet.

## Review triage

Pending.
