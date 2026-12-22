---
status: approved
approved_digest: d6b713c642dc819c
spec_digest: 39f6a9a9e67edbb4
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
- **D1 pattern.** The `private-key-block` regex becomes `-----BEGIN (?P<label>[A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?)-----(?:[\s\S]*?-----END (?P=label)-----|[\s\S]*)`. The label is a run of capitals, digits and spaces ending in `PRIVATE KEY` (no hyphens); only an END marker with the same label closes it, wherever in a line it stands; without one the match runs to the end of the text. No group named `secret`. The name `private-key-block` stays.
- **D2 `redact()`.** The union, in original offsets, of (1) every rule's matches on the original text and (2) what `redact()` removes today: the rules applied one after another with the pre-change private-key rule, on a copy masked with same-length `*`, followed on the same copy by the current rules, one after another. Overlapping spans merge, touching ones do not; one placeholder each. A third view then removes every span found so far from the original text, the same way, and applies the current rules to it one after another, because a token in the second view can run into a key header and hide the key from its rule.
- **Order of the steps.** D2 first, then D1; step 2 keeps the old key regex as `_FIRST_END_KEY` for view 2.
- **D3 copies.** The `factory-cli` copy is made with `cp`. Product repositories re-vendor later.
- `scan()` and `contains_secret()` do not change.
- **Fail closed, accepted:** a mismatched END line removes more than today, to the end of the text when no matching line follows; a quoted header line with no END line removes the rest; overlapping matches give one placeholder.
- **Not covered:** interleaved blocks, a same-label END marker quoted inside a block, four-dash SSH2 headers, PuTTY files, lower-case or hyphenated labels, a key cut inside its header, callers that redact line by line, and two key blocks used as dictionary keys in `factory-cli` collapsing into one entry, and the start of a URL password that holds a block with a foreign END line before its own (`origin/main` leaves it too).

## Done when

| Outcome | Proven by | When |
|---|---|---|
| O1 a private-key label of the D1 form is detected and removed whole | step 2 label and cut-key tests, red before | pre-merge |
| O2 a block is closed only by its own END marker | step 2 crossed and foreign END tests, red before | pre-merge |
| O3 every span any rule finds is removed, and nothing removed today survives | step 1 exact-output, URL-password and seeded tests; step 2 foreign-footer URL cases | pre-merge |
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

`P` below is `secrets.PLACEHOLDER`; `L` is `_KEY_LINE`; `FOREIGN` is the RSA BEGIN line, `L` and the EC END line joined by newlines. `KEY_AT` is `_KEY_BEGIN`, `"example@inside"` and `_KEY_END` joined by newlines; `FOREIGN_AT` is the same with the EC END line.

1. **`redact()` reads the original text (D2).** `shared/factory-common/factory_common/secrets.py`, `redact()` (lines 151-161) and `shared/factory-common/tests/test_secrets.py`.

   Tests first:
   - `test_a_key_straight_after_a_token_is_removed`, parametrized over `"xoxb-" + "1" * 12`, `"sk-ant-" + "a" * 12`, `"glpat-" + "x" * 20`: `redact(token + _KEY + "\nafter\n") == P + "\nafter\n"`.
   - `test_no_rule_consumes_what_another_needs`, parametrized (input, expected):
     - `"xoxb-" + "1" * 12 + "-https://u:fakepw@h"` gives `P + "://u:" + P + "@h"`;
     - `"sk-ant-" + "a" * 12 + "Authorization: Bearer faketokenvalue"` gives `P + ": Bearer " + P`;
     - `"Authorization: Bearer ghp_" + "a" * 36 + ".tail"` gives `"Authorization: Bearer " + P`;
     - `"Authorization: Bearer ghp_" + "a" * 36 + ".https://u:pw" + _KEY + "@h"` gives `"Authorization: Bearer " + P + "://u:" + P + "@h"`.
   - `test_a_url_credential_around_a_key_is_still_removed`, parametrized (input, expected):
     - `"https://u:pw" + _KEY + "@h"` gives `"https://u:" + P + "@h"`;
     - `"https://u:pw" + KEY_AT + "tail@h"` gives `"https://u:" + P + "@h"`;
     - `"https://u" + KEY_AT + ":password@h"` gives `"https://u" + P + ":" + P + "@h"`.
   - `test_touching_keys_stay_two_placeholders`: `redact(_KEY + _KEY) == P + P`.
   - `test_nothing_removed_before_4039_survives`: the test writes out the private-key regex of `3b8aa364` as `_KEY_RULE_BEFORE_4039`. A helper applies the rules one after another with `PLACEHOLDER`, as `redact()` did then (every table entry's `redacted`, with that regex in place of the `private-key-block` one), keeping for every character of the working string its offset in the input (`None` for placeholder characters), and returns the set of input offsets removed. Over 20,000 strings from `random.Random(4039)`, each 1 to 10 pieces joined, the set is a subset of the offsets covered by `secrets._spans(text)`, and so is the span of every current rule's match on the original text; at least 1,000 strings must remove something. Pieces: the RSA and EC BEGIN and END lines and the PGP BEGIN line (built with `_line`), `"Authorization: Bearer "`, `"authorization=Basic "`, `"PRIVATE-TOKEN: "`, `"https://"`, `"https://u"`, `"https://u:pw"`, `":password@h"`, `"example@inside"`, `"://"`, `"u:"`, `"pw"`, `"@h"`, `"@"`, `"."`, `"-"`, `" "`, `"\n"`, `":"`, `"/"`, `"="`, `"a"`, `"faketoken"`, and the fake slack, anthropic, GitHub (`ghp_` and 36 characters), GitLab and AWS (`AKIA` and 16 characters) tokens, each built by concatenation.
   - New `_LONG_INPUTS` entries: `"many-tokens"` (`("xoxb-" + "1" * 12 + " ") * 900`), `"many-overlaps"` (`("Authorization: Bearer ghp_" + "a" * 36 + "\n") * 250`).

   Red run: `pytest -q -p no:cacheprovider $TESTS`. Expected red: the token-then-key, rule-order and seeded cases (the last one because `_spans` does not exist). Green before and after: URL credential, touching keys, long inputs.

   Then replace `redact()` with:

   ```python
   def _spans(text: str) -> list[tuple[int, int]]:
       """Sorted, non-overlapping spans of *text* that ``redact`` removes."""
       spans: list[tuple[int, int]] = []

       def span(match: re.Match[str]) -> tuple[int, int]:
           return match.span("secret") if match.groupdict().get("secret") is not None else match.span()

       def mask(match: re.Match[str]) -> str:
           start, end = span(match)
           spans.append((start, end))
           whole, at = match.group(0), match.start()
           return whole[: start - at] + "*" * (end - start) + whole[end - at :]

       masked = text  # the rules applied one after another, with offsets unchanged
       for pattern in SECRET_PATTERNS:
           spans.extend(map(span, pattern.regex.finditer(text)))
           masked = pattern.regex.sub(mask, masked)
       merged: list[tuple[int, int]] = []
       for start, end in sorted(spans):
           if merged and start < merged[-1][1]:  # overlap; touching spans stay two
               merged[-1] = (merged[-1][0], max(merged[-1][1], end))
           else:
               merged.append((start, end))
       return merged


   def redact(text: str) -> str:
       parts, done = [], 0
       for start, end in _spans(text):
           parts += [text[done:start], PLACEHOLDER]
           done = end
       return "".join([*parts, text[done:]])
   ```

   Keep `redact()`'s docstring and add to it: every rule reads the original text, and overlapping matches become one placeholder. Replace the first sentence of the table comment ("Ordering matters only for reporting; redaction applies every pattern.") with: "Every pattern reads the original text. The order also matters: `redact()` still applies them one after another for its second view (#4039)." Then `cp $CANON $COPY`.

   Mutant runs, in the working tree only, each restored afterwards: (a) drop the `masked` view (original-text spans only): `test_a_url_credential_around_a_key_is_still_removed` fails; (b) remove the `spans.extend` line (masked view only): the token-then-key cases fail.
   -> verify by: `pytest -q -p no:cacheprovider shared/factory-common/tests` passes; `cmp $CANON $COPY` prints nothing.
   Deps: none
   Traps: never edit the vendored copy by hand; overlap is `start < previous end`, not `<=`; keep `SecretPattern.redacted` (the url-userinfo tests use it).
   Skills: none

2. **The pattern (D1).** The same two files; the `private-key-block` entry is at lines 98-107.

   Tests first:
   - `test_labels_the_list_missed_are_detected_and_redacted`, parametrized over `"ENCRYPTED "`, `"SSH2 ENCRYPTED "`, `"ANY "`: with `block = BEGIN + "\n" + L + "\n" + END`, `contains_secret(block)`, `scan(block) == [("private-key-block", block)]`, `redact("a\n" + block + "\nafter\n") == "a\n" + P + "\nafter\n"`.
   - `test_a_cut_encrypted_key_is_removed_to_the_end`: `redact("x\n" + BEGIN + "\n" + (L + "\n") * 3) == "x\n" + P`.
   - `test_a_crossed_end_line_does_not_close_a_key`: `redact("a\n" + FOREIGN + "\ntail\n" + _KEY_END + "\nafter\n") == "a\n" + P + "\nafter\n"`.
   - `test_a_key_with_only_a_foreign_end_line_is_removed_to_the_end`, parametrized over `FOREIGN` and (PGP BEGIN with ` BLOCK`, `L`, PGP END without it): `redact("a\n" + block + "\nmore\n") == "a\n" + P`.
   - `test_a_url_credential_before_a_crossed_block_is_still_removed`: `redact("https://u:pw" + FOREIGN + "@h") == "https://u:" + P` and `redact("https://u" + FOREIGN_AT + ":password@h") == "https://u" + P`.
   - `test_an_encrypted_and_a_plain_key_keep_the_text_between`: two complete blocks with those labels give `"a\n" + P + "\nbetween\n" + P + "\nz\n"`.
   - `test_ordinary_text_survives`, parametrized: blocks (BEGIN, `L`, END) labelled `PUBLIC KEY`, `RSA PUBLIC KEY`, `CERTIFICATE`, `CERTIFICATE REQUEST`, `PGP PUBLIC KEY BLOCK`, `PGP MESSAGE`, and the prose `"An ENCRYPTED " + _PRIVATE + " block needs a passphrase; BEGIN " + _PRIVATE + " opens a plain one.\n"`. For each: `redact(text) == text`, `scan(text) == []`, `not contains_secret(text)`.
   - New `_LONG_INPUTS` entries, under the existing 20-times budget, with `W = _PRIVATE + " "`:
     - `"encrypted-headers-no-end"`: `(_line("BEGIN", "ENCRYPTED " + _PRIVATE) + "\n") * 600`
     - `"crossed-end-lines"`: `(_KEY_BEGIN + "\n" + _line("END", "EC " + _PRIVATE) + "\n") * 300`
     - `"long-label-no-dashes"`: `"-----BEGIN " + W * 1500`
     - `"long-label-then-end-lines"`: `"-----BEGIN " + W * 700 + "X" + _PRIVATE + "-----\n" + ("-----END " + W * 5 + "\n") * 200`

   Red run: expected red: the label, cut-encrypted, crossed, foreign-END, URL-before-crossed-block and encrypted-and-plain cases. Green before and after: the ordinary-text and long-input cases.

   Then add, above `SECRET_PATTERNS`, the current regex unchanged as `_FIRST_END_KEY = _p("private-key-block", ..., "The private-key rule before #4039.")`; below the table, `_IN_TURN = tuple(_FIRST_END_KEY if p.name == "private-key-block" else p for p in SECRET_PATTERNS)`; and in `_spans` make the second view iterate `_IN_TURN`:

   ```python
       for pattern in SECRET_PATTERNS:
           spans.extend(map(span, pattern.regex.finditer(text)))
       masked = text  # what was removed before #4039, with offsets unchanged
       for pattern in _IN_TURN:
           masked = pattern.regex.sub(mask, masked)
   ```

   A comment on `_FIRST_END_KEY` says why it stays: `redact()` still removes what that rule removed. Then set the table entry's regex to D1. Extend the comment above the entry with one line: the END marker must carry the BEGIN line's label (#4039). Description: `PEM/OpenSSH private key, header through the footer with the same label (or to the end of the text when there is none).` Then `cp $CANON $COPY`.

   Mutant runs, in the working tree only, each restored afterwards: (a) remove `|[\s\S]*` and make the remaining group optional (`(?:...)?`), then run `pytest -q -p no:cacheprovider $TESTS -k doubles`: it fails (the whole file takes about five minutes under this mutant); (b) iterate `SECRET_PATTERNS` instead of `_IN_TURN` in the second view: `test_a_url_credential_before_a_crossed_block_is_still_removed` fails.
   After the diff review (Codex): the second view iterates `_IN_TURN + SECRET_PATTERNS`, with `test_a_key_of_any_label_does_not_hide_a_url_password` (`RSA ` and `ENCRYPTED `), red before. Mutant (b) is then iterating `SECRET_PATTERNS` alone; mutant (c), `_IN_TURN` alone, fails the `ENCRYPTED ` case.
   After the second diff review finding (Codex): `_spans` runs `SECRET_PATTERNS` once more, over the original text with every span found so far masked; the same test gains a password with a token straight before the key block, red before. Dropping the third view fails the new cases. It also covers the `ENCRYPTED ` URL case, so mutant (c) no longer fails any test; view 2 keeps its second pass because it can only add spans, although a 200,000-string seeded comparison found no string where it changes the result. Mutant (b) still fails the crossed-block and seeded tests.
   -> verify by: the commands under Tests.
   Deps: 1
   Traps: the END search stays lazy (`*?`), a greedy one joins two keys; the existing `test_private_key_header_detected` and `test_other_end_labels_close_a_private_key` pass unchanged.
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

Fourth diff review round (Codex). Recorded here, evidence and triage included, without re-approving the plan or the spec.

- D2 and step 2: view 2 no longer runs the current rules after the pre-change ones; it is `_IN_TURN` alone, as step 2 first had it. This replaces "followed on the same copy by the current rules" (spec D2, "Decisions carried from the spec", and step 2's "view 2 keeps its second pass"). The second pass could add spans that removed ordinary text: a token glued to a key's END line hid that line, so the key rule ran to the end of the text. The third view already applies the current rules in turn.
- `_spans` returns before building the masked copy when nothing matched.
- Fifth round: D2 gains a fourth view, the current rules in turn over the original text with only the private-key-block matches starred. A Bearer value can run into a URL's scheme, so the third view (every span starred) hid the URL rule and left the start of a password that e88a199a removed. The third view stays: it alone sees a password in front of a block that only the pre-change key rule closes (new test case `nested-begin-in-password`). This also replaces step 2's note that dropping the third view fails the token-before-key cases: the fourth view now covers those.
- Fifth round: the starred copies are joined from unchanged slices and starred runs (`_starred`), not built from a list of characters.
- Fifth round, limit: e88a199a, an earlier head of this pull request, still removes the start of a URL password in rare strings that hold a key block with no END line of its own. The head before this round and `origin/main` leave it too; it is the case listed under Not covered.
- Evidence: red `pytest -q -p no:cacheprovider shared/factory-common/tests/test_secrets.py` → 1 failed, 101 passed (the glued END line case); green → 102 passed, three runs in a row; `shared/factory-common/tests` 161 passed. Mutant `SECRET_PATTERNS` in view 2: 3 failed; mutant without the third view: 2 failed. The optional END group mutant was not rerun (the pattern is unchanged).
- Evidence: 400,000 seeded strings with `ENCRYPTED` labels among the pieces: nothing `origin/main` removes is left; in 218 the previous head (e88a199a) removed more. The fourth round said this was only after a complete key block; the fifth round found that wrong (see below). With the repository test's own pieces (200,000 strings): nothing either removes is left.
- Evidence: peak traced memory of `redact()` on 100,000 non-matching CJK characters: 7,002,737 bytes on e88a199a, 2,928 now.
- codex-diff r4: 2 findings
- codex-diff r4 F1 a token glued to a key's END line made `redact()` remove the text after the block => fixed (second pass of view 2 dropped; test added)
- codex-diff r4 F2 the character list was built even when nothing matched => fixed (early return)
- Evidence, fifth round: red `pytest -q -p no:cacheprovider shared/factory-common/tests/test_secrets.py` → 2 failed, 102 passed (`header-url-encrypted-key` and the `_starred` overlap case); green → 105 passed, three runs in a row. Mutants: without the key-only view, 1 failed (`header-url-encrypted-key`); without the all-spans view, 1 failed (`nested-begin-in-password`); `SECRET_PATTERNS` in view 2, 3 failed; no view 2, 2 failed; no original-text spans, 19 failed; no clamp in `_starred`, 4 failed; optional END group, `-k doubles` failed (146 s).
- Evidence, fifth round: 600,000 seeded strings, with complete `RSA ` and `ENCRYPTED ` blocks and a Bearer value running into a URL among the pieces: nothing `origin/main` or the head before this round (58ce657e) removes is left. e88a199a removed more in 312 strings; in 307 only after the first complete key block, and the other 5 each hold a block with no END line of its own.
- Evidence, fifth round: peak traced memory of `redact()` on 100,000 CJK characters and one fake token: 7,202,265 bytes on 58ce657e, 602,679 now, 400,180 on `origin/main`.
- codex-diff r5: 2 findings
- codex-diff r5 F1 a Bearer value running into a URL's scheme left the start of a password in front of an `ENCRYPTED` key block => fixed (fourth view with only the key blocks starred; test added)
- codex-diff r5 F2 the starred copy still allocated per character when anything matched => fixed (joined from slices and runs)
- Sixth diff review round (Codex), the last one: `_spans` gains one more pass, every rule on its own over the original text with only the private-key-block matches starred, when there is a key block. In turn, a plain `Bearer` or `PRIVATE-TOKEN` value took the URL's scheme with it, so the start of a password stayed in front of a key block; `origin/main` and earlier heads of this pull request leave it too. The pass only adds spans. New test case `plain-header-url-encrypted-key`.
- Sixth round, non-blocking follow-up: with the new pass, dropping the key-only view applied in turn (fifth round) fails no test, and 600,000 seeded strings give the same spans without it. It stays, because it can only add spans; removing it is a possible simplification.
- Evidence, sixth round: red `pytest -q -p no:cacheprovider shared/factory-common/tests/test_secrets.py` → 1 failed, 105 passed (`plain-header-url-encrypted-key`); green → 106 passed, three runs in a row; `shared/factory-common/tests` 165 passed; `shared/factory-cli/tests` 198 passed; `tests/ -k "secret or redact or url_safety or harness"` 167 passed. Mutants: without the new pass, 1 failed; without the all-spans view, 1 failed; `SECRET_PATTERNS` in view 2, 4 failed; no view 2, 3 failed; no original-text spans, 18 failed; no clamp in `_starred`, 4 failed; optional END group, `-k doubles` failed (139 s).
- Evidence, sixth round: 600,000 seeded strings, with complete `RSA ` and `ENCRYPTED ` blocks and `Bearer` and `PRIVATE-TOKEN` values running into a URL among the pieces: nothing `origin/main`, the head before this round (b50f01d8) or 58ce657e removes is left. e88a199a removed something left now in 335 strings (not classified again; the fifth round's limit applies).
- codex-diff r6: 1 finding
- codex-diff r6 F1 a plain Bearer value running into a URL's scheme left the start of a password in front of a key block => fixed (extra pass over the key-starred text; test added)

## Evidence

- 1: 7b7b21c3
- 1 red: `pytest -q -p no:cacheprovider shared/factory-common/tests/test_secrets.py` → 8 failed, 71 passed (token-then-key, rule-order and seeded cases)
- 1: `pytest -q -p no:cacheprovider shared/factory-common/tests` → 138 passed; mutant without the masked view: 5 failed (URL-credential cases among them); mutant with the masked view only: 8 failed (token-then-key cases among them)
- 2: c6370b2c
- 2 red: `pytest -q -p no:cacheprovider shared/factory-common/tests/test_secrets.py` → 9 failed, 90 passed (label, cut-encrypted, crossed, foreign-END, URL-before-crossed-block and encrypted-and-plain cases)
- 2: `pytest -q -p no:cacheprovider shared/factory-common/tests/test_secrets.py` → 99 passed, three runs in a row; mutant with an optional END group: `-k doubles` failed (133 s); mutant with the current rules in the second view: 2 failed, the URL-before-crossed-block case among them
- 2 (diff review fix): red `pytest -q -p no:cacheprovider shared/factory-common/tests/test_secrets.py` → 1 failed, 100 passed (the `ENCRYPTED ` URL case); green → 101 passed, three runs in a row; mutant `_IN_TURN` alone: 1 failed; mutant `SECRET_PATTERNS` alone: 2 failed; mutant with an optional END group: `-k doubles` failed (137 s)
- 2 (diff review r3 fix): red `pytest -q -p no:cacheprovider shared/factory-common/tests/test_secrets.py` → 2 failed, 99 passed (both URL cases with a token before the key); green → 101 passed, three runs in a row; mutant without the third view: 2 failed; mutant `SECRET_PATTERNS` alone in view 2: 2 failed; mutant `_IN_TURN` alone: 101 passed; mutant with an optional END group: `-k doubles` failed (147 s)
- O1: `pytest ... shared/factory-common/tests/test_secrets.py` → label and cut-key tests pass, red before
- O2: `pytest ... shared/factory-common/tests/test_secrets.py` → crossed and foreign END tests pass, red before
- O3: `pytest ... shared/factory-common/tests/test_secrets.py` → exact-output, URL-password, seeded and foreign-footer cases pass
- O4: `pytest ... shared/factory-common/tests/test_secrets.py` → `test_ordinary_text_survives` and the between-keys and clean-text tests pass
- O5: `pytest ... shared/factory-common/tests/test_secrets.py` → long-input and doubling cases pass; the mutant fails the doubling test
- O6: `cmp $CANON $COPY` → no output
- Gates: `pytest ... shared/factory-common/tests` → 158 passed; `shared/factory-cli/tests` (a portal backend venv) → 198 passed; `tests/ -k "secret or redact or url_safety or harness"` → 167 passed
- Gates: `ruff check` and `ruff format --check` → clean; ruff and mypy ratchets against `origin/main` → passed (local mypy is newer than CI's pin); security lint, jscpd budget (31 of 31), gitleaks over the branch, pre-commit over the changed range and `check_artifact_approvals.py` → passed

## Review triage

- codex r1: 6 findings
- codex r1 F1 [blocker] original-text spans plus today's loop over the output still leave the start of a URL password => fixed (superseded by r2 F1: view 2 is now today's rules, with exact-output cases, a seeded comparison and mutant runs)
- codex r1 F2 [blocker] an END marker anywhere in a line closes a block => rejected: unchanged from today and not one of the three shapes; a start-of-line rule breaks JSON-escaped, indented and one-line keys and does not stop a quoted marker on its own line; wording changed to "END marker" and the limit listed under Not covered
- codex r1 F3 [blocker] the span-absence assertion passes on partly exposed values => fixed (test dropped; exact outputs and offset-based comparison)
- codex r1 F4 [blocker] the long-label timing fixture had no exact size => fixed (exact expressions in step 2)
- codex r1 F5 the label wording did not state its boundaries => fixed (spec D1 and the D1 decision)
- codex r1 F6 two key blocks as dictionary keys collapse in factory-cli => rejected: true today for any two secrets used as keys and not part of this issue; listed under Not covered
- codex r2: 2 findings
- codex r2 F1 [blocker] keeping `@` in the masked copy leaves a URL password that is removed today => fixed (the second view is today's rules, old key regex included, masked fully with `*`; exact-output cases in step 1 and step 2)
- codex r2 F2 the seeded comparison reads the new key rule after step 2 => fixed (the test writes out the old regex)
- codex r3: 1 finding
- codex r3 F1 the table comment would still say ordering matters only for reporting => fixed (step 1 rewrites that sentence)
- codex-diff r1: 0 findings
- codex-diff r2: 1 finding
- codex-diff r2 F1 a URL password around a block that only the new key rule matches was left in part => fixed (the second view also applies the current rules in turn; `ENCRYPTED` URL cases)
- codex-diff r3: 1 finding
- codex-diff r3 F1 a token straight before a key block inside a URL password hid the key from the second view and left the start of the password => fixed (a third view applies the current rules to the text with every span found so far masked; token-before-key URL cases)
