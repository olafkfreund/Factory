---
status: approved
approved_digest: 5ca3e971e198cce7
spec_digest: 8cf2235a351dc0d4
issue: 4024
spec: spec/2026-12-12-4024-uppercase-scheme.md
tiers:
  1: "heavy — widens a secret-redaction pattern used across the fleet; a one-class diff, but a wrong pattern leaks credentials"
reviewers:
  - claude (plan) # batch 2026-12-12d: the manager session reviews the plan; the step is heavy
  - claude (diff) # batch 2026-12-12d: the manager session reviews the diff
files:
  - intent/2026-12-12-4024-uppercase-scheme.md
  - spec/2026-12-12-4024-uppercase-scheme.md
  - plan/2026-12-12-4024-uppercase-scheme.md
  - shared/factory-common/factory_common/secrets.py
  - shared/factory-cli/factory_cli/_vendor/factory_common/secrets.py # byte copy of the canonical file
  - shared/factory-common/tests/test_secrets.py
dependencies: []
---

# Plan: a URL credential is redacted whatever the case of its scheme

Factory hub, branch `fix/4024-uppercase-scheme`, stacked on `fix/4023-redact-linear` (PR #4026). Nothing is pushed until #4026 is squash-merged; then the branch is rebased onto `main`, pushed once, and the PR is opened against `main`. The team lead implements the step itself, so there is no `coders:` entry. The PR says `Refs #4024`: the re-vendor into the portals is post-merge.

## Decisions carried from the spec

- **Problem.** `secrets.redact("HTTPS://user:s3cretpw@gitlab.com")` returns its input. The `url-userinfo` scheme part accepts only a lowercase letter and, since #4023, starts at the last letter before `://`. So a scheme whose last letter is uppercase leaks (`HTTPS://`, `httpS://`, `GIT+SSH://`); `Https://` is already redacted. The table compiles without flags. Schemes are case-insensitive (RFC 3986 §3.1).
- **D1 The pattern.** `shared/factory-common/factory_common/secrets.py`, the `url-userinfo` entry (about line 123 after #4023): the first class changes from `[a-z]` to `[A-Za-z]`, giving

  `r"(?P<scheme>[A-Za-z][0-9+.-]*://)(?P<user>[^:@/\s]+):(?P<secret>[^@/\s]+)@"`

  Update the #4023 comment above it: the class not to widen back to is `[A-Za-z0-9+.-]`, and add that the letter is either case because schemes are case-insensitive (#4024).
- **D2 What it matches.** Exactly what the plain form `[A-Za-z][A-Za-z0-9+.-]*://…` matches: a `://` preceded by a run of scheme characters holding a letter of either case. Every URL the lowercase pattern matched still matches with the same `secret`; a new match cannot swallow an old one, because `user` and `secret` cannot hold `/`.
- **D3 Still linear.** An attempt starts at a letter and reads only the digits and `+ . -` after it.
- **D4 Vendored copy.** `cp` the canonical file to `shared/factory-cli/factory_cli/_vendor/factory_common/secrets.py`. `shared/factory-cli/factory_cli/transport.py` is not changed: `_URL_USERINFO_RE` already uses `[a-zA-Z]`.
- **Not done:** `re.IGNORECASE` on the pattern or the table, an inline `(?i:...)`, lowercasing the text, any other pattern, the portal re-vendor.

## Done when

| Outcome | Proven by | When |
|---|---|---|
| O1 redact replaces the password in HTTPS://, httpS:// and GIT+SSH:// URLs and keeps the context; scan and contains_secret report them | three new parametrized cases in shared/factory-common/tests/test_secrets.py; they fail before the change | pre-merge |
| O2 Lowercase schemes behave exactly as before and redaction stays linear on long input | lowercase-unchanged test, equivalence tests against the plain form, timing tests including "X" * 17000 and "aB" * 8500, and the existing test_secrets.py, test_org_context.py and test_factory_cli.py tests | pre-merge |
| O3 The copy vendored into factory-cli is byte-identical to the canonical file | cmp of the two files and test_vendored_factory_common_matches_canonical | pre-merge |

## Steps

1. Tests first, then D1 and D4. All test edits are in `shared/factory-common/tests/test_secrets.py`, in the #4023 block at the end of the file.
   - **(a) New cases.** Parametrized over `("HTTPS://", "httpS://", "GIT+SSH://")` (each ends in an uppercase letter): for `url = scheme + "user:s3cretpw@gitlab.com/api"`, `secrets.redact(url) == scheme + "user:" + secrets.PLACEHOLDER + "@gitlab.com/api"`, `("url-userinfo", "s3cretpw") in secrets.scan(url)`, and `secrets.contains_secret(url)`.
   - **(b) Reference pattern.** Rename the #4023 constant `_OLD_URL_USERINFO` to `_LOWERCASE_URL_USERINFO` (the pattern before #4023 and #4024, unchanged text). Add `_PLAIN_URL_USERINFO = re.compile(r"(?P<scheme>[A-Za-z][A-Za-z0-9+.-]*://)(?P<user>[^:@/\s]+):(?P<secret>[^@/\s]+)@")`, commented as the plain, quadratic form of today's rule. `_same_result`, the hand-written equivalence cases and the seeded equivalence test (with its two count assertions) now compare against `_PLAIN_URL_USERINFO`. Add `"HTTP"` and `"S"` to `_PIECES`. In the hand-written list, `HTTP://u:p@h` loses its "not matched, see #4024" comment, and `Http://u:p@h`, `httpS://u:p@h` and `GIT+SSH://u:p@h` are added.
   - **(c) Lowercase unchanged.** A new seeded test (`random.Random(4024)`, 20,000 strings from `_PIECES`): for each string, every `(match.start("secret"), secret)` pair that `_LOWERCASE_URL_USERINFO` finds is also found by the current pattern; and for strings without an uppercase letter the two lists are equal. Assert at least 1,000 strings match the lowercase reference.
   - **(d) Timing.** Add `"uppercase-token": "X" * 17000` and `"mixed-case": "aB" * 8500` to `_LONG_INPUTS`.
   - Run the tests and record the red result: (a) fails for all three schemes; the equivalence tests of (b) fail for `HTTP://u:p@h`, `httpS://u:p@h`, `GIT+SSH://u:p@h` and the seeded test; `Http://u:p@h` is green before and after (its last letter is lowercase); (c) and (d) pass before and after.
   - Apply D1 with its comment, then D4.

   → verify by:
   ```bash
   cd /tmp/claude-1000/s/923992629301/scratchpad/wt/fx4024 || exit 1
   pytest -q -p no:cacheprovider shared/factory-common/tests/test_secrets.py shared/factory-common/tests/test_org_context.py
   cmp shared/factory-common/factory_common/secrets.py shared/factory-cli/factory_cli/_vendor/factory_common/secrets.py
   /mnt/code/Source-home/GitHub/PFactory/apps/backend/.venv/bin/python -m pytest -q -p no:cacheprovider shared/factory-cli/tests/test_factory_cli.py
   pytest -q -p no:cacheprovider tests/ -k "secret or redact or url_safety or harness"
   ruff check shared/factory-common/factory_common/secrets.py shared/factory-common/tests/test_secrets.py
   ruff format --check shared/factory-common/factory_common/secrets.py shared/factory-common/tests/test_secrets.py
   ```
   Expected: all tests pass (68 and 104 on the #4023 branch, plus the new cases); `cmp` prints nothing; ruff is clean. Run the timing tests three times in a row; they must pass each time.
   Deps: none
   Traps:
   - This branch is stacked on `fix/4023-redact-linear` and is not pushed until #4026 is squash-merged. Then `git rebase --onto origin/main fix/4023-redact-linear` (a plain rebase would replay the #4023 commits), re-run the checks, push once, and open the PR against `main`. No force push.
   - The system `pytest` has no `yaml`, so `test_factory_cli.py` runs with a portal venv's Python.
   - The hub's lint ratchet gates `scripts` and `tests` only; run ruff on the changed files by hand.
   - Never edit the vendored copy by hand: copy the canonical file.
   - Do not commit `graphify-out/`; the scope gate blocks it.
   - Approvals use `python3 -I scripts/check_artifact_approvals.py --approve <file>`; a revised approved file goes back to `status: draft` first. After approval only `## Deviations` (with `### Evidence` and `### Review triage`) may change.
   - `git commit --no-verify`.

## Post-merge

1. Re-vendor `factory_common` through the normal pin bump into every copy. One bump covers #4023 and #4024:
   - AIFactory `apps/backend/factory_common` and `apps/web-server/factory_common`;
   - CFactory `apps/backend/factory_common`;
   - PFactory `apps/web-server/factory_common`;
   - TFactory `apps/web-server/factory_common`.
   Tick #4024 when all five pins hold this commit.
2. No deploy from the hub.

## Tests

The step 1 commands: all pass, `cmp` silent, ruff clean. Red run before the change: the three new cases and the equivalence cases whose scheme ends in an uppercase letter fail.

## Rollback

Revert the merge commit. Both copies of the file go back together; #4023 stays.

## Deviations

- The two #4023 equivalence tests were renamed from "old pattern" to "plain form" (`test_url_userinfo_matches_what_the_plain_form_matches`, `test_url_userinfo_matches_the_plain_form_on_seeded_strings`), because they no longer compare against the old pattern.
- The extra check over `tests/` was run with the portal venv's Python, like the `factory-cli` test: the system `pytest` has no `yaml`.
- The first set of checks below was run on the stacked branch, before the rebase. After #4026 was squash-merged (85d91be0) the branch was rebased with `git rebase --onto origin/main 0404a6a`, and the checks were run again (the "after rebase" lines).

### Evidence

- 1 red: `pytest -q -p no:cacheprovider shared/factory-common/tests/test_secrets.py shared/factory-common/tests/test_org_context.py` → 7 failed, 70 passed in 0.77s (tests only, before the change: the three new cases HTTPS://, httpS://, GIT+SSH://; the equivalence cases HTTP://u:p@h, httpS://u:p@h, GIT+SSH://u:p@h; the seeded equivalence test)
- 1: `pytest -q -p no:cacheprovider shared/factory-common/tests/test_secrets.py shared/factory-common/tests/test_org_context.py` → 77 passed, three runs in a row
- 1: `/mnt/code/Source-home/GitHub/PFactory/apps/backend/.venv/bin/python -m pytest -q -p no:cacheprovider shared/factory-cli/tests/test_factory_cli.py` → 104 passed in 38.45s
- 1: `/mnt/code/Source-home/GitHub/PFactory/apps/backend/.venv/bin/python -m pytest -q -p no:cacheprovider tests/ -k "secret or redact or url_safety or harness"` → 166 passed, 1546 deselected
- 1: `cmp shared/factory-common/factory_common/secrets.py shared/factory-cli/factory_cli/_vendor/factory_common/secrets.py` → exit 0, no output
- 1: `ruff check` and `ruff format --check` on the two changed Python files → All checks passed; 2 files already formatted
- 1: after rebase, `pytest -q -p no:cacheprovider shared/factory-common/tests/test_secrets.py shared/factory-common/tests/test_org_context.py` → 77 passed, three runs in a row
- 1: after rebase, `test_factory_cli.py` with the portal venv's Python → 104 passed in 32.78s
- 1: after rebase, `tests/ -k "secret or redact or url_safety or harness"` → 167 passed, 1583 deselected
- 1: after rebase, `cmp` of the two `secrets.py` files → exit 0; `ruff check` and `ruff format --check` → clean
- O1: shared/factory-common/tests/test_secrets.py
- O2: shared/factory-common/tests/test_secrets.py
- O3: shared/factory-cli/factory_cli/_vendor/factory_common/secrets.py

### Review triage

- claude-plan r1: 4 findings
- claude-plan r1 F1 Https:// is already redacted today (its last letter is lowercase), so it is not a red case; only schemes ending in an uppercase letter leak => fixed (httpS:// replaces it in O1, the intent, the spec and test (a))
- claude-plan r1 F2 in step 1(b) Http://u:p@h is green before the change => fixed (red list is HTTP://, httpS://, GIT+SSH:// and the seeded test)
- claude-plan r1 F3 add the timing case "aB" * 8500 => fixed (test (d))
- claude-plan r1 F4 hold the push, rebase with --onto after #4026 squash-merges, push once, PR against main => fixed (header and Traps)
- claude-diff r1: 2 findings
- claude-diff r1 F1 the scheme comment could say "of either case" => rejected: the comment is still accurate
- claude-diff r1 F2 test (c) uses text == text.lower() to mean no uppercase, which could drift with non-ASCII pieces => rejected: all pieces are ASCII today
