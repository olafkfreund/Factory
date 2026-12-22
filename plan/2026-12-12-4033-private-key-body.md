---
status: approved
approved_digest: 08688793e1bed9cc
spec_digest: dec8fad144536395
issue: 4033
spec: spec/2026-12-12-4033-private-key-body.md
tiers:
  1: "heavy — changes a secret-redaction pattern used across the fleet; a one-entry diff, but a wrong pattern leaks key material or turns redact() quadratic"
reviewers:
  - claude (plan) # the step is heavy; Claude-only wave by owner direction; review obtained 2026-12-12 (READY, findings folded in below)
  - claude (diff) # every task gets a diff review; one fresh Claude reviewer, Claude-only wave by owner direction
files:
  - intent/2026-12-12-4033-private-key-body.md
  - spec/2026-12-12-4033-private-key-body.md
  - plan/2026-12-12-4033-private-key-body.md
  - shared/factory-common/factory_common/secrets.py
  - shared/factory-cli/factory_cli/_vendor/factory_common/secrets.py # byte copy of the canonical file
  - shared/factory-common/tests/test_secrets.py
  - shared/factory-common/tests/test_org_context.py
dependencies: []
---

# Plan: redact() removes a private key's body, not only its first line

Factory hub, branch `fix/4033-private-key-redaction` off `origin/main` (`c6d40a26`), worktree `/tmp/claude-1000/s/284146946909/scratchpad/teams/fx4033/Factory`. One step, done by the manager session (Claude); no coders. The pull request says `Refs #4033`, not `Closes`: the issue closes when the product repositories hold the fix (Post-merge 1).

## Decisions carried from the spec

- **Problem.** The `private-key-block` pattern matches only the `-----BEGIN ... PRIVATE KEY-----` line, so `redact()` keeps the key body and the END line. With the org context pack on, a key in `CLAUDE.md`, CONTRIBUTING, AGENTS.md, an ADR or a template reaches the agent system prompt whole.
- **D1 The pattern.** In `shared/factory-common/factory_common/secrets.py`, the `private-key-block` entry's regex becomes

  ```
  -----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY(?: BLOCK)?-----(?:[\s\S]*?-----END (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY(?: BLOCK)?-----|[\s\S]*)
  ```

  - First branch: BEGIN to the nearest END line. A whole block is one match; two blocks are two matches and the text between them stays.
  - Second branch: no END line follows, so the match runs to the end of the text (a key cut at the org pack's byte cap).
  - `(?: BLOCK)?` on both lines covers PGP armor (`BEGIN PGP PRIVATE KEY BLOCK`), which the old `PGP ` label never matched: a PGP private key passed `redact()`, `scan()` and `contains_secret()` whole. This is the first thing to get right and to test (plan review F7).
  - `[\s\S]`, no flags. The END label is not tied to the BEGIN label. No named `secret` group: one placeholder replaces the whole match.
  - The name stays `private-key-block`. The description becomes `PEM/OpenSSH private key, header through footer (or to the end of the text when the footer is missing).`
  - A comment above the entry: the second branch redacts a cut key, and without it many BEGIN lines with no END take quadratic time (Factory#4033).
- **D2 `scan()` and `contains_secret()`.** No code change. Every text that matched still matches; PGP armor is detected in addition, so the leak gates fire on it. `scan()` returns the whole block as the span for this pattern; no caller in the hub or the product repositories prints it.
- **D3 Linear time.** The first BEGIN without an END takes the rest of the text, so the text is read once. Measured with the full `redact()` on about 17 KB: 0.3 to 0.6 times the short-lines baseline; doubling the input doubles the time.
- **D4 The vendored copy.** `shared/factory-cli/factory_cli/_vendor/factory_common/secrets.py` is made with `cp` from the canonical file, never edited.
- **D5 The product repositories.** AIFactory (two copies), CFactory, PFactory and TFactory vendor `factory_common` behind a pin file and a drift gate. There is no sync script; each is a byte copy plus a pin bump in that repository's own pull request, after this merges.
- **Accepted trade-off.** A BEGIN line with no END line redacts the rest of that text.
- **Not in this change.** The `ENCRYPTED PRIVATE KEY` header (follow-up, Post-merge 2); AIFactory's own `apps/backend/task_logger/transcript.py` `_PRIVATE_KEY` pattern (separate code, filed as olafkfreund/AIFactory#2351); callers that redact a key one line at a time; a key cut at its start.

## Done when

| Outcome | Proven by | When |
|---|---|---|
| O1 redact replaces a whole key, BEGIN through END, with one placeholder and keeps the text around it | `test_redact_removes_a_whole_private_key`, `test_pgp_armor_is_detected_and_redacted`; red before the change | pre-merge |
| O2 Two keys are each replaced and the text between them is kept | `test_redact_keeps_the_text_between_two_private_keys`; red before the change | pre-merge |
| O3 A key without its END line is replaced from BEGIN to the end of the text | `test_redact_removes_a_cut_private_key`, `test_private_key_body_is_not_in_the_pack` and `test_private_key_cut_by_the_file_cap_is_not_in_the_pack`; red before the change | pre-merge |
| O4 scan and contains_secret report what they reported; redaction stays linear | existing detection tests; four new `_LONG_INPUTS` cases; `test_redact_time_doubles_with_many_unclosed_key_headers` | pre-merge |
| O5 The copy vendored into factory-cli is byte-identical | `cmp` and `test_vendored_factory_common_matches_canonical` | pre-merge |

## Steps

1. Tests first, then D1 and D4.
   - **(a) Key cases** in `shared/factory-common/tests/test_secrets.py`, after `test_private_key_header_detected`. Module constants, built by concatenation so the test file itself holds no key-shaped line: `_KEY_BEGIN = "-----BEGIN RSA PRIVATE" + " KEY-----"`, `_KEY_END = "-----END RSA PRIVATE" + " KEY-----"`, `_KEY_LINE = "MIIEpAIBAAKCAQEA7" + "b" * 47`, `_KEY = _KEY_BEGIN + "\n" + (_KEY_LINE + "\n") * 25 + _KEY_END`.
     - `test_redact_removes_a_whole_private_key`: `secrets.redact("deploy key:\n" + _KEY + "\nafter\n") == "deploy key:\n" + secrets.PLACEHOLDER + "\nafter\n"`.
     - `test_redact_keeps_the_text_between_two_private_keys`: `secrets.redact("a\n" + _KEY + "\nbetween\n" + _KEY + "\nz\n") == "a\n" + P + "\nbetween\n" + P + "\nz\n"` with `P = secrets.PLACEHOLDER`.
     - `test_redact_removes_a_cut_private_key`: for `cut = "x\n" + _KEY_BEGIN + "\n" + (_KEY_LINE + "\n") * 25`, `secrets.redact(cut) == "x\n" + secrets.PLACEHOLDER`.
     - `test_redact_removes_a_private_key_inside_a_json_string`: for `text = json.dumps({"key": _KEY, "after": "kept"})`, the result has no `_KEY_LINE`, no `"END RSA"`, and still contains `"kept"`. (`import json` is new in this file.)
     - `test_a_private_key_is_one_scan_finding`: `secrets.scan(_KEY) == [("private-key-block", _KEY)]` and `secrets.contains_secret(_KEY)`.
     - `test_pgp_armor_is_detected_and_redacted` (write and run this one first): with `begin = "-----BEGIN PGP PRIVATE" + " KEY BLOCK-----"`, `end = "-----END PGP PRIVATE" + " KEY BLOCK-----"` and `armor = begin + "\n\n" + (_KEY_LINE + "\n") * 25 + "=AbCd\n" + end`: `secrets.contains_secret(armor)`, `secrets.scan(armor) == [("private-key-block", armor)]`, and `secrets.redact("a\n" + armor + "\nafter\n") == "a\n" + secrets.PLACEHOLDER + "\nafter\n"`. All three are red on `main`.
     - `test_other_end_labels_close_a_private_key`: parametrized over `(label, suffix)` in `("", "")`, `("EC ", "")`, `("OPENSSH ", "")`, `("DSA ", "")`, `("PGP ", "")`, `("PGP ", " BLOCK")`: a block with `"-----BEGIN " + label + "PRIVATE" + " KEY" + suffix + "-----"` and the matching END line, followed by `"\nafter"`, redacts to `secrets.PLACEHOLDER + "\nafter"`.
   - **(b) Timing** in the #4023 block of the same file. Add to `_LONG_INPUTS` (they run under the existing 20-times budget):
     - `"key-headers-no-end": (_KEY_BEGIN + "\n") * 600`
     - `"key-header-long-body": _KEY_BEGIN + "\n" + "A" * 17000`
     - `"key-pairs": (_KEY_BEGIN + "\nx\n" + _KEY_END + "\n") * 280`
     - `"key-near-miss-end": (_KEY_BEGIN + "\n-----END RSA PRIVATE KEY----\n") * 300` (the END lacks one dash; written with the same split as `_KEY_END`)

     Add `test_redact_time_doubles_with_many_unclosed_key_headers`: `_best((_KEY_BEGIN + "\n") * 4000) <= 3 * _best((_KEY_BEGIN + "\n") * 2000)`. A linear pattern gives about 2 and a quadratic one about 4, so the bound is 3: a bound of 4 would let the quadratic mutant pass. If the mutant run below does not measure a ratio safely above 3, raise the sizes until it does, and record the numbers.
   - **(c) Org pack** in `shared/factory-common/tests/test_org_context.py`: `test_private_key_body_is_not_in_the_pack`: `_write(repo, "CLAUDE.md", "Deploy key:\n" + key + "\nrules after\n")`, then `text = _build(repo).text`; assert the body line is not in `text`, `"END RSA"` is not in `text`, and `"rules after"` is. A second case in the same test file, `test_private_key_cut_by_the_file_cap_is_not_in_the_pack`. The pack reads `limit = org_context.MAX_FILE_BYTES + org_context.REDACT_OVERLAP + org_context._PATTERN_CONTEXT` bytes of a file (16,576), so the END line must start at or past `limit`, or the first branch matches and the test does not exercise the cut. Build `body = "Deploy key:\n" + "." * (org_context.MAX_FILE_BYTES - 300) + "\n" + begin + "\n" + (key_line + "\n") * 25` and write `body + end + "\n"` to `CLAUDE.md`: BEGIN and the first body lines lie before the 16,000-byte cap (so the test is red on `main`), and END starts about 1,400 bytes past the cap. Check the layout in the test itself, before the build: `len(body.encode()) >= limit` and `body.index(begin) < org_context.MAX_FILE_BYTES - 100`. Then assert `key_line not in text`. The key constants are built the same way as in (a).
   - **Red run.** Run the two test files and record the result under `## Evidence` as `- 1 red:`. Expected red: the PGP armor, whole, two-keys, cut, JSON, one-finding and END-label cases and both org-pack cases. Expected green before and after: the four `_LONG_INPUTS` cases and the doubling test (today's pattern is a plain header match). So the timing tests are not red-first by nature; prove they can fail with a **mutant run**: in the working tree only, set the entry's regex to exactly

     ```
     -----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY(?: BLOCK)?-----(?:[\s\S]*?-----END (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY(?: BLOCK)?-----)?
     ```

     (D1 with `|[\s\S]*` removed and the group made optional, so a BEGIN with no END matches its header only), run the timing tests, record under Evidence that `key-headers-no-end` and the doubling test fail (or, if one does not, fix that test until it does), then restore.
   - **Apply D1** with its comment and description. **Apply D4**: `cp shared/factory-common/factory_common/secrets.py shared/factory-cli/factory_cli/_vendor/factory_common/secrets.py`.

   → verify by:
   ```bash
   cd /tmp/claude-1000/s/284146946909/scratchpad/teams/fx4033/Factory || exit 1
   export HOME=/tmp/claude-1000/s/284146946909/scratchpad/teams/fx4033/home
   pytest -q -p no:cacheprovider shared/factory-common/tests/test_secrets.py shared/factory-common/tests/test_org_context.py
   cmp shared/factory-common/factory_common/secrets.py shared/factory-cli/factory_cli/_vendor/factory_common/secrets.py
   /mnt/code/Source-home/GitHub/PFactory/apps/backend/.venv/bin/python -m pytest -q -p no:cacheprovider shared/factory-cli/tests/test_factory_cli.py
   pytest -q -p no:cacheprovider tests/ -k "secret or redact or url_safety or harness"
   pytest -q -p no:cacheprovider shared/factory-common/tests
   ruff check shared/factory-common/factory_common/secrets.py shared/factory-common/tests/test_secrets.py shared/factory-common/tests/test_org_context.py
   ruff format --check shared/factory-common/factory_common/secrets.py shared/factory-common/tests/test_secrets.py shared/factory-common/tests/test_org_context.py
   ```
   Expected: all tests pass; `cmp` prints nothing; ruff is clean. Run the first command three times in a row; the timing tests must pass each time.
   Deps: none
   Traps:
   - Never edit the vendored copy by hand: copy the canonical file.
   - No test or source file may contain a complete key header on one line as a literal: the repository's own secret scanners would flag it. Build the lines by concatenation, as the existing scratch repro does.
   - `[\s\S]*?` then END must stay lazy: a greedy form would join two keys and redact the text between them (O2 catches it).
   - The system `pytest` has no `yaml`, so `test_factory_cli.py` runs with a portal venv's Python.
   - The hub's lint ratchet gates `scripts` and `tests` only; run ruff on the changed files by hand.
   - Run tests with `HOME` set to a scratch directory.
   - Do not commit `graphify-out/`; the scope gate blocks it.
   - Approvals use `python3 -I scripts/check_artifact_approvals.py --approve <file>`; a revised approved file goes back to `status: draft` first. After approval only `## Deviations`, `## Evidence` and `## Review triage` may change.
   - `git commit --no-verify`.

## Post-merge

1. Re-vendor `factory_common` through the normal pin bump into every copy, one pull request per repository, each with `Refs olafkfreund/Factory#4033`:
   - AIFactory `apps/backend/factory_common` and `apps/web-server/factory_common`;
   - CFactory `apps/backend/factory_common`;
   - PFactory `apps/web-server/factory_common`;
   - TFactory `apps/web-server/factory_common`.
   Close #4033 when all five copies hold the merged commit.
2. File a follow-up issue: the `ENCRYPTED PRIVATE KEY` header is not in the pattern's list. (AIFactory's `transcript.py` `_PRIVATE_KEY` is already filed: olafkfreund/AIFactory#2351.)
3. No deploy from the hub.

## Tests

The step 1 commands: all pass, `cmp` silent, ruff clean. Red run before the change: the key cases and the org-pack cases fail. Mutant run: the timing tests fail without the pattern's second branch.

## Rollback

Revert the merge commit. Both copies of the file go back together. The product repositories keep whatever pin they hold; a pin already bumped is reverted in its own repository.

## Deviations

- Step 1(b): the doubling test uses 4000 vs 8000 unclosed headers (plan review nit: 2000 vs 4000 ran under 1 ms and was noise-prone). Larger sizes keep the mutant run bounded.
- Step 1 (D1): the regex literal is split across three adjacent raw strings so the line fits ruff E501 (100); the pattern is unchanged.
- PR body says `Closes #4033` at the owner-wave instruction; the plan said `Refs` because the product repositories still need the pin bump (Post-merge 1).

## Evidence

- 1 red: before D1, 14 failed / 82 passed in test_secrets.py and test_org_context.py (PGP armor, whole, two keys, cut, JSON, one finding, six END labels, both org-pack cases).
- 1 mutant: with the second branch removed, the timing tests did not finish within 100 s (quadratic), so they fail; with D1 they pass in under 1 s.
- 1 green: three runs of the two files, 96 passed each; shared/factory-common/tests 124 passed; test_factory_cli.py 104 passed; hub tests -k "secret or redact or url_safety or harness" 167 passed; ruff check and format clean; cmp of the vendored copy silent.

## Review triage

None yet.
