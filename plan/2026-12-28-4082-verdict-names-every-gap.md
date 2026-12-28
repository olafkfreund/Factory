---
status: approved
approved_digest: 2c724e1077619210
spec_digest: fb245142db064fa6
issue: 4082
spec: spec/2026-12-28-4082-verdict-names-every-gap.md
tiers:
  1: "standard — local logic in one shared file, with a regression test"
reviewers:
  - agy (plan) # independent read of the rule before approval
  - agy (diff) # every task gets a diff review, by a provider other than the implementer
files:
  - intent/2026-12-28-4082-verdict-names-every-gap.md
  - spec/2026-12-28-4082-verdict-names-every-gap.md
  - plan/2026-12-28-4082-verdict-names-every-gap.md
  - scripts/verification_gate.py
  - tests/test_verification_gate.py
dependencies: []
---

# Plan: the verdict sentence names every level that did not pass

`normalize_verification` names every declared level that did not pass, not only those above
the reached level, and says "NOT VERIFIED" whenever no level counts as reached. The reached
level and the recorded violations stay as they are. Pull request to `main`, with
`Refs #4082`, because O4 is closed after the merge.

## Done when

| Outcome | Proven by | When |
|---|---|---|
| O1 | `test_every_level_that_did_not_pass_is_named` | pre-merge |
| O2 | `test_a_failed_lowest_level_reads_not_verified` | pre-merge |
| O3 | `test_self_tests`, unchanged | pre-merge |
| O4 | the copy pull request in TFactory, with its drift check green | post-merge |

## Steps

1. `scripts/verification_gate.py`: `normalize_verification`; a new pytest file
   that also runs the script's own self-tests, as nothing did → verify by
   `pytest tests/test_verification_gate.py`
   Deps: none
   Traps: TFactory copies the file whole and pins its hash; new asserts in the script
   would fail the lint ratchet in both.
   Skills: none

## Post-merge

1. Copy the file into TFactory and set the pin. Tick O4.

## Tests

The command in step 1, `tests/test_check_verification_core_drift.py`,
`scripts/ratchet_lint.py` (ruff and mypy) and `ruff format --check`.

## Rollback

Revert the commit. TFactory keeps its copy until it is changed.

## Deviations

None yet.

## Evidence

- 1 red: `pytest tests/test_verification_gate.py` with the code of main → 3 failed, 1 passed
- 1: `pytest tests/test_verification_gate.py` → 4 passed
- O1: `pytest tests/test_verification_gate.py` → 4 passed
- O2: `pytest tests/test_verification_gate.py` → 4 passed
- O3: `pytest tests/test_verification_gate.py` → 4 passed

## Review triage

- agy-plan r1: 3 findings
- agy-plan r1 F1 [blocker] New asserts in the script fail the lint ratchet here and in TFactory => fixed (tests/test_verification_gate.py)
- agy-plan r1 F2 No test has a skipped level => fixed (tests/test_verification_gate.py)
- agy-plan r1 F3 The Tests section names plain ruff, the gate is the ratchet => fixed (plan/2026-12-28-4082-verdict-names-every-gap.md)
- agy-diff r1: 3 findings
- agy-diff r1 F1 [blocker] The change to the script is missing from the reviewed copy => fixed (scripts/verification_gate.py)
- agy-diff r1 F2 [blocker] The plan is still a draft next to code => fixed (plan/2026-12-28-4082-verdict-names-every-gap.md)
- agy-diff r1 F3 A status word the script does not know stays unnamed => rejected: the format allows only the known words, and this was so before
- agy-diff r2: 0 findings
