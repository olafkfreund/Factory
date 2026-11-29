---
status: approved
approved_digest: 05be5da3c1b90400
issue: 3948
author: olafkfreund
---

# Intent: bind intent/spec/plan approvals to their content

## Problem

The intent → spec → plan gates are convention only. An artifact is
"approved" when its frontmatter says `status: approved`. Nothing checks
that it has not changed since it was approved, that its predecessor was
approved first, or that the predecessor is still the version the
successor was built on. No script or workflow in this repo reads
`intent/`, `spec/` or `plan/` at all.

## Proposed outcome

One command tells whether every approved artifact is still the text that
was approved, and in the right order. It runs locally and in CI (#3949),
and exits non-zero with one line per broken artifact. Approving an
artifact is one command that records what was approved.

## Affected users and systems

- This repo's `intent/`, `spec/`, `plan/` folders (14 slugs today).
- The `artifact-workflow` skill (`~/.claude/skills/artifact-workflow/SKILL.md`),
  which every session uses to write and approve the files.
- Later: #3949 (PR gate) and #3950 (scope halts) build on it.

## Constraints

- Stdlib only, like every other `scripts/` gate; `--self-test`, exit codes
  0 pass / 1 findings / 2 cannot read (coding-standards rule 4.7).
- Must survive squash merges: `main` squash-merges PRs, so the per-stage
  approval commits do not reach `main`.
- Must keep the managed rule "a deviation updates `plan/` in the same
  commit as the code" legal.
- Existing approved artifacts must not turn CI red on day one.
- It does not, and cannot, prove that a human approved: agents commit
  with the owner's identity (#611). That anchor is #3864 W2.

## Open questions

None. The owner approved the issue's recommendations (2026-11-28):
no signed-commit requirement now.
