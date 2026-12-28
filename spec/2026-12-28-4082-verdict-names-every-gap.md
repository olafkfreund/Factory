---
status: approved
approved_digest: fb245142db064fa6
intent_digest: 3fafd4bc0fb0b8b4
issue: 4082
intent: intent/2026-12-28-4082-verdict-names-every-gap.md
---

# Spec: the verdict sentence names every level that did not pass

## Design

`normalize_verification` lists only gaps above the reached level. It now lists all of
them, and says "NOT VERIFIED" whenever no level counts as reached, not only when none
passed. Levels that the block does not declare stay unnamed, as today.

## Alternatives rejected

- Lowering the reached level when a lower one did not run: RFC-0006 allows a gap with a
  stated reason; the sentence is what was wrong.

## Risks

A reader that compares the sentence word for word sees a longer one. None was found.

## Verification

- O1: `test_every_level_that_did_not_pass_is_named`
- O2: `test_a_failed_lowest_level_reads_not_verified`
- O3: `test_self_tests`, unchanged
- O4: the copy pull request in TFactory
